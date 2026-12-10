"""Fine-tune the HRNet decoder on YOLO plate boxes and evaluate held-out images."""

import argparse
import hashlib
import json
import random
import sys
import warnings
from copy import deepcopy
from pathlib import Path

import cv2
import numpy as np
import torch
from torch.nn import functional as F

SIZE = 448
MIN_AREA = 12


def load_detector(repo, checkpoint, device="cpu"):
    sys.path.insert(0, str(repo.resolve()))
    from src.semantic_segmentation.models.hrnet import hrnet

    model = torch.nn.DataParallel(hrnet()).to(device).eval()
    model.load_state_dict(
        torch.load(checkpoint, weights_only=True, map_location=device)["state_dict"]
    )
    return model


def read(path):
    # OpenCV applies EXIF rotation. The labels use normalized displayed coordinates.
    image = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError(f"Cannot read {path}")
    return image


def perceptual_hash(image):
    gray = cv2.cvtColor(
        cv2.resize(image, (32, 32), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY
    )
    frequencies = cv2.dct(gray.astype(np.float32))[:8, :8].ravel()[1:]
    return int.from_bytes(
        np.packbits(frequencies > np.median(frequencies)).tobytes(), "big"
    )


def load_groups(root):
    unique = {}
    for path in sorted((root / "images").iterdir()):
        label_path = root / "labels" / (path.stem + ".txt")
        if not label_path.is_file():
            continue
        labels = []
        for line in label_path.read_text().splitlines():
            if not line.strip():
                continue
            category, x, y, w, h = map(float, line.split())
            if category != 0 or not (
                0 <= x <= 1 and 0 <= y <= 1 and 0 < w <= 1 and 0 < h <= 1
            ):
                raise ValueError(f"Invalid plate box in {label_path}")
            labels.append(
                (
                    max(0, x - w / 2),
                    max(0, y - h / 2),
                    min(1, x + w / 2),
                    min(1, y + h / 2),
                )
            )
        if not labels:
            continue
        digest = hashlib.sha256(path.read_bytes()).digest()
        labels = tuple(sorted(labels))
        if digest in unique:
            if unique[digest][1] != labels:
                raise ValueError(f"Conflicting labels on duplicate image {path}")
        else:
            unique[digest] = path, labels

    records = list(unique.values())
    hashes = [perceptual_hash(read(path)) for path, _ in records]
    parent = list(range(len(records)))

    def find(i):
        while parent[i] != i:
            i = parent[i]
        return i

    for i, signature in enumerate(hashes):
        for j in range(i):
            if (signature ^ hashes[j]).bit_count() <= 5:
                parent[find(i)] = find(j)
    groups = {}
    for i, record in enumerate(records):
        groups.setdefault(find(i), []).append(record)
    return list(groups.values())


def preprocess(image, device, size=SIZE):
    pixels = cv2.resize(image, (size, size), interpolation=cv2.INTER_LINEAR)
    x = torch.from_numpy(pixels).permute(2, 0, 1).to(device, torch.float32) / 255
    return (x - x.new_tensor([0.485, 0.456, 0.406])[:, None, None]) / x.new_tensor(
        [0.229, 0.224, 0.225]
    )[:, None, None]


def boxes_from_mask(mask, minimum_area=MIN_AREA):
    height, width = mask.shape
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    boxes = []
    for contour in contours:
        if cv2.contourArea(contour) >= minimum_area:
            x, y, w, h = cv2.boundingRect(contour)
            boxes.append(
                (
                    max(0, (x - 0.04 * w) / width),
                    max(0, (y - 0.08 * h) / height),
                    min(1, (x + 1.04 * w) / width),
                    min(1, (y + 1.08 * h) / height),
                )
            )
    return boxes


def match_boxes(truth, predicted):
    def area(box):
        x, y, right, bottom = box
        return max(0, right - x) * max(0, bottom - y)

    def iou(a, b):
        overlap = area(
            (max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3]))
        )
        return overlap / max(area(a) + area(b) - overlap, 1e-12)

    matches = sorted(
        (
            (iou(a, b), i, j)
            for i, a in enumerate(truth)
            for j, b in enumerate(predicted)
        ),
        reverse=True,
    )
    seen_truth, seen_pred = set(), set()
    for overlap, i, j in matches:
        if overlap < 0.5:
            break
        if i not in seen_truth and j not in seen_pred:
            seen_truth.add(i)
            seen_pred.add(j)
    return np.array(
        [len(seen_truth), len(predicted) - len(seen_pred), len(truth) - len(seen_truth)]
    )


