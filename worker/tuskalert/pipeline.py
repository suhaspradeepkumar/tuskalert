"""The core: one S3 upload event in -> detection -> sighting saved -> alert if needed.

Reliability rules this code follows:
  * Anything that goes wrong RAISES. The worker then leaves the SQS message alone, SQS
    retries it, and after 3 failed tries it moves to the dead-letter queue. Nothing is lost.
  * SQS can deliver the same message twice. A photo already marked `done` is skipped,
    so nobody gets a duplicate alert.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from urllib.parse import unquote_plus

from . import imaging
from .alerts import Alerter
from .cameras import CameraRegistry
from .config import Settings
from .detector import Detector, FakeDetector
from .metrics import emit
from .rules import Decision, decide
from .store import SightingStore

log = logging.getLogger(__name__)

IMAGE_TYPES = (".jpg", ".jpeg", ".png")


def parse_event_time(value: str | None) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class Pipeline:
    def __init__(self, s3, store: SightingStore, detector: Detector, alerter: Alerter,
                 settings: Settings, cameras: CameraRegistry):
        self.s3 = s3
        self.store = store
        self.detector = detector
        self.alerter = alerter
        self.s = settings
        self.cameras = cameras

    def handle_message(self, body: dict) -> list[str]:
        """Takes a parsed S3 event notification. Returns one outcome per record."""
        if body.get("Event") == "s3:TestEvent":  # S3 sends this once when notifications are set up
            return ["test-event"]
        outcomes = []
        for rec in body.get("Records", []):
            bucket = rec["s3"]["bucket"]["name"]
            key = unquote_plus(rec["s3"]["object"]["key"])  # S3 URL-encodes keys in events
            outcomes.append(self.process(bucket, key, parse_event_time(rec.get("eventTime"))))
        return outcomes

    def process(self, bucket: str, key: str, uploaded_at: datetime) -> str:
        if not key.lower().endswith(IMAGE_TYPES):
            log.info("skipping non-image object %s", key)
            return "skipped"

        existing = self.store.get(key)
        if existing and existing.get("done"):
            log.info("already processed %s, skipping duplicate delivery", key)
            return "duplicate"

        started = time.monotonic()
        data = self.s3.get_object(Bucket=bucket, Key=key)["Body"].read()
        raw, image = imaging.open_image(data)  # corrupt file -> raises -> retried -> DLQ

        if isinstance(self.detector, FakeDetector):
            self.detector.last_name = key
        detections = self.detector.detect(image)

        photo_time = imaging.taken_at(raw, self.s.tz) or uploaded_at.astimezone(self.s.tz)
        decision = decide(detections, photo_time, self.s)
        camera = self.cameras.for_key(key)
        processing_ms = round((time.monotonic() - started) * 1000)

        self.store.save({
            "image_key": key,
            "bucket": bucket,
            "camera_id": camera.id,
            "camera_name": camera.name,
            "photo_time": photo_time.isoformat(),
            "uploaded_at": uploaded_at.isoformat(),
            "kind": decision.kind or "none",
            "reason": decision.reason,
            "detections": detections,
            "processing_ms": processing_ms,
            "done": False,
            "alert_sent": False,
        })

        if decision.alert:
            self.alerter.send(self._caption(decision, camera, photo_time),
                              imaging.annotate(image, decision.animals + decision.people))

        latency_ms = max(0, round((datetime.now(timezone.utc) - uploaded_at).total_seconds() * 1000))
        self.store.mark_done(key, alerted=decision.alert, latency_ms=latency_ms)
        emit({
            "ImagesProcessed": (1, "Count"),
            "AlertsSent": (1 if decision.alert else 0, "Count"),
            "ProcessingTime": (processing_ms, "Milliseconds"),
            "EndToEndLatency": (latency_ms, "Milliseconds"),
        })
        log.info("processed %s: %s (%s ms, %s ms since upload)", key, decision.reason, processing_ms, latency_ms)
        return "alerted" if decision.alert else "logged"

    @staticmethod
    def _caption(decision: Decision, camera, photo_time: datetime) -> str:
        title = "🐘 Animal detected" if decision.kind == "animal" else "🚨 Person detected at night"
        lines = [title, f"📍 {camera.name}", f"🕒 {photo_time:%d %b %Y, %I:%M %p}", decision.reason]
        if camera.map_link:
            lines.append(camera.map_link)
        return "\n".join(lines)
