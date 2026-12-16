# RadioFed

Federated, explainable chest X-ray decision support, by Irynt Pvt Ltd.

Hospitals keep their X-rays. A shared DenseNet-121 learns from all of them through federated learning: each site trains locally and sends only model updates to the aggregator. Doctors get ranked findings with calibrated confidence and a Grad-CAM heatmap per finding, and their corrections become local training labels for the next round.

> **RadioFed is a clinical decision-support tool. Final diagnosis rests with a qualified clinician.**
>
> This build runs on **SYNTHETIC** data unless Kaggle credentials are supplied (see below). Synthetic results show that the pipeline works; they say nothing about clinical accuracy.

## Quick start

### Docker (all 5 nodes, 5 Postgres, MLflow, web UI)

```bash
docker compose up --build
```

Then open http://localhost:8088. Optional first steps:

```bash
cp .env.example .env              # add KAGGLE_USERNAME / KAGGLE_KEY for real NIH data
```

```bash
python scripts/gen_env.py         # replace dev-only secrets with random ones
```

The first start downloads (or generates) the data, partitions it per node and creates TLS certificates; nodes start once that has finished. Behind a TLS-inspecting proxy, pass its CA as a build secret: `docker compose build --secret id=proxy_ca,src=/path/ca.pem` (or `docker build --secret ...`); it is never stored in an image.

### Without Docker (local processes)

```bash
python -m venv .venv && .venv/bin/pip install --extra-index-url https://download.pytorch.org/whl/cpu -r requirements-dev.txt
```

```bash
.venv/bin/python scripts/download_data.py --subset 3000 && .venv/bin/python scripts/partition.py
```

```bash
.venv/bin/python scripts/run_local.py --image-size 128
```

```bash
cd apps/web && npm ci && npm run build && npm run preview
```

Open http://127.0.0.1:5173.

### Demo accounts

| Node | Users (password) | Role |
|---|---|---|
| Hospital A / B / C | `doctor.a`, `doctor2.a` (`demo-pass`) | Doctor |
| Hospital A / B / C | `admin.a` (`demo-pass`) | Hospital admin |
| Research Institute | `researcher`, `research.admin` (`demo-pass`) | Researcher |
| Irynt aggregator | `admin` (`admin-demo-pass`, or `ADMIN_PASSWORD` in `.env`) | Platform admin |

Swap the letter for hospitals B and C. These are demo credentials for a simulated network; change them before any real use.

## What is where

| Path | Contents |
|---|---|
| `ml/data` | Dataset adapters (NIH, CheXpert, folder), patient-level non-IID partitioning, DICOM ingest with PHI stripping |
| `ml/models` | DenseNet-121, training loop (FedProx term, focal option), calibration, thresholds, metrics |
| `ml/fl` | Flower client and strategy, FedAvg/FedProx/FedBN, median, trimmed mean, Krum, DP, outbound guard, SecAgg stub |
| `ml/xai` | Single-pass Grad-CAM / Grad-CAM++ for all 14 findings, Integrated Gradients, sanity checks |
| `ml/monitoring` | Rogue-update scoring, drift (bias-corrected PSI, KS), membership inference, image quality |
| `services/aggregator` | Flower server, registry, training control, monitoring API, WebSocket events |
| `services/node` | One image for every hospital and the research node: inference, worklist, corrections, privacy evidence, jobs |
| `apps/web` | React + TypeScript UI for doctors, hospital admins, platform admins and researchers |
| `scripts` | Data download, partition, local launcher, baseline training, demo/feedback/report scenarios, certs, env |
| `infra` | Compose file, Dockerfiles, nginx |
| `docs` | [Architecture](docs/ARCHITECTURE.md), [Privacy](docs/PRIVACY.md), [Model card](docs/MODEL_CARD.md), [Demo script](docs/DEMO.md), [Decisions](docs/DECISIONS.md), [Results](docs/results/RESULTS.md) |

## Tests

```bash
.venv/bin/python -m pytest -q
```

```bash
cd apps/web && npm run lint && npm run build && npm run check:no-blue
```

```bash
cd apps/web && npx playwright test        # needs scripts/run_local.py running
```

Python tests cover patient-level splits, aggregation rules, DP accounting, the outbound-payload guard (no image, DICOM or identifier can leave a hospital), Grad-CAM correctness, the audit hash chain and RBAC across real server processes. The Playwright suite drives each role, including a keyboard-only emergency read, correction and sign-off.

## Status

See [PROGRESS.md](PROGRESS.md) for the task list, acceptance criteria and known gaps.
