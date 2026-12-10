"""Local companion for the VNS mobile scanner. Run with uvicorn on a trusted LAN."""

import asyncio
import base64
import binascii
from io import BytesIO

import numpy as np
from detect import CACHE, DETECTOR, READER, PlateDetector, PlateReader, analyze
from fastapi import Depends, HTTPException, Request
from PIL import Image, ImageOps, UnidentifiedImageError
from recognize import plate_text
from registration import registration_details
from starlette.concurrency import run_in_threadpool

from app.api.deps import get_current_user
from app.main import app

detector = PlateDetector(CACHE / DETECTOR)
reader = PlateReader(CACHE / READER)
scan_lock = asyncio.Lock()


def scan(encoded):
    try:
        with Image.open(BytesIO(base64.b64decode(encoded, validate=True))) as photo:
            if photo.width * photo.height > 52_000_000:
                raise HTTPException(413, "Choose a smaller photo.")
            pixels = np.asarray(ImageOps.exif_transpose(photo).convert("RGB"))
    except Image.DecompressionBombError as exc:
        raise HTTPException(413, "Choose a smaller photo.") from exc
    except (binascii.Error, OSError, ValueError, UnidentifiedImageError) as exc:
        raise HTTPException(400, "Could not read this photo.") from exc
    return analyze(np.ascontiguousarray(pixels[:, :, ::-1]), detector, reader)


@app.post("/scan", dependencies=[Depends(get_current_user)])
async def scan_photo(request: Request):
    async with scan_lock:
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > 24 * 1024 * 1024:
                raise HTTPException(413, "Choose a smaller photo.")
            data.extend(chunk)
        return await run_in_threadpool(scan, data)


@app.get("/registration", dependencies=[Depends(get_current_user)])
def lookup(number: str):
    plate = plate_text(number)
    if not plate:
        raise HTTPException(422, "Check the registration format.")
    return {"plate": plate, **registration_details(plate)}
