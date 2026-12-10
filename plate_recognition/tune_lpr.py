"""Reproducible LPRNet experiment. Pass the upstream checkout and output checkpoint."""

import argparse
import random
import re
import string
import sys
import xml.etree.ElementTree as ET
from copy import deepcopy
from itertools import groupby
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps
from recognize import STATE_CODES, plate_text

ALPHABET = string.digits + string.ascii_uppercase
BLANK = len(ALPHABET)


def tensor(image):
    pixels = np.asarray(
        image.convert("RGB").resize((94, 24), Image.Resampling.BILINEAR)
    )
    bgr = pixels[:, :, ::-1].astype(np.float32)
    return torch.from_numpy(((bgr - 127.5) / 128).transpose(2, 0, 1))


def synthetic(rng):
    prefix = rng.choice(sorted(STATE_CODES)) + f"{rng.randrange(1, 100):02}"
    series = "".join(rng.choices(string.ascii_uppercase, k=rng.choice([1, 2, 2, 3])))
    serial = f"{rng.randrange(10000):04}"
    label = prefix + series + serial
    font = ImageFont.truetype(
        rng.choice(["arial.ttf", "arialbd.ttf", "consolab.ttf"]), 34
    )
    text = rng.choice(["", " "]).join([prefix, series, serial])
    left, top, right, bottom = font.getbbox(text)
    pad = rng.randint(2, 8)
    image = Image.new(
        "RGB",
        (right - left + 2 * pad, bottom - top + 2 * pad),
        rng.choice(["white", "lightgrey", "gold"]),
    )
    ImageDraw.Draw(image).text((pad - left, pad - top), text, font=font, fill="black")
    image = image.rotate(
        rng.uniform(-3, 3), Image.Resampling.BILINEAR, fillcolor=image.getpixel((0, 0))
    )
    return tensor(image.filter(ImageFilter.GaussianBlur(rng.uniform(0, 0.8)))), label


def decode(logits):
    return "".join(
        ALPHABET[c] for c, _ in groupby(logits.argmax(0).tolist()) if c != BLANK
    )


@torch.no_grad()
def score(model, samples):
    exact = wrong = raw_exact = 0
    for x, label in samples:
        raw = decode(model(x.unsqueeze(0))[0])
        raw_exact += raw == label
        formatted = plate_text(raw)
        if formatted:
            if formatted.replace(" ", "") == label:
                exact += 1
            else:
                wrong += 1
    return dict(
        total=len(samples),
        raw_exact=raw_exact,
        exact=exact,
        wrong=wrong,
        abstain=len(samples) - exact - wrong,
    )


def real_records(root):
    photos = {p.stem: p for p in root.rglob("*.jpg")}
    for xml in sorted(root.rglob("*.xml")):
        document = ET.parse(xml)
        for obj in document.findall(".//object"):
            text = obj.findtext(
                "./attributes/attribute[name='number_plate_text']/value"
            )
            if not text:
                continue
            box = tuple(
                round(float(obj.findtext("bndbox/" + k)))
                for k in ("xmin", "ymin", "xmax", "ymax")
            )
            with Image.open(photos[xml.stem]) as image:
                aligned = ImageOps.exif_transpose(image)
                size = tuple(
                    int(document.findtext("size/" + key)) for key in ("width", "height")
                )
                if aligned.size != size:
                    raise ValueError(
                        f"Annotation dimensions disagree with oriented photo: {xml}"
                    )
                yield (
                    xml.stem,
                    tensor(aligned.crop(box)),
                    re.sub("[^A-Z0-9]", "", text.upper()),
                )


def fit_real_head(model, examples):
    """Brief calibration with slight input jitter. Keep pretrained features and BN frozen."""
    model.requires_grad_(False)
    model.container.requires_grad_(True)
    optimizer = torch.optim.AdamW(model.container.parameters(), lr=0.0003)
    rng = random.Random(1731)
    criterion = torch.nn.CTCLoss(blank=BLANK)
    for _ in range(30):
        batch = rng.choices(examples, k=8)
        images, labels = zip(*batch)
        pixels = torch.stack(
            [x * rng.uniform(0.85, 1.15) + rng.uniform(-0.1, 0.1) for x in images]
        )
        logits = model(pixels).log_softmax(1).permute(2, 0, 1)
        targets = torch.tensor([ALPHABET.index(c) for label in labels for c in label])
        loss = criterion(
            logits, targets, (logits.size(0),) * len(batch), tuple(map(len, labels))
        )
        optimizer.zero_grad()
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.container.parameters(), 1)
        optimizer.step()


