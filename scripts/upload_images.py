"""Upload camera-trap photos to S3, spread across cameras. Use it for demos and load tests.

    python scripts/upload_images.py --bucket BUCKET --folder photos/              # every photo once
    python scripts/upload_images.py --bucket BUCKET --folder photos/ --count 300  # repeats photos to reach 300
"""

import argparse
import itertools
import os
import time
from concurrent.futures import ThreadPoolExecutor

import boto3

TYPES = (".jpg", ".jpeg", ".png")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--bucket", required=True)
    p.add_argument("--folder", required=True)
    p.add_argument("--cameras", default="cam-01,cam-02,cam-03")
    p.add_argument("--count", type=int, default=0, help="total uploads; 0 = each photo once")
    p.add_argument("--region", default=os.environ.get("AWS_REGION", "ap-south-1"))
    a = p.parse_args()

    files = sorted(os.path.join(a.folder, f) for f in os.listdir(a.folder) if f.lower().endswith(TYPES))
    if not files:
        raise SystemExit(f"no photos in {a.folder}")
    total = a.count or len(files)
    cams = a.cameras.split(",")
    s3 = boto3.client("s3", region_name=a.region)
    run = time.strftime("%Y%m%d-%H%M%S")

    jobs = [
        (path, f"uploads/{cams[i % len(cams)]}/{run}-{i:04d}-{os.path.basename(path)}")
        for i, path in zip(range(total), itertools.cycle(files))
    ]
    started = time.time()
    with ThreadPoolExecutor(max_workers=16) as pool:
        list(pool.map(lambda job: s3.upload_file(job[0], a.bucket, job[1]), jobs))
    print(f"uploaded {total} photos in {time.time() - started:.1f}s (run id {run})")
    print(f"see results later with: python scripts/report.py --run {run}")


if __name__ == "__main__":
    main()
