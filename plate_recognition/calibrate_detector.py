"""Choose a photo resolution and mask settings using public and local validation."""

import argparse
import json
import random
import warnings
from pathlib import Path

import cv2
import torch
from train_detector import evaluate, load_detector
from train_public_detector import fingerprint, ingest_iurs, ingest_videos, local_splits


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("archive", type=Path)
    parser.add_argument("downloads", type=Path)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    warnings.filterwarnings("ignore", message=".*upsample.*")
    cv2.setNumThreads(1)
    torch.set_num_threads(6)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    seen = {
        fingerprint(p.read_bytes())
        for p in (args.archive / "images").iterdir()
        if p.is_file()
    }
    videos, _ = ingest_videos(
        args.downloads / "deepak.zip", args.downloads / "deepak-images", seen
    )
    iurs = ingest_iurs(args.downloads, seen)
    local = local_splits(args.archive, args.baseline)
    sample = random.Random(20261207).sample(iurs["valid"], min(40, len(iurs["valid"])))
    validation = {"local": local["validation"], "iurs": sample}
    model = load_detector(args.repo, args.baseline, device)
    weights = torch.load(args.baseline, weights_only=True, map_location="cpu")
    base = (weights["input_size"], (weights["threshold"], weights["minimum_area"]))
    candidates = {}
    for size, settings in (
        (base[0], [base[1]]),
        (672, [(t, a) for t in (0.75, 0.9, 0.97) for a in (120, 400, 1000)]),
        (896, [(t, a) for t in (0.75, 0.9, 0.97) for a in (120, 400, 1000)]),
    ):
        scores = {
            source: evaluate(model.module, records, device, settings, size)
            for source, records in validation.items()
        }
        for setting in settings:
            candidates[size, setting] = sum(
                result[setting]["f1"] for result in scores.values()
            ) / len(scores)
        best = max(settings, key=lambda setting: candidates[size, setting])
        print("Validation", size, best, round(candidates[size, best], 3), flush=True)
    selected = max(candidates, key=candidates.get)
    tests = {
        "local_jpg": local["test"],
        "iurs": iurs["test"],
        "new_video": videos["test"],
    }
    report = {
        "baseline": base,
        "selected": selected,
        "validation_images": sum(map(len, validation.values())),
    }
    for key, (size, setting) in (("old", base), ("new", selected)):
        report[key] = {
            name: evaluate(model.module, rows, device, [setting], size)[setting]
            for name, rows in tests.items()
        }
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "results.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    if selected != base:
        size, (threshold, area) = selected
        torch.save(
            dict(
                state_dict=weights["state_dict"],
                input_size=size,
                threshold=threshold,
                minimum_area=area,
            ),
            args.output / "plate-detector.pth",
        )
    print(json.dumps(report, indent=2), flush=True)


if __name__ == "__main__":
    main()
