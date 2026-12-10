"""Locate number plates in a vehicle photo and read Latin-script Indian registrations."""

import argparse
import json
import os
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort
from recognize import plate_text, summarize
from registration import registration_details

CACHE = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".cache")) / "vns-onnx-plates"
DETECTOR = "yolo-v9-s-608.onnx"
READER = "cct_s_v2_global.onnx"
THRESHOLD = 0.55


def session(path):
    options = ort.SessionOptions()
    options.intra_op_num_threads = 3
    return ort.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])


class PlateDetector:
    def __init__(self, path, *, road_scene=False):
        self.model = session(path)
        tensor = self.model.get_inputs()[0]
        self.name = tensor.name
        self.size = tensor.shape[-1]
        self.road_scene = road_scene

    def detect(self, image, threshold):
        boxes = self._detect_view(image, threshold)
        height, width = image.shape[:2]
        if not self.road_scene or width <= self.size or width < 1.4 * height:
            return boxes
        # Two overlapping views preserve more detail on wide dashcam images.
        span = max(height, int(np.ceil(0.56 * width)))
        for left in (0, width - span):
            view = image[:, left : left + span]
            for (x, y, right, bottom), score in self._detect_view(view, threshold):
                if (left and x == 0) or (left + span < width and right == span):
                    continue
                boxes.append(((x + left, y, right + left, bottom), score))
        if not boxes:
            return []
        rectangles = [(x, y, r - x, b - y) for (x, y, r, b), _ in boxes]
        keep = cv2.dnn.NMSBoxes(rectangles, [s for _, s in boxes], 0.0, 0.45)
        return [boxes[i] for i in np.asarray(keep).ravel()]

    def _detect_view(self, image, threshold):
        h, w = image.shape[:2]
        scale = self.size / max(w, h)
        width, height = max(1, round(w * scale)), max(1, round(h * scale))
        left, top = (self.size - width) // 2, (self.size - height) // 2
        canvas = np.full((self.size, self.size, 3), 114, dtype=np.uint8)
        canvas[top : top + height, left : left + width] = cv2.resize(
            image, (width, height)
        )
        pixels = cv2.dnn.blobFromImage(canvas, 1 / 255, swapRB=True)
        rows = self.model.run(None, {self.name: pixels})[0]
        boxes = []
        for _, x1, y1, x2, y2, _, score in rows:
            if score < threshold:
                continue
            x = max(0, int(np.floor((x1 - left) * w / width)))
            y = max(0, int(np.floor((y1 - top) * h / height)))
            right = min(w, int(np.ceil((x2 - left) * w / width)))
            bottom = min(h, int(np.ceil((y2 - top) * h / height)))
            if right > x and bottom > y:
                boxes.append(((x, y, right, bottom), float(score)))
        return sorted(boxes, key=lambda pair: -pair[1])


class PlateReader:
    def __init__(self, path):
        self.model = session(path)

    def read(self, crop):
        rgb = cv2.cvtColor(cv2.resize(crop, (128, 64)), cv2.COLOR_BGR2RGB)
        probabilities = self.model.run(["plate"], {"input": rgb[None]})[0][0]
        alphabet = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ_"
        slots = "".join(alphabet[i] for i in probabilities.argmax(axis=1))
        plate = plate_text(slots.rstrip("_"))
        return plate, float(probabilities.max(axis=1).min())


def analyze(image, detector, reader=None, threshold=THRESHOLD):
    detections = []
    found = {}
    for box, score in detector.detect(image, threshold):
        item = {"box": list(box), "detection_score": round(score, 4)}
        if reader:
            x, y, right, bottom = box
            plate, confidence = reader.read(image[y:bottom, x:right])
            item["registration"] = summarize({plate: confidence} if plate else {}, 0.75)
            if plate:
                found[plate] = max(found.get(plate, 0), confidence)
        detections.append(item)
    result = {"detections": detections}
    if reader:
        result.update(summarize(found, 0.75))
        result.update(registration_details(result["plate"]))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--model-dir", type=Path, default=CACHE)
    parser.add_argument("--detect-only", action="store_true")
    parser.add_argument(
        "--road-scene",
        action="store_true",
        help="Also scan overlapping views of a wide road photo",
    )
    parser.add_argument(
        "--annotated", type=Path, help="Save a copy with detected plate boxes"
    )
    args = parser.parse_args()
    if not args.image.is_file():
        parser.error(f"Photo does not exist: {args.image}")
    image = (
        cv2.imdecode(np.fromfile(args.image, np.uint8), cv2.IMREAD_COLOR)
        if args.image.stat().st_size
        else None
    )
    if image is None:
        parser.error(f"Could not decode {args.image}")
    required = [DETECTOR] if args.detect_only else [DETECTOR, READER]
    for name in required:
        if not (args.model_dir / name).is_file():
            parser.error(
                f"Missing {args.model_dir / name}. See backend/plate_recognition/README.md for setup."
            )
    reader = None if args.detect_only else PlateReader(args.model_dir / READER)
    result = analyze(
        image,
        PlateDetector(args.model_dir / DETECTOR, road_scene=args.road_scene),
        reader,
    )
    if args.annotated:
        if args.annotated.exists():
            parser.error(f"Choose a new output file: {args.annotated}")
        for detection in result["detections"]:
            x, y, right, bottom = detection["box"]
            cv2.rectangle(image, (x, y), (right - 1, bottom - 1), (0, 200, 0), 2)
        ok, encoded = cv2.imencode(args.annotated.suffix, image)
        if not ok:
            parser.error("Could not encode annotated image")
        with args.annotated.open("xb") as output:
            output.write(encoded.tobytes())
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
