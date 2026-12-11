"""TuskAlert dashboard: a local web UI for the detection pipeline.

    python -m tuskalert.web                      # http://localhost:8000

Same design as the cloud version, in miniature: uploads go into a queue, one background
worker runs the model, results land in a sightings log, alerts go to Telegram if configured.
No extra packages: Python's standard library only.

Env vars: DATA_DIR (default /data), PHOTOS_DIR (default /photos), PORT (default 8000),
plus the usual DETECTOR, MODEL_PATH, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID.
"""

from __future__ import annotations

import json
import logging
import mimetypes
import os
import queue
import re
import threading
import time
import uuid
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

from . import imaging
from .alerts import LogAlerter, build_alerter
from .cameras import CameraRegistry
from .config import Settings
from .detector import FakeDetector, build_detector
from .pipeline import IMAGE_TYPES, Pipeline
from .rules import decide

log = logging.getLogger("tuskalert.web")
HERE = os.path.dirname(__file__)
MAX_UPLOAD = 25 * 1024 * 1024
SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


class App:
    def __init__(self, s: Settings, data_dir: str, photos_dir: str):
        self.s = s
        self.data_dir = data_dir
        self.photos_dir = photos_dir
        self.uploads = os.path.join(data_dir, "uploads")
        self.boxed = os.path.join(data_dir, "boxed")
        os.makedirs(self.uploads, exist_ok=True)
        os.makedirs(self.boxed, exist_ok=True)
        self.db_path = os.path.join(data_dir, "sightings.json")
        self.cameras = CameraRegistry.from_file(s.cameras_file)
        with open(s.cameras_file, encoding="utf-8") as f:
            self.camera_list = [{"id": k, "name": v.get("name", k)} for k, v in json.load(f).items()]
        self.alerter = build_alerter(s.telegram_token, s.telegram_chat_id)
        self.telegram_on = not isinstance(self.alerter, LogAlerter)
        self.jobs: queue.Queue = queue.Queue()
        self.lock = threading.Lock()
        self.current: str | None = None
        self.model_state = "loading"
        self.detector = None
        self.sightings = self._load()

    # ---------- sightings log ----------
    def _load(self) -> list[dict]:
        try:
            with open(self.db_path, encoding="utf-8") as f:
                return json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            return []

    def _save(self) -> None:
        tmp = self.db_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.sightings, f)
        os.replace(tmp, self.db_path)

    def add(self, item: dict) -> None:
        with self.lock:
            self.sightings.insert(0, item)
            self._save()

    def clear(self) -> None:
        with self.lock:
            self.sightings = []
            self._save()

    # ---------- queue + worker ----------
    def enqueue(self, path: str, name: str, camera: str) -> None:
        self.jobs.put({"path": path, "name": name, "camera": camera, "queued_at": time.time()})

    def worker(self) -> None:
        try:
            self.detector = build_detector(self.s.detector, self.s.model_path)
            self.model_state = "fake" if isinstance(self.detector, FakeDetector) else "ready"
        except Exception:
            log.exception("model failed to load")
            self.model_state = "failed"
            return
        while True:
            job = self.jobs.get()
            self.current = job["name"]
            try:
                self.add(self.process(job))
            except Exception as e:  # never let one bad photo stop the worker
                log.exception("failed on %s", job["name"])
                self.add(self._record(job, kind="error", alert=False, reason=f"Could not process: {e}"))
            finally:
                self.current = None
                self.jobs.task_done()

    def _record(self, job, **fields) -> dict:
        cam = self.cameras.for_key(f"uploads/{job['camera']}/x.jpg")
        return {
            "id": uuid.uuid4().hex[:12],
            "name": job["name"],
            "camera_id": cam.id,
            "camera_name": cam.name,
            "map": cam.map_link,
            "processed_at": datetime.now(self.s.tz).isoformat(timespec="seconds"),
            "wait_ms": round((time.time() - job["queued_at"]) * 1000),
            **fields,
        }

    def process(self, job: dict) -> dict:
        started = time.monotonic()
        with open(job["path"], "rb") as f:
            raw, image = imaging.open_image(f.read())
        if isinstance(self.detector, FakeDetector):
            self.detector.last_name = job["name"]
        detections = self.detector.detect(image)
        when = imaging.taken_at(raw, self.s.tz) or datetime.now(self.s.tz)
        d = decide(detections, when, self.s)
        ms = round((time.monotonic() - started) * 1000)

        shown = d.animals + d.people
        boxed_name = f"{uuid.uuid4().hex[:10]}.jpg"
        jpeg = imaging.annotate(image, shown)
        with open(os.path.join(self.boxed, boxed_name), "wb") as f:
            f.write(jpeg)

        rec = self._record(
            job,
            kind=d.kind or "none",
            alert=d.alert,
            reason=d.reason,
            best=max([x["conf"] for x in shown], default=None),
            counts={"animal": len(d.animals), "person": len(d.people)},
            photo_time=when.isoformat(timespec="seconds"),
            ms=ms,
            image=f"/images/{boxed_name}",
            telegram=None,
        )
        if d.alert and self.telegram_on:
            cam = self.cameras.for_key(f"uploads/{job['camera']}/x.jpg")
            try:
                self.alerter.send(Pipeline._caption(d, cam, when), jpeg)
                rec["telegram"] = "sent"
            except Exception as e:
                log.warning("telegram failed: %s", e)
                rec["telegram"] = "failed"
        return rec

    def status(self) -> dict:
        with self.lock:
            done = [x for x in self.sightings if x.get("kind") != "error"]
            times = [x["ms"] for x in done if "ms" in x]
            return {
                "model": self.model_state,
                "detector": "MegaDetector v5a" if self.s.detector == "megadetector" else "Fake (file names)",
                "telegram": self.telegram_on,
                "waiting": self.jobs.qsize(),
                "current": self.current,
                "processed": len(self.sightings),
                "alerts": sum(1 for x in self.sightings if x.get("alert")),
                "errors": sum(1 for x in self.sightings if x.get("kind") == "error"),
                "avg_ms": round(sum(times) / len(times)) if times else None,
                "cameras": self.camera_list,
                "photos_folder": len(self._folder_photos()),
            }

    def _folder_photos(self) -> list[str]:
        try:
            return sorted(f for f in os.listdir(self.photos_dir) if f.lower().endswith(IMAGE_TYPES))
        except FileNotFoundError:
            return []


