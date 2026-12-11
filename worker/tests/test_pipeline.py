"""End-to-end test of the pipeline against fake AWS (moto): S3 + DynamoDB, fake model, fake Telegram."""

import io
import json

import boto3
import pytest
from moto import mock_aws
from PIL import UnidentifiedImageError

from tuskalert.cameras import CameraRegistry
from tuskalert.config import Settings
from tuskalert.detector import FakeDetector
from tuskalert.metrics import emit
from tuskalert.pipeline import Pipeline
from tuskalert.store import SightingStore

BUCKET = "tusk-test"
ANIMAL = [{"category": "1", "conf": 0.91, "bbox": [0.2, 0.2, 0.3, 0.3]}]


class RecordingAlerter:
    def __init__(self, fail=False):
        self.sent = []
        self.fail = fail

    def send(self, caption, photo_jpeg):
        if self.fail:
            raise RuntimeError("telegram down")
        self.sent.append((caption, photo_jpeg))


def event(key, time="2025-03-01T20:44:00.000Z"):
    return {"Records": [{"eventTime": time, "s3": {"bucket": {"name": BUCKET}, "object": {"key": key}}}]}


@pytest.fixture
def aws():
    with mock_aws():
        s3 = boto3.client("s3", region_name="ap-south-1")
        s3.create_bucket(Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": "ap-south-1"})
        ddb = boto3.resource("dynamodb", region_name="ap-south-1")
        table = ddb.create_table(
            TableName="sightings", KeySchema=[{"AttributeName": "image_key", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "image_key", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
        yield s3, table


def make(aws, detections=ANIMAL, alerter=None):
    s3, table = aws
    alerter = alerter or RecordingAlerter()
    cams = CameraRegistry({"cam-01": {"name": "Waterhole", "lat": 11.6, "lon": 76.6}})
    p = Pipeline(s3, SightingStore(table), FakeDetector(detections), alerter, Settings(), cams)
    return p, alerter, table


def test_animal_photo_is_saved_and_alerted(aws, jpeg):
    p, alerter, table = make(aws)
    aws[0].put_object(Bucket=BUCKET, Key="uploads/cam-01/a.jpg", Body=jpeg())
    assert p.handle_message(event("uploads/cam-01/a.jpg")) == ["alerted"]
    item = table.get_item(Key={"image_key": "uploads/cam-01/a.jpg"})["Item"]
    assert item["done"] and item["alert_sent"] and item["camera_name"] == "Waterhole"
    assert "latency_ms" in item
    caption, photo = alerter.sent[0]
    assert "Animal detected" in caption and "maps.google.com" in caption
    assert photo[:2] == b"\xff\xd8"  # a JPEG


def test_duplicate_delivery_does_not_alert_twice(aws, jpeg):
    p, alerter, _ = make(aws)
    aws[0].put_object(Bucket=BUCKET, Key="uploads/cam-01/a.jpg", Body=jpeg())
    p.handle_message(event("uploads/cam-01/a.jpg"))
    assert p.handle_message(event("uploads/cam-01/a.jpg")) == ["duplicate"]
    assert len(alerter.sent) == 1


def test_failed_alert_raises_so_sqs_retries(aws, jpeg):
    p, _, table = make(aws, alerter=RecordingAlerter(fail=True))
    aws[0].put_object(Bucket=BUCKET, Key="uploads/cam-01/a.jpg", Body=jpeg())
    with pytest.raises(RuntimeError):
        p.handle_message(event("uploads/cam-01/a.jpg"))
    # Not marked done, so the retry will try the alert again.
    assert not table.get_item(Key={"image_key": "uploads/cam-01/a.jpg"})["Item"]["done"]


def test_corrupt_image_raises(aws):
    p, _, _ = make(aws)
    aws[0].put_object(Bucket=BUCKET, Key="uploads/cam-01/broken.jpg", Body=b"not really a jpeg")
    with pytest.raises(UnidentifiedImageError):
        p.handle_message(event("uploads/cam-01/broken.jpg"))


def test_empty_photo_is_logged_without_alert(aws, jpeg):
    p, alerter, table = make(aws, detections=[])
    aws[0].put_object(Bucket=BUCKET, Key="uploads/cam-01/empty.jpg", Body=jpeg())
    assert p.handle_message(event("uploads/cam-01/empty.jpg")) == ["logged"]
    assert alerter.sent == []


def test_exif_time_decides_night(aws, jpeg):
    person = [{"category": "2", "conf": 0.9, "bbox": [0.1, 0.1, 0.2, 0.5]}]
    p, alerter, _ = make(aws, detections=person)
    aws[0].put_object(Bucket=BUCKET, Key="uploads/cam-01/day.jpg", Body=jpeg("2025:03:01 13:00:00"))
    aws[0].put_object(Bucket=BUCKET, Key="uploads/cam-01/night.jpg", Body=jpeg("2025:03:01 02:30:00"))
    assert p.handle_message(event("uploads/cam-01/day.jpg")) == ["logged"]
    assert p.handle_message(event("uploads/cam-01/night.jpg")) == ["alerted"]
    assert "night" in alerter.sent[0][0]


def test_url_encoded_keys_and_other_events(aws, jpeg):
    p, _, _ = make(aws)
    aws[0].put_object(Bucket=BUCKET, Key="uploads/cam-01/my photo.jpg", Body=jpeg())
    assert p.handle_message(event("uploads/cam-01/my+photo.jpg")) == ["alerted"]
    assert p.handle_message({"Event": "s3:TestEvent"}) == ["test-event"]
    assert p.handle_message(event("uploads/cam-01/notes.txt")) == ["skipped"]


def test_emf_metric_line_is_valid_json():
    buf = io.StringIO()
    emit({"AlertsSent": (1, "Count")}, stream=buf)
    rec = json.loads(buf.getvalue())
    assert rec["AlertsSent"] == 1
    assert rec["_aws"]["CloudWatchMetrics"][0]["Namespace"] == "TuskAlert"
