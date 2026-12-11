"""Run the detector on a folder of photos on your laptop. No AWS needed.

    python -m tuskalert.local photos/ --out out/            # prints results, saves boxed images
    python -m tuskalert.local photos/ --send                # also sends Telegram alerts
    DETECTOR=fake python -m tuskalert.local photos/         # no model, decides from file names
"""

from __future__ import annotations

import argparse
import logging
import os
import time
from datetime import datetime

from . import imaging
from .alerts import build_alerter
from .cameras import CameraRegistry
from .config import Settings
from .detector import FakeDetector, build_detector
from .pipeline import IMAGE_TYPES, Pipeline
from .rules import decide


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    p = argparse.ArgumentParser(description="TuskAlert local run")
    p.add_argument("folder")
    p.add_argument("--out", default="out", help="where to save images with boxes drawn")
    p.add_argument("--camera", default="cam-01", help="camera id to label alerts with")
    p.add_argument("--send", action="store_true", help="send Telegram alerts (needs env vars)")
    a = p.parse_args()

    s = Settings.from_env()
    detector = build_detector(s.detector, s.model_path)
    alerter = build_alerter(s.telegram_token, s.telegram_chat_id) if a.send else None
    cam = CameraRegistry.from_file(s.cameras_file).for_key(f"uploads/{a.camera}/x.jpg")
    os.makedirs(a.out, exist_ok=True)

    files = sorted(f for f in os.listdir(a.folder) if f.lower().endswith(IMAGE_TYPES))
    if not files:
        raise SystemExit(f"no .jpg/.jpeg/.png files in {a.folder}")
    for name in files:
        path = os.path.join(a.folder, name)
        started = time.monotonic()
        with open(path, "rb") as f:
            raw, image = imaging.open_image(f.read())
        if isinstance(detector, FakeDetector):
            detector.last_name = name
        detections = detector.detect(image)
        when = imaging.taken_at(raw, s.tz) or datetime.now(s.tz)
        d = decide(detections, when, s)
        ms = round((time.monotonic() - started) * 1000)
        print(f"{'ALERT ' if d.alert else 'ok    '} {name}: {d.reason} ({ms} ms)")
        boxed = imaging.annotate(image, d.animals + d.people)
        with open(os.path.join(a.out, os.path.splitext(name)[0] + "_boxed.jpg"), "wb") as f:
            f.write(boxed)
        if d.alert and alerter:
            alerter.send(Pipeline._caption(d, cam, when), boxed)


if __name__ == "__main__":
    main()
