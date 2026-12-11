"""Measure the real numbers for your README and resume: how many photos, alerts, and how fast.

    python scripts/report.py                     # everything in the table
    python scripts/report.py --run 20250301-...  # one upload run (id printed by upload_images.py)
"""

import argparse
import os
import statistics

import boto3


def pct(values, q):
    values = sorted(values)
    return values[min(len(values) - 1, int(round(q / 100 * (len(values) - 1))))]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--table", default="tuskalert-sightings")
    p.add_argument("--run", default="", help="only photos whose key contains this run id")
    p.add_argument("--region", default=os.environ.get("AWS_REGION", "ap-south-1"))
    a = p.parse_args()

    table = boto3.resource("dynamodb", region_name=a.region).Table(a.table)
    items, kwargs = [], {}
    while True:
        page = table.scan(**kwargs)
        items += page["Items"]
        if "LastEvaluatedKey" not in page:
            break
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]
    items = [i for i in items if a.run in i["image_key"] and i.get("done")]
    if not items:
        raise SystemExit("no finished photos found yet")

    latency = [int(i["latency_ms"]) for i in items if "latency_ms" in i]
    proc = [int(i["processing_ms"]) for i in items]
    kinds = {}
    for i in items:
        kinds[i["kind"]] = kinds.get(i["kind"], 0) + 1

    print(f"photos processed : {len(items)}")
    print(f"alerts sent      : {sum(1 for i in items if i.get('alert_sent'))}  {kinds}")
    print(f"processing time  : avg {statistics.mean(proc):.0f} ms, p95 {pct(proc, 95)} ms")
    if latency:
        print(f"upload -> done   : p50 {pct(latency, 50) / 1000:.1f} s, p95 {pct(latency, 95) / 1000:.1f} s, "
              f"max {max(latency) / 1000:.1f} s")
        print("(includes cold start when workers were at zero)")


if __name__ == "__main__":
    main()
