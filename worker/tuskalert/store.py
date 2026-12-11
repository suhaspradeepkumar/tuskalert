"""Sightings log in DynamoDB, keyed by the S3 object key (one item per photo)."""

from __future__ import annotations

import json
from decimal import Decimal


def _to_dynamo(item: dict) -> dict:
    # DynamoDB rejects Python floats; round-trip through JSON to turn them into Decimals.
    return json.loads(json.dumps(item), parse_float=Decimal)


class SightingStore:
    def __init__(self, table):
        self._table = table

    def get(self, image_key: str) -> dict | None:
        return self._table.get_item(Key={"image_key": image_key}).get("Item")

    def save(self, item: dict) -> None:
        self._table.put_item(Item=_to_dynamo(item))

    def mark_done(self, image_key: str, alerted: bool, latency_ms: int) -> None:
        self._table.update_item(
            Key={"image_key": image_key},
            UpdateExpression="SET done = :d, alert_sent = :a, latency_ms = :l",
            ExpressionAttributeValues={":d": True, ":a": alerted, ":l": latency_ms},
        )
