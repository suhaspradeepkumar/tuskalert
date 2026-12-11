"""Custom CloudWatch metrics via Embedded Metric Format (EMF).

The worker just prints one JSON line to stdout. ECS sends stdout to CloudWatch Logs,
and CloudWatch turns EMF lines into metrics automatically: no extra API calls, no agent.
https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/CloudWatch_Embedded_Metric_Format_Specification.html
"""

from __future__ import annotations

import json
import sys
import time

NAMESPACE = "TuskAlert"


def emit(values: dict[str, tuple[float, str]], service: str = "worker", stream=None) -> None:
    """values: {"ProcessingTime": (812, "Milliseconds"), "AlertsSent": (1, "Count")}"""
    record = {
        "_aws": {
            "Timestamp": int(time.time() * 1000),
            "CloudWatchMetrics": [{
                "Namespace": NAMESPACE,
                "Dimensions": [["Service"]],
                "Metrics": [{"Name": name, "Unit": unit} for name, (_, unit) in values.items()],
            }],
        },
        "Service": service,
        **{name: value for name, (value, _) in values.items()},
    }
    print(json.dumps(record), file=stream or sys.stdout, flush=True)