def batches(records, batch_size=8):
    for i in range(0, len(records), batch_size):
        yield records[i : i + batch_size]


@torch.no_grad()
def features(encoder, records, device, size=SIZE):
    for batch in batches(records, batch_size=8 if size <= SIZE else 4):
        images = torch.stack(
            [preprocess(read(path), device, size) for path, _ in batch]
        )
        yield encoder(images)[-1], [labels for _, labels in batch]


def training_pixels(encoder, records, device):
    samples, targets, domains = [], [], []
    generator = torch.Generator().manual_seed(20261205)
    for batch_index, (values, labels) in enumerate(
        features(encoder, records, device), 1
    ):
        for value, boxes in zip(values.cpu(), labels):
            channels, height, width = value.shape
            yy, xx = torch.meshgrid(
                (torch.arange(height) + 0.5) / height,
                (torch.arange(width) + 0.5) / width,
                indexing="ij",
            )
            positive = torch.zeros((height, width), dtype=torch.bool)
            for x, y, r, b in boxes:
                positive |= (xx >= x) & (xx < r) & (yy >= y) & (yy < b)
            positives = positive.flatten().nonzero().flatten()
            negatives = (~positive).flatten().nonzero().flatten()
            # Retain rare positives and sample the abundant background.
            indices = torch.cat(
                [
                    positives[
                        torch.randperm(len(positives), generator=generator)[:192]
                    ],
                    negatives[
                        torch.randperm(len(negatives), generator=generator)[:576]
                    ],
                ]
            )
            samples.append(value.reshape(channels, -1)[:, indices].T.half())
            targets.append(positive.flatten()[indices].long())
            path = records[len(domains)][0]
            domains.append(
                torch.full((len(indices),), path.suffix.lower() in {".jpg", ".jpeg"})
            )
        if batch_index % 20 == 0:
            print(
                f"Extracted features from {min(batch_index * 8, len(records))}/{len(records)} training images",
                flush=True,
            )
    return torch.cat(samples), torch.cat(targets), torch.cat(domains)


@torch.no_grad()
def evaluate(model, records, device, settings, size=SIZE):
    totals = {setting: np.zeros(3, dtype=int) for setting in settings}
    for value, labels in features(model.encoder, records, device, size):
        probabilities = (
            model.decoder([value], (size, size)).softmax(dim=1)[:, 1].cpu().numpy()
        )
        for predicted, truth in zip(probabilities, labels):
            masks = {}
            for threshold, area in settings:
                if threshold not in masks:
                    masks[threshold] = (predicted >= threshold).astype(np.uint8)
                totals[threshold, area] += match_boxes(
                    truth, boxes_from_mask(masks[threshold], area)
                )
    return {t: metrics(counts) for t, counts in totals.items()}


