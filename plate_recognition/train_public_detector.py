"""Fine-tune the balanced detector with public Indian vehicle images."""

import argparse
import hashlib
import json
import random
import warnings
from collections import Counter
from copy import deepcopy
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

import cv2
import torch
from torch.nn import functional as F
from train_detector import SIZE, evaluate, load_detector, training_pixels


def fingerprint(data):
    return hashlib.sha256(data).digest()


def ingest_videos(archive, destination, seen):
    """Use complete videos as splits, and keep augmentation/crop pairs apart."""
    splits = {"train": [], "test": []}
    counts = Counter()
    with ZipFile(archive) as source:
        for name in sorted(source.namelist()):
            path = PurePosixPath(name)
            if path.suffix.lower() != ".jpg" or len(path.parts) != 2:
                continue
            if path.parent.name not in {"vid-1", "vid-2", "vid-3"}:
                raise ValueError(f"Unknown video group: {path.parent}")
            data = source.read(name)
            digest = fingerprint(data)
            if digest in seen:
                counts["exact_duplicate"] += 1
                continue
            labels = []
            for line in (
                source.read(str(path.with_suffix(".txt"))).decode().splitlines()
            ):
                if not line.strip():
                    continue
                category, x, y, width, height = map(float, line.split())
                if category != 0 or width <= 0 or height <= 0:
                    raise ValueError(f"Invalid plate annotation in {name}")
                labels.append(
                    (
                        max(0.0, x - width / 2),
                        max(0.0, y - height / 2),
                        min(1.0, x + width / 2),
                        min(1.0, y + height / 2),
                    )
                )
            seen.add(digest)
            image = destination / f"{path.parent.name}-{path.name}"
            image.write_bytes(data)
            fold = "test" if path.parent.name == "vid-3" else "train"
            splits[fold].append((image, tuple(labels)))
            counts[fold] += 1
    return splits, counts


def local_splits(archive, checkpoint):
    names = json.loads((checkpoint.parent / "split.json").read_text(encoding="utf-8"))
    result = {}
    for fold, filenames in names.items():
        result[fold] = []
        for name in filenames:
            path = archive / "images" / name
            if path.suffix.lower() not in {".jpg", ".jpeg"}:
                continue
            label = archive / "labels" / (path.stem + ".txt")
            boxes = []
            for line in label.read_text().splitlines():
                if line.strip():
                    _, x, y, width, height = map(float, line.split())
                    boxes.append(
                        (
                            max(0.0, x - width / 2),
                            max(0.0, y - height / 2),
                            min(1.0, x + width / 2),
                            min(1.0, y + height / 2),
                        )
                    )
            result[fold].append((path, tuple(boxes)))
    return result


