# 🐘 TuskAlert: wildlife alerts from camera-trap photos

An event-driven AWS pipeline. A camera-trap photo is uploaded, an AI model checks it for animals, and a Telegram alert with the photo, camera location and time reaches a phone within seconds. Workers scale with the number of photos and drop to zero when there's nothing to do.

> **Why:** Elephants entering farms and villages is a serious problem in Karnataka. Systems that warn people early already exist in India, such as AI cameras along railway tracks in Tamil Nadu. Most of that work is hardware: towers and cameras. This project explores the **infrastructure side**: how to process thousands of camera-trap images reliably and cheaply without losing a single alert. It's a learning and portfolio project, not a deployed field system.

![TuskAlert dashboard: an ocelot detected at night with 95% confidence](docs/dashboard.png)

*The local dashboard running the real MegaDetector model on camera-trap photos.*

---

## Architecture

```mermaid
flowchart LR
    CAM[📷 Camera trap / upload script] -->|PUT uploads/cam-id/photo.jpg| S3[(S3 bucket)]
    S3 -->|ObjectCreated event| Q[[SQS queue]]
    Q -->|failed 3 times| DLQ[[Dead-letter queue]]
    Q --> W[🐳 ECS Fargate workers<br/>0 to N, autoscaled]
    W -->|MegaDetector v5a| W
    W --> DB[(DynamoDB<br/>sightings)]
    W --> TG[📱 Telegram alert]
    W -.EMF metrics/logs.-> CW[CloudWatch<br/>dashboard + alarms]
    Q -.queue length.-> CW
    CW -.scale out / to zero.-> W
    DLQ -.alarm.-> EMAIL[✉️ Ops email]
    GH[GitHub Actions] -->|test, build, push, deploy| W
```

