import io
import os
import sys

import pytest
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("AWS_ACCESS_KEY_ID", "testing")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "testing")
os.environ.setdefault("AWS_DEFAULT_REGION", "ap-south-1")


def make_jpeg(exif_time: str | None = None, size=(640, 480)) -> bytes:
    img = Image.new("RGB", size, (40, 90, 40))
    out = io.BytesIO()
    if exif_time:
        exif = Image.Exif()
        exif[306] = exif_time  # DateTime, "YYYY:MM:DD HH:MM:SS"
        img.save(out, format="JPEG", exif=exif)
    else:
        img.save(out, format="JPEG")
    return out.getvalue()


@pytest.fixture
def jpeg():
    return make_jpeg
