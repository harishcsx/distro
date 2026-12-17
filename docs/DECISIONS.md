# Decisions and shortcuts

Every non-obvious choice and every shortcut is recorded here, with the safer-for-patients/privacy option chosen when the brief was ambiguous.

## Data
- **SYNTHETIC fallback is active in this build.** No Kaggle credentials were available, so `scripts/download_data.py` generated a procedurally drawn, NIH-shaped dataset (`data/raw/synthetic`, patient IDs prefixed `SYNTHETIC-`, marker file `SYNTHETIC_DATASET.json`). These are **not medical images**; every metric produced on them is a pipeline check, not evidence of clinical performance. Real data drops in by adding Kaggle credentials and re-running `scripts/download_data.py` + `scripts/partition.py`.
- Splits are by **Patient ID**. Global test = 15% of patients, research validation = 10%, research training share = 10%, hospitals share the rest.
- Hospital sizes target 50/30/20 using Dirichlet(α=0.5) label skew **plus iterative proportional fitting**, because pure per-label Dirichlet sampling destroyed the size targets.
- Each hospital also gets an **`incoming`** slice (10% of its patients) that feeds the doctor worklist. Studies the doctor corrects/signs join the local training set next round; they never enter local validation, so the before/after metric is not contaminated.
- Partitions hard-link images into per-node folders (copy fallback). Containers mount only their own folder.
- CheXpert uncertain labels map to 0 ("U-Zeros"); "Lung Opacity" maps to `Infiltration`, "Lung Lesion" to `Mass`, "Pleural Other" to `Pleural_Thickening`. Documented mapping, not perfect.
- DICOM metadata is read through an **allow-list** of technical tags; everything else, including all PHI, is discarded at ingest. Uploaded PNG/JPG are re-encoded to grayscale PNG, which drops EXIF.