### What happens to one photo
1. A photo lands in S3 at `uploads/<camera-id>/<file>.jpg`.
2. S3 puts an event on the **SQS queue**.
3. If no workers are running, a CloudWatch alarm sees the queue grow and **ECS starts a worker**.
4. The worker downloads the photo and runs **MegaDetector** (animal / person / vehicle).
5. Rules decide what happens:
   - animal found → **alert**
   - person at night (7 PM–6 AM, from the photo's EXIF time) → **alert** (possible intruder)
   - person in daytime, vehicle, nothing → logged only
6. The result is saved in **DynamoDB**, and the alert goes to **Telegram** with boxes drawn on the photo and a Google Maps link to the camera.
7. The message is deleted from the queue only after all of that succeeds. If anything fails, SQS retries it, and after 3 failures it moves to the **dead-letter queue** and you get an email.
8. When the queue has been empty for 5 minutes, workers **scale to zero**.

---

## Tech stack

| Area | Tools |
|---|---|
| Code | Python 3.12, MegaDetector v5a (PyTorch, CPU), Pillow, boto3 |
| Containers | Docker, Amazon ECR, ECS Fargate |
| Messaging | S3 event notifications, SQS with dead-letter queue |
| Data | DynamoDB (on-demand) |
| Infrastructure as code | Terraform |
| CI/CD | GitHub Actions with OIDC (no AWS keys stored in GitHub), Trivy scans |
| Observability | CloudWatch Logs, Embedded Metric Format custom metrics, dashboard, alarms, SNS email |
| Alerts | Telegram Bot API |
| Dashboard | Python standard library HTTP server + vanilla JS |

## Repo layout

```
worker/
  tuskalert/
    pipeline.py     # one photo: download -> detect -> decide -> save -> alert
    worker.py       # SQS polling loop, graceful shutdown on SIGTERM
    detector.py     # MegaDetector wrapper + fake detector for tests
    rules.py        # when to alert (animal, person at night)
    imaging.py      # EXIF time, corrupt-file check, drawing boxes
    alerts.py       # Telegram
    store.py        # DynamoDB
    metrics.py      # CloudWatch EMF metrics
    local.py        # run on a folder of photos, no AWS
    cameras.json    # camera id -> name + location
  tests/            # 20 tests: rules, full pipeline against fake AWS (moto)
  Dockerfile
infra/              # Terraform: storage, queue, ECS, IAM, autoscaling, monitoring
scripts/            # upload_images.py (demo/load test), report.py (measure), redrive_dlq.py
.github/workflows/  # ci.yml (test, build, deploy), terraform.yml (fmt, validate, scan)
```

## Dashboard (web UI)

A local web console for the same pipeline: upload photos from a "camera", watch them move through the queue and the AI worker, and browse sightings with the detected animals boxed.

```bash
docker run --rm -p 8000:8000 -v "$(pwd)/worker/tuskalert:/app/tuskalert" \
  -v "$(pwd)/photos:/photos:ro" -v "$(pwd)/out:/data" tuskalert-worker python -m tuskalert.web
```
Then open **http://localhost:8000**. In VS Code: Terminal > Run Task > **TuskAlert 0: Start dashboard (UI)**.

- **Upload → queue → one AI worker → sightings log → Telegram**, the same design as the AWS version in miniature
- A bad file is recorded as **Failed** instead of crashing the worker (the local version of the dead-letter queue)
- Standard library only (`http.server`), no extra packages; code in `worker/tuskalert/web.py` and `worker/tuskalert/web/index.html`

---

## 1. Run it locally (no AWS)

```bash
make install        # test tools
make test           # 20 tests, uses fake AWS and a fake model, runs in seconds
```

**Try the flow without the model.** The fake detector decides from file names: `elephant*.jpg` gives an animal, `person*.jpg` gives a person.

```bash
mkdir photos   # put a few .jpg files in it
make local-fake
```

**Run the real model.** Download a few camera-trap photos with animals from a dataset on [LILA BC](https://lila.science/datasets) into `photos/`, then:

```bash
make docker-build   # ~3 GB image with PyTorch + the model, first build is slow
make local          # results printed, photos with boxes saved to out/
```

### Set up the Telegram bot (5 minutes)
1. In Telegram, message **@BotFather** → `/newbot` → copy the **token**.
2. Send any message to your new bot.
3. Open `https://api.telegram.org/bot<TOKEN>/getUpdates` and copy `"chat":{"id": ... }`.
4. `export TELEGRAM_BOT_TOKEN=... TELEGRAM_CHAT_ID=...` then `make local SEND=1`.

---

## 2. Deploy to AWS

You need: an AWS account, the AWS CLI (`aws configure`), Terraform ≥ 1.6, Docker, and the repo pushed to GitHub.

**Step 0: set a billing alarm first.** AWS Console → Billing → Budgets → create a monthly budget with an email alert.

**Step 1: store the Telegram secrets in SSM Parameter Store** (encrypted, and kept out of code and Terraform state):
```bash
aws ssm put-parameter --name /tuskalert/telegram_bot_token --type SecureString --value "<TOKEN>"
aws ssm put-parameter --name /tuskalert/telegram_chat_id   --type SecureString --value "<CHAT_ID>"
```

**Step 2: create the infrastructure:**
```bash
cp infra/terraform.tfvars.example infra/terraform.tfvars   # set github_repo and alert_email
make tf-init
make tf-plan     # read what will be created
make tf-apply
```
If you set `alert_email`, confirm the subscription email from AWS.

**Step 3: connect GitHub Actions.** In your repo, open Settings → Secrets and variables → Actions → **Variables** and add:
- `AWS_ROLE_ARN` = the `github_deploy_role_arn` output from Terraform
- `AWS_REGION` = `ap-south-1`

Push any change under `worker/` to `main`. The pipeline tests the code, builds the image, pushes it to ECR, scans it and deploys it.

<details><summary>Or push the first image by hand</summary>

```bash
REPO=$(cd infra && terraform output -raw ecr_repository_url)
aws ecr get-login-password | docker login --username AWS --password-stdin ${REPO%%/*}
docker build -t $REPO:latest worker && docker push $REPO:latest
```
</details>

**Step 4: send it a photo:**
```bash
make upload            # every photo in ./photos once
make upload COUNT=300  # load test
make report            # real numbers: alerts, processing time, upload-to-done p50/p95
```
Open the dashboard with `terraform output dashboard_url`.

**Step 5: clean up when you're done demoing:** `make tf-destroy`

---

## 3. Demo script (5 minutes, for interviews)
1. **Idle:** the dashboard shows 0 workers and an empty queue, so nothing is costing compute.
2. **Single alert:** upload an elephant photo, show the scale-out, then the Telegram alert arriving on your phone.
3. **Burst:** `make upload COUNT=300` and watch the queue grow and the worker count rise.
4. **Failure handling:** upload a corrupt file (`echo junk > photos/bad.jpg`). It's retried 3 times, lands in the dead-letter queue, and the ops email arrives. Fix the problem, then run `python scripts/redrive_dlq.py`.
5. **CI/CD:** open a pull request that breaks a test and show the pipeline blocking it. Merge a good one and show it deploying.

---

## Design decisions

| Decision | Why | Trade-off |
|---|---|---|
| S3 → SQS → workers, instead of calling the model directly | Uploads never wait on the model. Bursts are buffered. Failed photos are retried, not lost. | A few seconds of extra latency |
| Dead-letter queue after 3 tries | A bad photo can't block the queue or loop forever, and failures are kept for inspection and replay | Someone has to look at the DLQ (alarm emails you) |
| Scale to zero | No photos = no compute bill | **Cold start:** after idle, the first alert waits for the alarm (~1 min+), the task start and image pull (~3 GB), and the model load. Measure it with `make report`. |
| Idempotent processing (skip photos already `done`) | SQS can deliver a message twice; nobody should get duplicate alerts | One extra DynamoDB read per photo |
| Message deleted only after the alert is sent | A Telegram outage means retry, not a silently lost alert | A crash after sending but before saving could alert twice (rare) |
| MegaDetector, not my own model | A proven, free model trained on millions of camera-trap images. The project's focus is the infrastructure. | Says "animal", not which species (see Roadmap) |
| Fargate, not Kubernetes | No cluster to manage for one service; autoscaling is built in | Less control than Kubernetes + KEDA |
| Default VPC + public IP, no NAT gateway | A NAT gateway costs more per month than the rest of this project combined | Tasks have public IPs; the security group allows **no inbound** traffic |
| GitHub OIDC instead of AWS access keys | No long-lived secrets in GitHub; only `main` of this repo can deploy | One-time Terraform setup |
| Metrics via EMF log lines | Custom metrics with no extra API calls or agents | Metrics depend on logs reaching CloudWatch |
| Model baked into the image | New workers start without downloading 280 MB from the internet | Bigger image, slower pulls |

---

## Costs
- **Idle:** S3, SQS, DynamoDB on-demand and CloudWatch cost very little at this scale, and there are no workers running.
- **While processing:** Fargate charges per second for each running worker (2 vCPU, 4 GB each by default).
- Container Insights and the dashboard add a small monthly charge.
- Check the [AWS pricing calculator](https://calculator.aws/) for your region, keep the billing alarm on, and run `make tf-destroy` after demos.

---

## Problems I faced
<!-- Fill this in as you build. Interviewers love this section. Examples of what to write:
     what broke, how you found the cause (logs? metrics?), what you changed. -->

## Results
<!-- Paste the output of `make report` after a load test, e.g. photos processed, p50/p95 upload-to-done. Only real measured numbers. -->

---

## Roadmap
- **Species:** add [SpeciesNet](https://github.com/google/cameratrapai) after MegaDetector to alert specifically on elephants.
- **Faster first alert:** keep 1 warm worker during night hours with scheduled scaling.
- **Kubernetes version:** run the worker on EKS or k3s with **KEDA** scaling on SQS length.
- **SMS alerts** for areas with poor data coverage.
- **Remote Terraform state** in S3 with locking, plus `terraform plan` comments on pull requests.

## Credits
- [MegaDetector](https://github.com/agentmorris/MegaDetector): camera-trap animal detection model
- [LILA BC](https://lila.science/): public camera-trap datasets