def grouped_trial(original, records, checkpoint):
    # Join images sharing a label before splitting, including transitive matches.
    groups = []
    for name, x, label in records:
        merged = [(name, x, label)]
        separate = []
        for group in groups:
            if any(row[0] == name or row[2] == label for row in group):
                merged.extend(group)
            else:
                separate.append(group)
        groups = separate + [merged]
    random.Random(1729).shuffle(groups)
    total = dict(total=0, raw_exact=0, exact=0, wrong=0, abstain=0)
    for fold in range(5):
        train, valid = [], []
        for index, group in enumerate(groups):
            (valid if index % 5 == fold else train).extend(
                (x, label) for _, x, label in group
            )
        if not train or not valid:
            raise ValueError("Need at least five independent labeled groups")
        model = deepcopy(original)
        fit_real_head(model, train)
        for key, value in score(model, valid).items():
            total[key] += value
    examples = [(x, label) for _, x, label in records]
    baseline = score(original, examples)
    print("groups", len(groups), "baseline", baseline, "out-of-fold", total)
    if total["exact"] > baseline["exact"] and total["wrong"] <= baseline["wrong"]:
        fit_real_head(original, examples)
        torch.save(original.state_dict(), checkpoint)
        print("saved candidate", checkpoint)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("archive", type=Path)
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("--grouped-real", action="store_true")
    args = parser.parse_args()
    sys.path.insert(0, str(args.repo.resolve()))
    from src.License_Plate_Recognition.model.LPRNet import build_lprnet

    torch.set_num_threads(4)
    torch.manual_seed(1729)
    model = build_lprnet(lpr_max_len=16, class_num=37).eval()
    model.load_state_dict(
        torch.load(
            args.repo / "weights/best_lprnet.pth", map_location="cpu", weights_only=True
        )
    )
    if args.grouped_real:
        grouped_trial(model, list(real_records(args.archive)), args.checkpoint)
        return
    original = deepcopy(model)
    model.requires_grad_(False)
    model.container.requires_grad_(True)
    model.backbone[20].requires_grad_(True)
    optimizer = torch.optim.AdamW(
        [
            {"params": model.backbone[20].parameters(), "lr": 0.0001},
            {"params": model.container.parameters(), "lr": 0.0003},
        ]
    )
    criterion = torch.nn.CTCLoss(blank=BLANK)
    train_rng, val_rng = random.Random(1729), random.Random(1730)
    validation = [synthetic(val_rng) for _ in range(96)]
    val_labels = {label for _, label in validation}
    best_score = score(model, validation)["raw_exact"]
    best = deepcopy(model.state_dict())
    best_step = 0
    print("validation baseline", best_score, flush=True)
    for step in range(1, 301):
        batch = []
        while len(batch) < 12:
            example = synthetic(train_rng)
            if example[1] not in val_labels:
                batch.append(example)
        images, labels = zip(*batch)
        outputs = model(torch.stack(images)).log_softmax(1).permute(2, 0, 1)
        targets = torch.tensor([ALPHABET.index(c) for label in labels for c in label])
        loss = criterion(
            outputs, targets, (outputs.size(0),) * len(batch), tuple(map(len, labels))
        )
        optimizer.zero_grad()
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1)
        optimizer.step()
        if step % 30 == 0:
            matches = score(model, validation)["raw_exact"]
            print("validation", step, matches, flush=True)
            if matches > best_score:
                best, best_score, best_step = (
                    deepcopy(model.state_dict()),
                    matches,
                    step,
                )
    model.load_state_dict(best)
    torch.save(best, args.checkpoint)
    real = [(x, label) for _, x, label in real_records(args.archive)]
    print(
        "selected step",
        best_step,
        "real baseline",
        score(original, real),
        "real selected",
        score(model, real),
    )


if __name__ == "__main__":
    main()
