"""Evaluate text found in whole photos, including a HRNet detector + PaddleOCR."""

import argparse
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

import cv2
import numpy as np
import torch
from PIL import Image
from recognize import Line, candidates, plate_text, summarize
from train_detector import SIZE, boxes_from_mask, preprocess
from tune_lpr import decode, tensor


def detector_crops(image, detector, threshold=None, minimum_area=12, input_size=SIZE):
    h, w = image.shape[:2]
    if threshold is not None:
        logits = detector(
            preprocess(image, "cpu", input_size).unsqueeze(0), (input_size, input_size)
        )["output"]
        probabilities = logits.softmax(dim=1)[0, 1].numpy()
        for x, y, right, bottom in boxes_from_mask(
            (probabilities >= threshold).astype(np.uint8), minimum_area
        ):
            crop = image[
                int(y * h) : int(np.ceil(bottom * h)),
                int(x * w) : int(np.ceil(right * w)),
            ]
            if crop.size:
                yield crop
        return
    scale = min(1, 1280 / max(h, w))
    size = tuple(max(32, round(n * scale / 32) * 32) for n in (w, h))
    pixels = torch.from_numpy(cv2.resize(image, size)).permute(2, 0, 1).float() / 255
    pixels = (
        pixels - torch.tensor([0.485, 0.456, 0.406])[:, None, None]
    ) / torch.tensor([0.229, 0.224, 0.225])[:, None, None]
    logits = detector(pixels.unsqueeze(0), size[::-1])["output"]
    mask = logits.argmax(1)[0].byte().numpy()
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for contour in contours:
        if cv2.contourArea(contour) < 60:
            continue
        x, y, width, height = cv2.boundingRect(contour)
        x1, x2 = (
            max(0, int((x - 0.04 * width) * w / size[0])),
            min(w, int((x + 1.04 * width) * w / size[0])),
        )
        y1, y2 = (
            max(0, int((y - 0.08 * height) * h / size[1])),
            min(h, int((y + 1.08 * height) * h / size[1])),
        )
        if x2 > x1 and y2 > y1:
            yield image[y1:y2, x1:x2]


def paddle_candidates(ocr, image):
    page = next(iter(ocr.predict(image)))
    return candidates(
        [
            Line(t, float(s), tuple(b))
            for t, s, b in zip(page["rec_texts"], page["rec_scores"], page["rec_boxes"])
        ]
    )


