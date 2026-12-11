"""Image helpers: open uploads safely, read the camera's timestamp, draw boxes for alerts."""

from __future__ import annotations

import io
from datetime import datetime, tzinfo

from PIL import Image, ImageDraw, ImageFont, ImageOps

EXIF_IFD = 0x8769
DATETIME_ORIGINAL = 36867
DATETIME = 306
COLOURS = {"1": (0, 200, 120), "2": (255, 80, 80), "3": (255, 200, 0)}
LABELS = {"1": "animal", "2": "person", "3": "vehicle"}


def open_image(data: bytes) -> tuple[Image.Image, Image.Image]:
    """Returns (raw image for EXIF, upright RGB image). Raises on corrupt files."""
    raw = Image.open(io.BytesIO(data))
    raw.load()  # forces a full decode, so a truncated/corrupt file fails here
    upright = ImageOps.exif_transpose(raw).convert("RGB")
    return raw, upright


def taken_at(raw: Image.Image, tz: tzinfo) -> datetime | None:
    """Camera-trap time from EXIF, treated as local camera time. None if missing."""
    try:
        exif = raw.getexif()
        value = exif.get_ifd(EXIF_IFD).get(DATETIME_ORIGINAL) or exif.get(DATETIME)
        if not value:
            return None
        return datetime.strptime(str(value).strip(), "%Y:%m:%d %H:%M:%S").replace(tzinfo=tz)
    except (ValueError, KeyError, AttributeError):
        return None


def annotate(image: Image.Image, detections: list[dict], max_side: int = 1280) -> bytes:
    """Draws boxes on a copy, shrinks it for Telegram, returns JPEG bytes."""
    img = image.copy()
    img.thumbnail((max_side, max_side))
    draw = ImageDraw.Draw(img)
    w, h = img.size
    line = max(3, w // 250)
    try:
        font = ImageFont.load_default(size=max(14, w // 45))
    except TypeError:  # Pillow < 10.1
        font = ImageFont.load_default()
    for d in detections:
        x, y, bw, bh = d["bbox"]
        box = [x * w, y * h, (x + bw) * w, (y + bh) * h]
        colour = COLOURS.get(d["category"], (255, 255, 255))
        draw.rectangle(box, outline=colour, width=line)
        label = f" {LABELS.get(d['category'], '?')} {d['conf']:.0%} "
        tl, tt, tr, tb = draw.textbbox((0, 0), label, font=font)
        lx, ly = box[0], max(0, box[1] - (tb - tt) - 6)
        draw.rectangle([lx, ly, lx + (tr - tl), ly + (tb - tt) + 6], fill=colour)
        draw.text((lx - tl, ly + 3 - tt), label, fill=(0, 0, 0), font=font)
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=85)
    return out.getvalue()
