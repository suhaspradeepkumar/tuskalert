"""Camera registry. Photos are uploaded as  uploads/<camera_id>/<file name>."""

from __future__ import annotations

import json
from dataclasses import dataclass


@dataclass(frozen=True)
class Camera:
    id: str
    name: str
    lat: float | None = None
    lon: float | None = None

    @property
    def map_link(self) -> str | None:
        if self.lat is None or self.lon is None:
            return None
        return f"https://maps.google.com/?q={self.lat},{self.lon}"


def camera_id_from_key(key: str) -> str:
    parts = key.split("/")
    if len(parts) >= 3 and parts[0] == "uploads":
        return parts[1]
    return "unknown"


class CameraRegistry:
    def __init__(self, cameras: dict[str, dict]):
        self._cameras = cameras

    @classmethod
    def from_file(cls, path: str) -> "CameraRegistry":
        with open(path, encoding="utf-8") as f:
            return cls(json.load(f))

    def for_key(self, key: str) -> Camera:
        cid = camera_id_from_key(key)
        info = self._cameras.get(cid, {})
        return Camera(id=cid, name=info.get("name", f"Camera {cid}"), lat=info.get("lat"), lon=info.get("lon"))
