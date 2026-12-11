"""Long-running worker: pulls S3 upload events from SQS and processes them.

ECS stops tasks with SIGTERM when scaling in. We finish the photo in hand, then exit,
so a scale-in never cuts an image off halfway.
"""

from __future__ import annotations

import json
import logging
import signal
import sys

import boto3

from .alerts import build_alerter
from .cameras import CameraRegistry
from .config import Settings
from .detector import build_detector
from .metrics import emit
from .pipeline import Pipeline
from .store import SightingStore

log = logging.getLogger("tuskalert")
_running = True


def _stop(signum, _frame):
    global _running
    log.info("received signal %s, finishing current message then exiting", signum)
    _running = False


def build_pipeline(s: Settings) -> Pipeline:
    session = boto3.session.Session(region_name=s.region)
    table = session.resource("dynamodb").Table(s.table_name)
    return Pipeline(
        s3=session.client("s3"),
        store=SightingStore(table),
        detector=build_detector(s.detector, s.model_path),
        alerter=build_alerter(s.telegram_token, s.telegram_chat_id),
        settings=s,
        cameras=CameraRegistry.from_file(s.cameras_file),
    )


def run(s: Settings) -> None:
    if not s.queue_url or not s.table_name:
        sys.exit("QUEUE_URL and TABLE_NAME must be set")
    pipeline = build_pipeline(s)  # model loads here, once
    sqs = boto3.client("sqs", region_name=s.region)
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    log.info("worker ready, polling %s", s.queue_url)

    while _running:
        resp = sqs.receive_message(QueueUrl=s.queue_url, MaxNumberOfMessages=1, WaitTimeSeconds=20)
        for msg in resp.get("Messages", []):
            try:
                pipeline.handle_message(json.loads(msg["Body"]))
            except Exception:
                # Leave the message: it becomes visible again after the visibility timeout,
                # and after 3 failures SQS moves it to the dead-letter queue.
                log.exception("failed to process message %s", msg.get("MessageId"))
                emit({"ProcessingErrors": (1, "Count")})
                continue
            sqs.delete_message(QueueUrl=s.queue_url, ReceiptHandle=msg["ReceiptHandle"])
    log.info("worker stopped cleanly")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    run(Settings.from_env())


if __name__ == "__main__":
    main()