def ingest_iurs(root, seen):
    manifest = json.loads((root / "iurs-sample.json").read_text(encoding="utf-8"))
    selected = {}
    for fold in ("test", "valid", "train"):
        selected[fold] = []
        for name, boxes in manifest[fold]:
            path = root / name
            digest = fingerprint(path.read_bytes())
            if digest not in seen:
                seen.add(digest)
                selected[fold].append((path, tuple(tuple(box) for box in boxes)))
    return selected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("local_archive", type=Path)
    parser.add_argument("downloads", type=Path)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--iurs", action="store_true", help="Include the CC BY 4.0 IURS sample"
    )
    args = parser.parse_args()
    warnings.filterwarnings("ignore", message=".*upsample.*")
    torch.set_num_threads(6)
    torch.manual_seed(1729)
    cv2.setNumThreads(1)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    seen = {
        fingerprint(path.read_bytes())
        for path in (args.local_archive / "images").iterdir()
        if path.is_file()
    }
    with ZipFile(args.downloads / "kedar.zip") as archive:
        overlap = sum(
            fingerprint(archive.read(member)) in seen
            for member in archive.namelist()
            if PurePosixPath(member).suffix.lower() in {".jpg", ".png", ".jpeg"}
        )
    destination = args.downloads / "deepak-images"
    destination.mkdir(exist_ok=True)
    public, counts = ingest_videos(args.downloads / "deepak.zip", destination, seen)
    local = local_splits(args.local_archive, args.baseline)
    iurs = ingest_iurs(args.downloads, seen) if args.iurs else None
    train = public["train"] + local["train"] + (iurs["train"] if iurs else [])
    validation = {"local_jpg": local["validation"]}
    tests = {"local_jpg": local["test"], "new_video": public["test"]}
    if iurs:
        if not all(iurs.values()):
            raise ValueError("IURS needs training, validation and test images")
        validation["iurs"] = iurs["valid"]
        tests["iurs"] = iurs["test"]
        print("IURS", {name: len(rows) for name, rows in iurs.items()}, flush=True)
    random.Random(1729).shuffle(train)
    print(
        f"Kedar exact overlap: {overlap}. Deepak: {dict(counts)}. Training images: {len(train)}.",
        flush=True,
    )
    wrapped = load_detector(args.repo, args.baseline, device)
    model = wrapped.module
    model.encoder.requires_grad_(False)
    metadata = torch.load(args.baseline, weights_only=True, map_location="cpu")
    baseline_setting = (metadata["threshold"], metadata["minimum_area"])
    original = deepcopy(model.decoder.state_dict())
    best_state, best_setting, best_epoch = original, baseline_setting, 0
    results = {
        name: evaluate(model, rows, device, [baseline_setting])[baseline_setting]
        for name, rows in validation.items()
    }
    best = sum(row["f1"] for row in results.values()) / len(results)
    print("Baseline validation", results, flush=True)
    x, y, _ = training_pixels(model.encoder, train, device)
    opt = torch.optim.AdamW(model.decoder.parameters(), lr=0.0001)
    weights = torch.tensor([1.0, 2.0], device=device)
    settings = [
        (threshold, area)
        for threshold in (0.45, 0.65, 0.8, 0.9, 0.97)
        for area in (12, 40, 130, 400, 1000)
    ]
    for epoch in range(1, 6):
        for index in torch.randperm(len(y)).split(4096):
            values = x[index].to(device, dtype=torch.float32)[:, :, None, None]
            logits = model.decoder([values])[:, :, 0, 0]
            loss = F.cross_entropy(logits, y[index].to(device), weight=weights)
            opt.zero_grad()
            loss.backward()
            opt.step()
        measured = {
            name: evaluate(model, rows, device, settings)
            for name, rows in validation.items()
        }
        means = {
            setting: sum(result[setting]["f1"] for result in measured.values())
            / len(measured)
            for setting in settings
        }
        setting = max(means, key=means.get)
        print(f"Epoch {epoch} validation {setting}: {means[setting]:.3f}", flush=True)
        if means[setting] > best:
            best_state, best_setting, best_epoch = (
                deepcopy(model.decoder.state_dict()),
                setting,
                epoch,
            )
            best = means[setting]
    report = {
        "exact_kedar_overlap": overlap,
        "public_video_counts": dict(counts),
        "iurs_counts": {name: len(rows) for name, rows in iurs.items()} if iurs else {},
        "train": len(train),
        "selected_epoch": best_epoch,
        "setting": best_setting,
    }
    for key, state, setting in (
        ("balanced", original, baseline_setting),
        ("candidate", best_state, best_setting),
    ):
        model.decoder.load_state_dict(state)
        report[key] = {
            name: evaluate(model, samples, device, [setting])[setting]
            for name, samples in tests.items()
        }
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "results.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    if best_epoch:
        torch.save(
            dict(
                state_dict=wrapped.state_dict(),
                input_size=SIZE,
                threshold=best_setting[0],
                minimum_area=best_setting[1],
            ),
            args.output / "plate-detector.pth",
        )
    print(json.dumps(report, indent=2), flush=True)


if __name__ == "__main__":
    main()
