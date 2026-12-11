"""Decides whether a set of detections deserves an alert.

Rules:
  * any animal above ANIMAL_THRESHOLD            -> alert ("animal")
  * a person above PERSON_THRESHOLD, at night    -> alert ("person_night", possible intruder)
  * a person in the daytime, vehicles, nothing   -> logged only, no alert
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from .config import Settings


@dataclass
class Decision:
    alert: bool
    kind: str | None
    reason: str
    animals: list[dict] = field(default_factory=list)
    people: list[dict] = field(default_factory=list)


def is_night(hour: int, start: int, end: int) -> bool:
    if start > end:  # wraps past midnight, e.g. 19:00 -> 06:00
        return hour >= start or hour < end
    return start <= hour < end


def decide(detections: list[dict], taken_at: datetime, s: Settings) -> Decision:
    animals = [d for d in detections if d["category"] == "1" and d["conf"] >= s.animal_threshold]
    people = [d for d in detections if d["category"] == "2" and d["conf"] >= s.person_threshold]
    night = is_night(taken_at.hour, s.night_start_hour, s.night_end_hour)

    if animals:
        best = max(d["conf"] for d in animals)
        return Decision(True, "animal", f"{len(animals)} animal(s) detected, best confidence {best:.0%}",
                        animals, people)
    if people and night:
        best = max(d["conf"] for d in people)
        return Decision(True, "person_night",
                        f"{len(people)} person(s) at night, best confidence {best:.0%}, possible intrusion",
                        animals, people)
    if people:
        return Decision(False, None, "person in daytime, logged only", animals, people)
    return Decision(False, None, "nothing above threshold", animals, people)
