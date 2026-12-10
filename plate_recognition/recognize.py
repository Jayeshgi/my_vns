"""Read an Indian registration number from one image, without calling VNS."""

import argparse
import json
import math
import os
import re
import sys
import unicodedata
from contextlib import redirect_stdout
from dataclasses import dataclass
from pathlib import Path

STATE_CODES = frozenset(
    "AN AP AR AS BR CG CH DD DL DN GA GJ HP HR JH JK KA KL LA LD MH ML MN MP MZ NL OD OR PB PY RJ SK TN TR TS TG UK UP UA WB".split()
)
STATE_PLATE = re.compile(r"([A-Z]{2})([0-9]{1,2})([A-Z]{1,3})([0-9]{4})")
STATE_PLATE_WITH_O = re.compile(r"([A-Z]{2})([0-9O]{1,2})([A-Z]{1,3})([0-9O]{4})")
BH_PLATE = re.compile(r"([0-9]{2})(BH)([0-9]{4})([A-Z]{1,2})")


@dataclass(frozen=True)
class Line:
    text: str
    score: float
    box: tuple[float, float, float, float]


def plate_text(text: str) -> str | None:
    """Validate the entire OCR candidate and preserve leading zeros."""
    normalized = unicodedata.normalize("NFKC", text).upper()
    compact = "".join(
        str(unicodedata.decimal(char, char))
        for char in normalized
        if not char.isspace() and char not in "-‐‑–—"
    )
    parts = STATE_PLATE.fullmatch(compact) or STATE_PLATE_WITH_O.fullmatch(compact)
    if parts and parts[1] in STATE_CODES:
        return " ".join(
            (
                parts[1] + parts[2].replace("O", "0"),
                parts[3],
                parts[4].replace("O", "0"),
            )
        )
    parts = BH_PLATE.fullmatch(compact)
    return " ".join(parts.groups()) if parts else None


def nearby(first: Line, second: Line) -> bool:
    ax, ay, ar, ab = first.box
    bx, by, br, bb = second.box
    height = max(ab - ay, bb - by)
    same_row = abs((ay + ab) - (by + bb)) <= height * 0.8
    if same_row:
        return ax < bx and -height * 0.25 <= bx - ar <= height * 1.5
    overlap = min(ar, br) - max(ax, bx)
    return ay < by and overlap > 0 and -height * 0.25 <= by - ab <= height * 1.2


def candidates(lines: list[Line]) -> dict[str, float]:
    """Read individual lines and adjacent fragments on one or two plate rows."""
    found: dict[str, float] = {}

    def add(group: tuple[Line, ...]) -> None:
        plate = plate_text(" ".join(line.text for line in group))
        if plate:
            score = min(line.score for line in group)
            found[plate] = max(found.get(plate, 0), score)

    for first in lines:
        add((first,))
        for second in lines:
            if not nearby(first, second):
                continue
            add((first, second))
            for third in lines:
                if third is not first and nearby(second, third):
                    add((first, second, third))
    return found


def summarize(found: dict[str, float], minimum: float) -> dict:
    ranked = sorted(found.items(), key=lambda pair: (-pair[1], pair[0]))
    eligible = [plate for plate, score in ranked if score >= minimum]
    if len(eligible) == 1:
        status = "candidate"
    elif len(eligible) > 1:
        status = "ambiguous"
    else:
        status = "low_confidence" if ranked else "no_match"
    return {
        "status": status,
        "plate": eligible[0] if status == "candidate" else None,
        "candidates": [
            {"plate": plate, "ocr_score": round(score, 4)} for plate, score in ranked
        ],
    }


def recognize(
    image: Path,
    minimum: float = 0.75,
    *,
    devanagari: bool = False,
    cropped: bool = False,
) -> dict:
    # Cached weights work offline without probing model hosts on each invocation.
    os.environ.setdefault("PADDLE_PDX_MODEL_SOURCE", "bos")
    os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
    from paddleocr import PaddleOCR, TextRecognition

    reader_name = (
        "devanagari_PP-OCRv5_mobile_rec" if devanagari else "en_PP-OCRv5_mobile_rec"
    )
    if cropped:
        reader = TextRecognition(
            model_name=reader_name, device="cpu", enable_mkldnn=False
        )
        row = next(iter(reader.predict(str(image))))
        plate = plate_text(row["rec_text"])
        return summarize({plate: float(row["rec_score"])} if plate else {}, minimum)

    model = PaddleOCR(
        text_detection_model_name="PP-OCRv5_mobile_det",
        text_recognition_model_name=reader_name,
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
        enable_mkldnn=False,
        device="cpu",
    )
    found: dict[str, float] = {}
    for page in model.predict(str(image)):
        lines = [
            Line(text, float(score), tuple(float(coord) for coord in box))
            for text, score, box in zip(
                page["rec_texts"], page["rec_scores"], page["rec_boxes"]
            )
            if text.strip() and math.isfinite(score)
        ]
        for plate, score in candidates(lines).items():
            found[plate] = max(found.get(plate, 0), score)
    return summarize(found, minimum)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path, help="Path to a JPG, PNG or WEBP photo")
    parser.add_argument("--minimum-score", type=float, default=0.75)
    parser.add_argument(
        "--cropped",
        action="store_true",
        help="Read a tightly cropped single-row plate directly",
    )
    parser.add_argument(
        "--devanagari",
        action="store_true",
        help="Use the Marathi/Devanagari OCR model for mixed-script plates",
    )
    args = parser.parse_args()
    if not 0 < args.minimum_score <= 1:
        parser.error("--minimum-score must be greater than 0 and at most 1")
    if not args.image.is_file() or args.image.suffix.lower() not in {
        ".jpg",
        ".jpeg",
        ".png",
        ".webp",
    }:
        parser.error("Provide an existing JPG, PNG or WEBP image")
    try:
        with redirect_stdout(sys.stderr):
            result = recognize(
                args.image,
                args.minimum_score,
                devanagari=args.devanagari,
                cropped=args.cropped,
            )
    except Exception as exc:
        print(f"OCR failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
