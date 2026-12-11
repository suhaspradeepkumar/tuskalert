"""All settings come from environment variables, so the same image runs locally and on AWS."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import timedelta, timezone


def _env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    return value if value not in (None, "") else default


@dataclass(frozen=True)
class Settings:
    queue_url: str | None = None
    table_name: str | None = None
    region: str = "ap-south-1"
    telegram_token: str | None = None
    telegram_chat_id: str | None = None
    detector: str = "megadetector"  # "megadetector" or "fake"
    model_path: str = "/models/md_v5a.0.0.pt"
    cameras_file: str = os.path.join(os.path.dirname(__file__), "cameras.json")
    animal_threshold: float = 0.5
    person_threshold: float = 0.6
    night_start_hour: int = 19  # 7 PM
    night_end_hour: int = 6  # 6 AM
    tz_offset_minutes: int = 330  # IST, UTC+05:30 (India has no daylight saving)

    @property
    def tz(self) -> timezone:
        return timezone(timedelta(minutes=self.tz_offset_minutes))

    @classmethod
    def from_env(cls) -> "Settings":
        d = cls()
        return cls(
            queue_url=_env("QUEUE_URL"),
            table_name=_env("TABLE_NAME"),
            region=_env("AWS_REGION", d.region),
            telegram_token=_env("TELEGRAM_BOT_TOKEN"),
            telegram_chat_id=_env("TELEGRAM_CHAT_ID"),
            detector=_env("DETECTOR", d.detector),
            model_path=_env("MODEL_PATH", d.model_path),
            cameras_file=_env("CAMERAS_FILE", d.cameras_file),
            animal_threshold=float(_env("ANIMAL_THRESHOLD", str(d.animal_threshold))),
            person_threshold=float(_env("PERSON_THRESHOLD", str(d.person_threshold))),
            night_start_hour=int(_env("NIGHT_START_HOUR", str(d.night_start_hour))),
            night_end_hour=int(_env("NIGHT_END_HOUR", str(d.night_end_hour))),
            tz_offset_minutes=int(_env("TZ_OFFSET_MINUTES", str(d.tz_offset_minutes))),
        )
