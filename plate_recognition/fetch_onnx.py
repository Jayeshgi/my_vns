"""Fetch the pinned model files used by the offline detector and benchmark."""

import argparse
import os
import shutil
from hashlib import file_digest
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

from detect import CACHE, DETECTOR, READER

YOLO_URL = "https://github.com/ankandrew/open-image-models/releases/download/assets"
MODELS = {
    "yolo-v9-s-608.onnx": (
        YOLO_URL + "/yolo-v9-s-608-license-plates-end2end.onnx",
        "2b878b38d9aa07b6ddc3ea75c4ffcb39869bc5c218e0a14002f60ab2f7b0be9a",
    ),
    "yolo-v9-t-640.onnx": (
        YOLO_URL + "/yolo-v9-t-640-license-plates-end2end.onnx",
        "c3c1026ca7d0585dd88084d68182dd897113712fa734ae1557ca70174440c076",
    ),
    "plate_rtdetr.onnx": (
        "https://huggingface.co/Topurrra/rtdetr-license-plate-detection-onnx/"
        "resolve/aecb24a78e31cea03f59b83156d55dde84f20d94/plate_rtdetr.onnx",
        "50f9bf9d7eaa97ade59063ba608107203d0575a84c0fb27e0ebf3bab6f594366",
    ),
    "cct_s_v2_global.onnx": (
        "https://github.com/ankandrew/cnn-ocr-lp/releases/download/arg-plates/cct_s_v2_global.onnx",
        "384bbbd2cea3ef54761d3df70822ef3a349ee1a112aeafddbe0e3ba06bc6e47b",
    ),
}


def checksum(path):
    with path.open("rb") as file:
        return file_digest(file, "sha256").hexdigest()


def fetch(directory, name):
    destination = directory / name
    url, digest = MODELS[name]
    if destination.is_file() and checksum(destination) == digest:
        return
    with NamedTemporaryFile(dir=directory, suffix=".part", delete=False) as handle:
        temporary = Path(handle.name)
    try:
        with urlopen(url, timeout=90) as response, temporary.open("wb") as out:
            shutil.copyfileobj(response, out)
        if checksum(temporary) != digest:
            raise ValueError(f"SHA-256 mismatch for {name}")
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, default=CACHE)
    parser.add_argument(
        "--benchmark", action="store_true", help="Also download comparison detectors"
    )
    args = parser.parse_args()
    args.model_dir.mkdir(parents=True, exist_ok=True)
    for filename in MODELS if args.benchmark else (DETECTOR, READER):
        fetch(args.model_dir, filename)
        print(f"Verified {args.model_dir / filename}")