def metrics(counts):
    tp, fp, fn = map(int, counts)
    return dict(
        matched=tp,
        extra=fp,
        missed=fn,
        precision=tp / max(1, tp + fp),
        recall=tp / max(1, tp + fn),
        f1=2 * tp / max(1, 2 * tp + fp + fn),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    warnings.filterwarnings("ignore", message=".*upsample.*")
    cv2.setNumThreads(1)
    torch.set_num_threads(6)
    torch.manual_seed(20261205)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    groups = load_groups(args.archive)
    random.Random(20261205).shuffle(groups)
    train, valid, test = (
        [record for i, group in enumerate(groups) if i % 10 in fold for record in group]
        for fold in (range(7), (7,), (8, 9))
    )
    print(
        f"{len(groups)} groups. Train {len(train)}, validation {len(valid)}, test {len(test)}. Device {device}.",
        flush=True,
    )
    baseline = load_detector(args.repo, args.repo / "weights/best_semantic.pth", device)
    model = baseline.module
    valid_jpg = [
        record for record in valid if record[0].suffix.lower() in {".jpg", ".jpeg"}
    ]
    test_jpg = [
        record for record in test if record[0].suffix.lower() in {".jpg", ".jpeg"}
    ]
    if not valid_jpg or not test_jpg:
        raise ValueError("Need full-photo JPG examples in both evaluation splits")
    original_setting = (0.5, MIN_AREA)
    validation_baseline = evaluate(model, valid_jpg, device, [original_setting])[
        original_setting
    ]
    print("Original validation", validation_baseline, flush=True)
    x, y, domains = training_pixels(model.encoder, train, device)
    # The decoder uses 1x1 convolutions. Sampled pixels keep training memory bounded.
    original = deepcopy(model.decoder.state_dict())
    model.encoder.requires_grad_(False)
    optimizer = torch.optim.AdamW(model.decoder.parameters(), lr=0.0005)
    weights = torch.tensor([1.0, 2.0], device=device)
    best_metric, best_state, best_setting, best_epoch = (
        validation_baseline,
        original,
        original_setting,
        0,
    )
    jpg = domains.nonzero().flatten()
    other = (~domains).nonzero().flatten()
    if not len(jpg) or not len(other):
        raise ValueError(
            "Expected both photos and cropped plates for balanced training"
        )
    settings = [
        (threshold, area)
        for threshold in (0.45, 0.6, 0.75, 0.9)
        for area in (12, 120, 400, 1000)
    ]
    for epoch in range(1, 7):
        running_loss = 0.0
        indices = torch.cat(
            (
                other[torch.randperm(len(other))[: len(jpg) * 2]],
                jpg[torch.randint(len(jpg), (len(jpg) * 2,))],
            )
        )
        for index in indices[torch.randperm(len(indices))].split(4096):
            logits = model.decoder(
                [x[index].to(device, torch.float32)[:, :, None, None]]
            )[:, :, 0, 0]
            loss = F.cross_entropy(logits, y[index].to(device), weight=weights)
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
            running_loss += loss.item() * len(index)
        candidates = evaluate(model, valid_jpg, device, settings)
        setting, measured = max(candidates.items(), key=lambda item: item[1]["f1"])
        print(
            f"Epoch {epoch}, loss {running_loss / len(indices):.3f}, settings {setting}, JPG validation {measured}",
            flush=True,
        )
        if measured["f1"] > best_metric["f1"]:
            best_metric, best_state, best_setting, best_epoch = (
                measured,
                deepcopy(model.decoder.state_dict()),
                setting,
                epoch,
            )
        if epoch - best_epoch >= 2:
            break
    model.decoder.load_state_dict(original)
    test_other = [record for record in test if record not in test_jpg]
    original_test = {
        name: evaluate(model, subset, device, [original_setting])[original_setting]
        for name, subset in (("jpg", test_jpg), ("other", test_other))
    }
    model.decoder.load_state_dict(best_state)
    selected_test = {
        name: evaluate(model, subset, device, [best_setting])[best_setting]
        for name, subset in (("jpg", test_jpg), ("other", test_other))
    }
    best_threshold, best_area = best_setting
    result = dict(
        groups=len(groups),
        train=len(train),
        validation=len(valid),
        test=len(test),
        test_jpg=len(test_jpg),
        epoch=best_epoch,
        threshold=best_threshold,
        minimum_area=best_area,
        validation_metrics=best_metric,
        baseline_test=original_test,
        selected_test=selected_test,
    )
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "results.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8"
    )
    (args.output / "split.json").write_text(
        json.dumps(
            {
                name: [path.name for path, _ in records]
                for name, records in (
                    ("train", train),
                    ("validation", valid),
                    ("test", test),
                )
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    if best_epoch:
        torch.save(
            dict(
                state_dict=baseline.state_dict(),
                input_size=SIZE,
                threshold=best_threshold,
                minimum_area=best_area,
            ),
            args.output / "plate-detector.pth",
        )
    print(json.dumps(result, indent=2), flush=True)


if __name__ == "__main__":
    main()