def make_handler(app: App):
    index_path = os.path.join(HERE, "web", "index.html")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):  # quieter console
            if not self.path.startswith("/api/status"):
                log.info("%s %s", self.command, self.path)

        def _json(self, obj, code=200):
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _file(self, path, ctype=None):
            try:
                with open(path, "rb") as f:
                    body = f.read()
            except FileNotFoundError:
                return self._json({"error": "not found"}, 404)
            self.send_response(200)
            self.send_header("Content-Type", ctype or mimetypes.guess_type(path)[0] or "application/octet-stream")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            url = urlparse(self.path)
            if url.path in ("/", "/index.html"):
                return self._file(index_path, "text/html; charset=utf-8")
            if url.path == "/api/status":
                return self._json(app.status())
            if url.path == "/api/sightings":
                with app.lock:
                    return self._json(app.sightings[:200])
            if url.path.startswith("/images/"):
                name = os.path.basename(unquote(url.path))
                return self._file(os.path.join(app.boxed, name))
            return self._json({"error": "not found"}, 404)

        def do_POST(self):
            url = urlparse(self.path)
            q = parse_qs(url.query)
            if url.path == "/api/upload":
                length = int(self.headers.get("Content-Length") or 0)
                if not 0 < length <= MAX_UPLOAD:
                    return self._json({"error": "file missing or larger than 25 MB"}, 400)
                data = self.rfile.read(length)
                name = SAFE_NAME.sub("_", os.path.basename(q.get("name", ["photo.jpg"])[0]))[:80] or "photo.jpg"
                camera = SAFE_NAME.sub("", q.get("camera", ["cam-01"])[0])[:20] or "cam-01"
                path = os.path.join(app.uploads, f"{uuid.uuid4().hex[:8]}_{name}")
                with open(path, "wb") as f:
                    f.write(data)
                app.enqueue(path, name, camera)
                return self._json({"queued": name})
            if url.path == "/api/scan":
                files = app._folder_photos()
                cams = [c["id"] for c in app.camera_list] or ["cam-01"]
                for i, name in enumerate(files):
                    app.enqueue(os.path.join(app.photos_dir, name), name, cams[i % len(cams)])
                return self._json({"queued": len(files)})
            if url.path == "/api/clear":
                app.clear()
                return self._json({"cleared": True})
            return self._json({"error": "not found"}, 404)

    return Handler


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    s = Settings.from_env()
    app = App(s, os.environ.get("DATA_DIR", "/data"), os.environ.get("PHOTOS_DIR", "/photos"))
    threading.Thread(target=app.worker, daemon=True).start()
    port = int(os.environ.get("PORT", "8000"))
    server = ThreadingHTTPServer(("0.0.0.0", port), make_handler(app))
    log.info("TuskAlert dashboard on http://localhost:%s", port)
    server.serve_forever()


if __name__ == "__main__":
    main()
