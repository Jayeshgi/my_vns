"""Download a bounded sample of the CC BY 4.0 IURS detector dataset."""

import argparse
import json
import random
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

import requests

URL = "https://data.mendeley.com/public-files/datasets/sxrnr7hwtk/files/dbdc1d8c-8e79-464e-920d-6e298b31bcc7/file_downloaded"
LENGTH = 1234553038
BLOCK = 2**21


def fetch(url, start, end):
    with requests.get(
        url,
        headers={"Range": f"bytes={start}-{end}", "Accept-Encoding": "identity"},
        stream=True,
        timeout=(15, 45),
    ) as response:
        if (
            response.status_code != 206
            or response.headers.get("Content-Range") != f"bytes {start}-{end}/{LENGTH}"
        ):
            raise ValueError(f"Unexpected range response: {response.status_code}")
        content = response.content
        if len(content) != end - start + 1:
            raise ValueError("Incomplete archive range")
    return start, content


def matching_entries(entries, fold, occupied, rng):
    bins = {}
    for entry in entries:
        if not entry.filename.startswith(
            fold + "/"
        ) or not entry.filename.lower().endswith(".jpg"):
            continue
        key = PurePosixPath(entry.filename).name.split(".rf.", 1)[0].casefold()
        if key not in occupied:
            bins.setdefault(entry.header_offset // BLOCK, []).append((key, entry))
    blocks = sorted(bins)
    rng.shuffle(blocks)
    chosen = []
    for block in blocks[: {"train": 20, "valid": 4, "test": 4}[fold]]:
        for key, entry in bins[block]:
            if key not in occupied:
                occupied.add(key)
                chosen.append(entry)
    return chosen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    args.destination.mkdir(parents=True, exist_ok=True)
    index = args.destination / "iurs-probe.zip"
    tail_size = 6_000_000
    url = URL
    # Resolve the redirect once before issuing parallel reads.
    with requests.head(URL, allow_redirects=True, timeout=(15, 30)) as response:
        response.raise_for_status()
        url = response.url
    if not index.exists():
        offset, tail = fetch(url, LENGTH - tail_size, LENGTH - 1)
        with index.open("wb") as out:
            out.seek(offset)
            out.write(tail)
    with ZipFile(index) as archive:
        entries = archive.infolist()
    rng = random.Random(20261206)
    occupied = set()
    splits = {
        fold: matching_entries(entries, fold, occupied, rng)
        for fold in ("test", "valid", "train")
    }
    annotations = {
        fold: next(e for e in entries if e.filename == f"{fold}/_annotations.coco.json")
        for fold in splits
    }
    blocks = set()
    for entry in [
        *annotations.values(),
        *(e for group in splits.values() for e in group),
    ]:
        end = min(LENGTH - 1, entry.header_offset + entry.compress_size + 2048)
        blocks.update(range(entry.header_offset // BLOCK, end // BLOCK + 1))
    print(
        f"Fetching {len(blocks)} archive blocks for {sum(map(len, splits.values()))} candidate images",
        flush=True,
    )
    with ThreadPoolExecutor(max_workers=10) as pool, index.open("r+b") as out:
        for offset, data in pool.map(
            lambda block: fetch(
                url, block * BLOCK, min(LENGTH, (block + 1) * BLOCK) - 1
            ),
            sorted(blocks),
        ):
            out.seek(offset)
            out.write(data)
    manifest = {}
    with ZipFile(index) as archive:
        for fold, entries in splits.items():
            coco = json.loads(archive.read(annotations[fold]))
            images = {row["file_name"]: row for row in coco["images"]}
            categories = {
                row["id"]
                for row in coco["categories"]
                if "plate" in row["name"].lower()
            }
            if not categories:
                raise ValueError(
                    f"Could not identify plate categories: {coco['categories']}"
                )
            boxes = {}
            for annotation in coco["annotations"]:
                if annotation["category_id"] in categories and not annotation.get(
                    "iscrowd"
                ):
                    boxes.setdefault(annotation["image_id"], []).append(
                        annotation["bbox"]
                    )
            folder = args.destination / fold
            folder.mkdir(exist_ok=True)
            manifest[fold] = []
            for entry in entries:
                name = PurePosixPath(entry.filename).name
                row = images.get(name)
                if not row or row["id"] not in boxes:
                    continue
                width, height = row["width"], row["height"]
                labels = [
                    (
                        max(0.0, x / width),
                        max(0.0, y / height),
                        min(1.0, (x + w) / width),
                        min(1.0, (y + h) / height),
                    )
                    for x, y, w, h in boxes[row["id"]]
                    if w > 0 and h > 0
                ]
                if labels:
                    (folder / name).write_bytes(archive.read(entry))
                    manifest[fold].append((f"{fold}/{name}", labels))
    (args.destination / "iurs-sample.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )
    print(Counter({fold: len(group) for fold, group in manifest.items()}), flush=True)


if __name__ == "__main__":
    main()
