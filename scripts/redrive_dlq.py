"""After fixing a bug, send every failed photo from the dead-letter queue back for another try.

    python scripts/redrive_dlq.py
"""

import argparse
import os

import boto3


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--dlq-name", default="tuskalert-jobs-dlq")
    p.add_argument("--region", default=os.environ.get("AWS_REGION", "ap-south-1"))
    a = p.parse_args()

    sqs = boto3.client("sqs", region_name=a.region)
    url = sqs.get_queue_url(QueueName=a.dlq_name)["QueueUrl"]
    attrs = sqs.get_queue_attributes(QueueUrl=url, AttributeNames=["QueueArn", "ApproximateNumberOfMessages"])
    waiting = attrs["Attributes"]["ApproximateNumberOfMessages"]
    if waiting == "0":
        print("dead-letter queue is empty, nothing to redrive")
        return
    # With no DestinationArn, SQS moves messages back to the queue they came from.
    task = sqs.start_message_move_task(SourceArn=attrs["Attributes"]["QueueArn"])
    print(f"moving about {waiting} message(s) back to the main queue (task {task['TaskHandle'][:12]}...)")


if __name__ == "__main__":
    main()
