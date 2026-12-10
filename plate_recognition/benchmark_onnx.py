"""Select a detector on validation photos, then measure localization and registration reads."""

import argparse
import json
import re
from collections import Counter
from hashlib import sha256
from pathlib import Path
from time import perf_counter
from xml.etree import ElementTree
from zipfile import ZipFile

import cv2
import numpy as np
from detect import (
    CACHE,
    DETECTOR,
    READER,
    THRESHOLD,
    PlateDetector,
    PlateReader,
    analyze,
    session,
)
from train_detector import match_boxes, metrics, read
from train_public_detector import ingest_iurs, ingest_videos, local_splits


class TransformerDetector:
    """RT-DETRv2 has a different input geometry and confidence scale."""

    def __init__(self, path):
        self.model = session(path)

    def detect(self, image, threshold):
        height, width = image.shape[:2]
        pixels = cv2.dnn.blobFromImage(image, 1 / 255, (640, 640), swapRB=True)
        logits, boxes = self.model.run(
            ["logits", "pred_boxes"], {"pixel_values": pixels}
        )
        scores = 1 / (1 + np.exp(-logits[0, :, 0]))
        found = []
        for (cx, cy, w, h), score in zip(boxes[0], scores):
            if score >= threshold:
                box = (
                    max(0, int((cx - w / 2) * width)),
                    max(0, int((cy - h / 2) * height)),
                    min(width, int(np.ceil((cx + w / 2) * width))),
                    min(height, int(np.ceil((cy + h / 2) * height))),
                )
                if box[2] > box[0] and box[3] > box[1]:
                    found.append((box, score))
        return found


def measure(detector, photos, thresholds):
    counts = {t: np.zeros(3, dtype=int) for t in thresholds}
    elapsed = 0
    for image, truth in photos:
        pixels = read(image) if isinstance(image, Path) else image
        h, w = pixels.shape[:2]
        start = perf_counter()
        detections = detector.detect(pixels, min(thresholds))
        elapsed += perf_counter() - start
        for t in thresholds:
            boxes = [
                [x / w, y / h, r / w, b / h]
                for (x, y, r, b), score in detections
                if score >= t
            ]
            counts[t] += match_boxes(truth, boxes)
    return {t: dict(metrics(c), seconds=round(elapsed, 2)) for t, c in counts.items()}


def remaining_test(downloads, seen):
    manifest = json.loads((downloads / "iurs-sample.json").read_text())

    def stem(name):
        return Path(name).name.casefold().split(".rf.")[0]

    excluded = {stem(name) for rows in manifest.values() for name, _ in rows}
    with ZipFile(downloads / "iurs.zip") as archive:
        annotations = json.loads(archive.read("test/_annotations.coco.json"))
        classes = {
            c["id"] for c in annotations["categories"] if "plate" in c["name"].lower()
        }
        boxes = {}
        for box in annotations["annotations"]:
            if box["category_id"] in classes and not box.get("iscrowd"):
                boxes.setdefault(box["image_id"], []).append(box["bbox"])
        for row in sorted(annotations["images"], key=lambda r: r["file_name"]):
            name = row["file_name"]
            if stem(name) in excluded:
                continue
            data = archive.read("test/" + name)
            digest = sha256(data).digest()
            if digest in seen:
                continue
            seen.add(digest)
            excluded.add(stem(name))
            width, height = row["width"], row["height"]
            truth = [
                (x / width, y / height, (x + w) / width, (y + h) / height)
                for x, y, w, h in boxes.get(row["id"], [])
                if w > 0 and h > 0
            ]
            yield cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR), truth


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("split_dir", type=Path)
    parser.add_argument("--models", type=Path, default=CACHE)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--road-scenes",
        action="store_true",
        help="Compare wide-frame scanning modes on the three videos",
    )
    args = parser.parse_args()
    datasets = Path(__file__).resolve().parents[1] / "datasets"
    local_root = datasets / "plate-localization"
    seen = {
        sha256(path.read_bytes()).digest()
        for path in (local_root / "images").iterdir()
        if path.is_file()
    }
    local = local_splits(local_root, args.split_dir / "plate-detector.pth")
    destination = args.public / "deepak-images"
    destination.mkdir(exist_ok=True)
    videos, _ = ingest_videos(args.public / "deepak.zip", destination, seen)
    if args.road_scenes:
        report = {}
        for road_scene in (False, True):
            detector = PlateDetector(args.models / DETECTOR, road_scene=road_scene)
            mode = "overlapping_views" if road_scene else "whole_frame"
            thresholds = (0.25, 0.4, THRESHOLD, 0.7)
            validation = measure(detector, videos["train"], thresholds)
            selected = max(thresholds, key=lambda t: validation[t]["f1"])
            print(mode, "road threshold", selected, flush=True)
            test = measure(detector, videos["test"], {THRESHOLD, selected})
            report[mode] = dict(
                validation=validation,
                threshold=selected,
                test=test[selected],
                photo_setting_test=test[THRESHOLD],
            )
            print(mode, "road test", test[selected], flush=True)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        return
    iurs = ingest_iurs(args.public, seen)
    validation = {}
    models = {
        "yolo-v9-t-640.onnx": (PlateDetector, (0.25, 0.4, 0.55, 0.7)),
        "yolo-v9-s-608.onnx": (PlateDetector, (0.25, 0.4, 0.55, 0.7)),
        "plate_rtdetr.onnx": (TransformerDetector, (0.03, 0.05, 0.08, 0.10, 0.12)),
    }
    options = []
    for name, (factory, thresholds) in models.items():
        detector = factory(args.models / name)
        val = {
            k: measure(detector, samples, thresholds)
            for k, samples in (("local", local["validation"]), ("iurs", iurs["valid"]))
        }
        validation[name] = val
        for t in thresholds:
            options.append(
                (sum(rows[t]["f1"] for rows in val.values()) / len(val), name, t)
            )
    score, name, threshold = max(options)
    print(f"Selected {name} at {threshold}, mean validation F1 {score:.3f}", flush=True)
    detector = models[name][0](args.models / name)
    report = dict(model=name, threshold=threshold, validation=validation, tests={})
    for key, photos in (
        ("local", local["test"]),
        ("iurs", iurs["test"]),
        ("video", videos["test"]),
    ):
        result = measure(detector, photos, [threshold])[threshold]
        report["tests"][key] = dict(result, images=len(photos))
        print(key, report["tests"][key], flush=True)
    transcriptions = datasets / "plate-transcriptions"
    photos = {p.stem: p for p in transcriptions.rglob("*.jpg")}
    reader = PlateReader(args.models / READER)
    counts = Counter()
    for xml in sorted(transcriptions.rglob("*.xml")):
        truth = {
            re.sub("[^A-Z0-9]", "", v.text.upper())
            for v in ElementTree.parse(xml).findall(
                ".//attribute[name='number_plate_text']/value"
            )
            if v.text
        }
        if truth:
            result = analyze(read(photos[xml.stem]), detector, reader, threshold)
            proposed = {result["plate"].replace(" ", "")} if result["plate"] else set()
            counts.update(
                photos=1,
                exact=len(truth & proposed),
                wrong=len(proposed - truth),
                missed=len(truth - proposed),
            )
    report["ocr"] = dict(counts)
    print("OCR", counts, flush=True)

    def fresh_images():
        for item in remaining_test(args.public, seen):
            counts["fresh_images"] += 1
            yield item

    result = measure(detector, fresh_images(), [threshold])[threshold]
    report["tests"]["additional_iurs"] = dict(result, images=counts["fresh_images"])
    print("Additional IURS", report["tests"]["additional_iurs"], flush=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