@torch.inference_mode()
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument(
        "source",
        type=Path,
        help="One vehicle photo or a directory of XML-labeled photos",
    )
    parser.add_argument("--checkpoint", type=Path)
    parser.add_argument(
        "--detector-checkpoint", type=Path, help="Fine-tuned HRNet detector weights"
    )
    parser.add_argument(
        "--crops",
        action="store_true",
        help="Compare readers on XML-labeled plate crops",
    )
    parser.add_argument(
        "--hybrid-only",
        action="store_true",
        help="Read a vehicle photo with HRNet and PaddleOCR",
    )
    args = parser.parse_args()
    if args.hybrid_only and (not args.source.is_file() or args.crops):
        parser.error("--hybrid-only requires one vehicle photo")
    os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
    os.environ.setdefault("PADDLE_PDX_MODEL_SOURCE", "bos")
    from paddleocr import PaddleOCR, TextRecognition

    sys.path.insert(0, str(args.repo.resolve()))
    from src.License_Plate_Recognition.model.LPRNet import build_lprnet
    from src.semantic_segmentation.models.hrnet import hrnet

    torch.set_num_threads(3)
    weights = args.repo / "weights"
    reader = build_lprnet(lpr_max_len=16, class_num=37).eval()
    reader.load_state_dict(
        torch.load(
            args.checkpoint or weights / "best_lprnet.pth",
            weights_only=True,
            map_location="cpu",
        )
    )
    ocr = PaddleOCR(
        text_detection_model_name="PP-OCRv5_mobile_det",
        text_recognition_model_name="en_PP-OCRv5_mobile_rec",
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
        device="cpu",
        enable_mkldnn=False,
        cpu_threads=3,
    )
    if args.crops:
        direct = TextRecognition(
            model_name="en_PP-OCRv5_mobile_rec",
            device="cpu",
            enable_mkldnn=False,
            cpu_threads=3,
        )
        counts = {key: Counter() for key in ("paddle", "paddle-direct", "lprnet")}
        photos = {p.stem: p for p in args.source.rglob("*.jpg")}
        for xml in sorted(args.source.rglob("*.xml")):
            for obj in ET.parse(xml).findall(".//object"):
                truth = obj.findtext(
                    "./attributes/attribute[name='number_plate_text']/value"
                )
                if not truth:
                    continue
                image = cv2.imread(str(photos[xml.stem]))
                x, y, r, b = (
                    round(float(obj.findtext("bndbox/" + k)))
                    for k in ("xmin", "ymin", "xmax", "ymax")
                )
                crop = image[y:b, x:r].copy()
                line = next(iter(direct.predict(crop)))
                rgb = Image.fromarray(cv2.cvtColor(crop, cv2.COLOR_BGR2RGB))
                values = {
                    "paddle": summarize(paddle_candidates(ocr, crop), 0.75)["plate"],
                    "paddle-direct": plate_text(line["rec_text"])
                    if line["rec_score"] >= 0.75
                    else None,
                    "lprnet": plate_text(decode(reader(tensor(rgb)[None])[0])),
                }
                for key, value in values.items():
                    correct = value and value.replace(" ", "") == re.sub(
                        "[^A-Z0-9]", "", truth.upper()
                    )
                    counts[key][
                        "exact" if correct else "wrong" if value else "abstain"
                    ] += 1
        print(counts)
        return
    detector = torch.nn.DataParallel(hrnet()).eval()
    checkpoint = torch.load(
        args.detector_checkpoint or weights / "best_semantic.pth",
        weights_only=True,
        map_location="cpu",
    )
    detector.load_state_dict(checkpoint["state_dict"])
    threshold = checkpoint["threshold"] if args.detector_checkpoint else None
    minimum_area = checkpoint.get("minimum_area", 12)
    input_size = checkpoint.get("input_size", SIZE)
    if (
        not isinstance(input_size, int)
        or not 224 <= input_size <= 1280
        or input_size % 32
    ):
        parser.error("Invalid detector input size")
    if args.hybrid_only:
        image = cv2.imread(str(args.source))
        if image is None:
            parser.error("Cannot decode the supplied photo")
        found = {}
        for crop in detector_crops(
            image, detector, threshold, minimum_area, input_size
        ):
            scaled = cv2.resize(crop, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
            for plate, confidence in paddle_candidates(ocr, scaled).items():
                found[plate] = max(found.get(plate, 0), confidence)
        print(json.dumps(summarize(found, 0.75), indent=2))
        return

    def read_photo(path):
        image = cv2.imread(str(path))
        if image is None:
            raise ValueError(f"Cannot decode {path}")
        whole = summarize(paddle_candidates(ocr, image), 0.75)["plate"]
        results = {"paddle": [whole], "detector+paddle": [], "detector+lprnet": []}
        for crop in detector_crops(
            image, detector, threshold, minimum_area, input_size
        ):
            scaled = cv2.resize(crop, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
            results["detector+paddle"].append(
                summarize(paddle_candidates(ocr, scaled), 0.75)["plate"]
            )
            rgb = Image.fromarray(cv2.cvtColor(crop, cv2.COLOR_BGR2RGB))
            results["detector+lprnet"].append(
                plate_text(decode(reader(tensor(rgb)[None])[0]))
            )
        return results

    if args.source.is_file():
        print(json.dumps(read_photo(args.source), indent=2))
        return
    if not args.source.is_dir():
        parser.error("Supply an existing photo or dataset directory")
    photos = {p.stem: p for p in args.source.rglob("*.jpg")}
    scores = {
        method: Counter() for method in ("paddle", "detector+paddle", "detector+lprnet")
    }
    for xml in sorted(args.source.rglob("*.xml")):
        expected = {
            re.sub("[^A-Z0-9]", "", v.text.upper())
            for v in ET.parse(xml).findall(
                ".//attribute[name='number_plate_text']/value"
            )
            if v.text
        }
        if not expected:
            continue
        results = read_photo(photos[xml.stem])
        for method, values in results.items():
            proposed = {v.replace(" ", "") for v in values if v}
            scores[method].update(
                exact=len(expected & proposed),
                wrong=len(proposed - expected),
                missed=len(expected - proposed),
            )
    print(scores)


if __name__ == "__main__":
    main()