## Model
- ImageNet weights come from torchvision; if its host is unreachable, the **identical** torchvision weights are loaded from the Hugging Face mirror `timm/densenet121.tv_in1k` (keys verified to match 727/727).
- Dropout (p=0.2) sits between global pooling and the classifier so **MC-dropout uncertainty** only needs repeated passes of the linear head (cheap on CPU).
- Grad-CAM is computed for all 14 findings from **one forward pass** (gradients of each logit w.r.t. the `norm5` activation only traverse the head). A test checks it equals `pytorch-grad-cam` output (correlation 1.0).
- Temperature and per-class thresholds (Youden's J) are fitted by the **research node on its validation slice** each round and stored with the model version. Classes without validation positives fall back to 0.5.
- CPU defaults for development: 128 px images, ≤10 local steps per round. Production config: 224 px+, full epochs.

## Federated learning
- Flower **legacy gRPC** (`start_server` / `start_client`, deprecated but supported in flwr 1.x) is used across processes/containers. Flower installs signal handlers that only work on the main thread; we disable them for the server thread (the API process owns signals). Flower telemetry is disabled (`FLWR_TELEMETRY_ENABLED=0`): a hospital node must not phone home.
- **Pull model**: nodes learn about training sessions from their heartbeat response and dial out to the aggregator. Hospitals never open inbound ports.
- Quarantine is **manual by default** (flag → admin clicks quarantine, evidence kept in audit log); `auto_quarantine` is an opt-in training option.
- Quarantined clients still train but their updates are excluded from aggregation (the evidence keeps accumulating).
- FedBN: registry versions store shared weights plus the parent version's BN stats; each node overlays its own BN statistics at inference. Global FedBN metrics are therefore per-site federated evaluations.
- Rogue scoring uses update norm (robust z), cosine to the coordinate-wise median update and distance to the robust aggregate. Validation-set contribution per client (leave-one-out on the research set) is **not implemented**: it would require sending candidate models to the research node each round (listed under known gaps).

## Privacy
- **DP is update-level** (each round the site's whole update is clipped to C and Gaussian noise σ·C is added; RDP accountant, δ=1e-5). This protects the site's contribution as a unit.
- **Honest utility finding:** with 4 sites and ~7M parameters, noise that gives a meaningful ε (σ≈1) is ~2,600× larger in norm than the clipped signal, so the model does not learn. DP is therefore **off by default** in the training form, with ε shown as "DP off" rather than a fake number. Turning it on is one switch; ε is then tracked per node and enforced against the budget (the client refuses to release when the next round would exceed it). Example-level DP-SGD (Opacus, needs BatchNorm→GroupNorm) is the recommended next step.
- **Secure aggregation is stubbed** (`ml/fl/secagg.py`): Flower SecAgg+ needs the newer ServerApp/mods runtime and would hide individual updates, making rogue-node scoring and robust aggregation impossible. A pairwise-masking demo + interface is provided and tested; production aggregation is *not* secure-aggregated. TLS + outbound guard + DP are the active controls.
- Every outbound payload goes through `ml/fl/guard.py` (allow-list of payload kinds, metric keys, scalar types, exact model tensor shapes). The aggregator re-applies the guard to heartbeats.

## Security
- Each service signs JWTs with its own secret and accepts only tokens with its own `iss`, so a token from Hospital A is rejected by Hospital B and by the aggregator.
- Access tokens 15 min, refresh 8 h; Argon2 password hashing.
- Audit log is append-only at the ORM level and **hash-chained** (tamper-evident); chain validity is shown in admin views.
- Schema is created with SQLAlchemy `create_all` on startup (see Infrastructure: no Alembic migrations yet).

## Monitoring

- **Drift PSI is bias-corrected.** Raw PSI on identical distributions is about (B-1)(1/n + 1/N); with 30 studies and 10 bins that is ~0.3, above the conventional 0.25 alert line. Seen live: hospital-b raised an input-drift alert at PSI 0.52 before any shift. We now use fewer bins at small n and subtract the expected floor (`ml/monitoring/drift.py::psi_corrected`), and report no drift below 20 inferences. Safer for clinicians: fewer false alarms means real alarms are not ignored.
- **Feedback-loop evidence is reported with its confound.** `scripts/feedback_scenario.py` signs off 30 studies at hospital-c and runs one more round; local validation AUROC went 0.905 → 0.942 (SYNTHETIC data). That gain mixes one extra round of training with the new labels; we did not run an ablation at this sample size and say so in the UI-facing result (`docs/results/feedback_scenario.json`).

## Infrastructure

- **Compose secrets have dev defaults.** So `docker compose up` works from a clean clone, every secret falls back to a value prefixed `dev-only`/`rfk_dev_`. `scripts/gen_env.py` writes a `.env` (gitignored, mode 600) with random values; production deployments must use it or a secret manager.
- **`data-init` mounts all node data volumes**, once, to stand in for each hospital's own PACS export. It exits before any node starts, never talks to the aggregator, and the nodes mount only their own volume, read-only.
- **TLS:** the aggregator serves HTTPS and gRPC with a cert from `scripts/gen_certs.py`. Nodes and nginx get only `ca.crt` (a separate volume) and verify against it; only the aggregator mounts the private key.
- **Schema management:** tables are created with SQLAlchemy `create_all` on start-up. Alembic is in the requirements but no migrations exist yet; the first schema change after a real deployment must add them.
- **Memory:** nodes call `malloc_trim` after training, evaluation, inference batches and jobs, and run with `MALLOC_ARENA_MAX=2`; a node had been OOM-killed at 2.8 GB RSS. The local launcher and Compose both restart a crashed service.
- **Database URLs per service come from `.env`** (`AGGREGATOR_DATABASE_URL`, `HOSPITAL_A_DATABASE_URL`, ...). Plain `postgres://` URLs (as Neon gives them) are accepted and switched to psycopg 3. The aggregator may use a managed cloud database such as Neon: it holds only registry, metrics and audit data. Hospital databases default to local because they hold patient reports and corrections; pointing them at a cloud database is supported only for SYNTHETIC demos.
