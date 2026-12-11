"""Animal detection.

MegaDetector (https://github.com/agentmorris/MegaDetector) finds animals, people and
vehicles in camera-trap images. It does NOT name the species; see README "Roadmap".

Every detector returns a list of dicts:
    {"category": "1" | "2" | "3", "conf": 0.0-1.0, "bbox": [x, y, w, h]}   # bbox normalised 0-1
Categories: 1 = animal, 2 = person, 3 = vehicle.
"""

from __future__ import annotations

import logging
from typing import Protocol

from PIL import Image

log = logging.getLogger(__name__)

CATEGORY_NAMES = {"1": "animal", "2": "person", "3": "vehicle"}


class Detector(Protocol):
    def detect(self, image: Image.Image) -> list[dict]: ...


class MegaDetector:
    """Wraps the `megadetector` pip package. Loads the model once, at startup."""

    def __init__(self, model_path: str, min_conf: float = 0.1):
        # Imported here so tests and CI don't need PyTorch installed.
        from megadetector.detection.run_detector import load_detector

        log.info("loading MegaDetector from %s", model_path)
        self._model = load_detector(model_path, force_cpu=True)
        self._min_conf = min_conf

    def detect(self, image: Image.Image) -> list[dict]:
        result = self._model.generate_detections_one_image(
            image, image_id="upload", detection_threshold=self._min_conf
        )
        if result.get("failure"):
            raise RuntimeError(f"MegaDetector failed: {result['failure']}")
        return [
            {"category": str(d["category"]), "conf": float(d["conf"]), "bbox": list(d["bbox"])}
            for d in result.get("detections", [])
        ]


class FakeDetector:
    """For tests and cheap smoke tests: decides from a fixed answer or the file name.

    With no fixed answer, a file whose name contains "animal" or "elephant" gives an
    animal, "person" gives a person, anything else gives nothing.
    """

    def __init__(self, detections: list[dict] | None = None):
        self._fixed = detections
        self.last_name = ""

    def detect(self, image: Image.Image) -> list[dict]:
        if self._fixed is not None:
            return list(self._fixed)
        name = self.last_name.lower()
        if "animal" in name or "elephant" in name:
            return [{"category": "1", "conf": 0.93, "bbox": [0.3, 0.3, 0.4, 0.4]}]
        if "person" in name:
            return [{"category": "2", "conf": 0.88, "bbox": [0.4, 0.2, 0.15, 0.6]}]
        return []


def build_detector(kind: str, model_path: str) -> Detector:
    if kind == "fake":
        log.warning("using FakeDetector: results come from file names, not a model")
        return FakeDetector()
    if kind == "megadetector":
        return MegaDetector(model_path)
    raise ValueError(f"unknown DETECTOR={kind!r}, use 'megadetector' or 'fake'")
