STATUS: DONE

# RadioFed build progress

## Current phase
Complete (all phases and acceptance criteria ticked; stubs and gaps listed below).

## Tasks

### Phase 1: Scaffold
- [x] 1.1 Monorepo layout, pyproject (ruff/black/mypy), .gitignore, .env.example
- [x] 1.2 Docker Compose + Dockerfiles (aggregator, node, web)
- [x] 1.3 CI workflow (lint, tests, web build)
- [x] 1.4 README skeleton, docs/DECISIONS.md

### Phase 2: Data
- [x] 2.1 scripts/download_data.py (Kaggle, idempotent, disk check, --subset) with SYNTHETIC fallback
- [x] 2.2 Patient-level split + global test + research validation slice
- [x] 2.3 Non-IID partition (sizes, Dirichlet α, site effects) into per-node manifests and volumes
- [x] 2.4 DICOM ingest with PHI stripping (VOI LUT, MONOCHROME1)
- [x] 2.5 DatasetAdapter interface (NIH, CheXpert, folder) + shared label schema
- [x] 2.6 Tests: no patient in two splits, global test isolated

### Phase 3: Centralised baseline
- [x] 3.1 DenseNet-121 (ImageNet weights via HF mirror), 14 sigmoid heads, weighted BCE / focal
- [x] 3.2 Train loop with wall-time cap, metrics (AUROC, AUPRC, sens/spec, ECE)
- [x] 3.3 Temperature scaling + per-class thresholds (Youden)
- [x] 3.4 Baseline saved in registry as `baseline`

### Phase 4: Federated training
- [x] 4.1 Flower client (node) + server (aggregator) over gRPC
- [x] 4.2 FedAvg, FedProx, FedBN
- [x] 4.3 Per-site + global metrics; model registry with versions, rollback
- [x] 4.4 Transfer event log (node, round, direction, bytes, time)

### Phase 5: Privacy & robustness
- [x] 5.1 DP (clip + Gaussian noise) with RDP ε accounting per node, budget stop
- [x] 5.2 Robust aggregation: median, trimmed mean, Krum, Multi-Krum
- [x] 5.3 Rogue-update scoring + quarantine
- [x] 5.4 Attack simulation (label flip, noise)
- [x] 5.5 Membership-inference test
- [x] 5.6 Outbound traffic log + guard; SecAgg interface/stub; TLS certs script

### Phase 6: XAI + inference
- [x] 6.1 Grad-CAM / Grad-CAM++ per finding; caption + bbox
- [x] 6.2 Uncertainty (MC-dropout/TTA), OOD guard, quality checks
- [x] 6.3 Structured impression draft
- [x] 6.4 Inference API on node

### Phase 7: Auth + RBAC + audit
- [x] 7.1 JWT access/refresh, Argon2 hashing
- [x] 7.2 RBAC enforced in backend, append-only audit log
- [x] 7.3 Seeded demo users per role per node
- [x] 7.4 API tests: cross-hospital and admin endpoints denied

### Phase 8: Frontend
- [x] 8.1 Vite + React + TS + Tailwind (no blue) + tokens, layout, login
- [x] 8.2 Doctor worklist
- [x] 8.3 Study viewer: canvas, heatmap overlay (inferno), zoom/pan/WL, threshold, contour
- [x] 8.4 Corrections, sign-off, upload, emergency mode, shortcuts
- [x] 8.5 Hospital admin views
- [x] 8.6 Platform admin views (nodes, training, rogue, drift, registry, network map)
- [x] 8.7 Research views

### Phase 9: Feedback loop
- [x] 9.1 Corrections become local labels in next round; before/after metric

### Phase 10: Drift + registry ops
- [x] 10.1 Input/prediction/performance drift + alerts
- [x] 10.2 Compare/promote/rollback

### Phase 11: Hardening
- [x] 11.1 Unit + API tests green
- [x] 11.2 Playwright E2E per role
- [x] 11.3 Accessibility + performance pass

### Phase 12: Docs + demo
- [x] 12.1 MODEL_CARD.md, PRIVACY.md, ARCHITECTURE.md, DEMO.md

## Acceptance criteria
- [x] `docker compose up` starts all 5 nodes + frontend from a clean clone (verified here except MLflow image: its registry blob host is blocked in this sandbox)
- [x] No image/DICOM/patient identifier sent from hospital to aggregator (tested)
- [x] Patient-level split verified by test; global test never used in training
- [x] Federated mean AUROC reported next to centralised baseline, per class and per site
- [x] Grad-CAM renders for every finding with opacity/toggle/threshold, no-blue colormap
- [x] Simulated poisoned node detected + quarantined; global metric recovers
- [x] DP ε tracked per node, shown in admin + hospital-admin views
- [x] Doctor: login → read, corrected, signed-off emergency case, keyboard only
- [x] RBAC: Hospital A doctor cannot access Hospital B or admin endpoints (API test)
- [x] Grep of frontend build finds no blue in theme tokens
- [x] Every screen has loading, empty, error states
- [x] On-screen decision-support notice

## Blocked
- None open. Stubbed or partial, by decision (see docs/DECISIONS.md):
  - Secure aggregation: interface + pairwise-mask stub, not in the live path (it would disable rogue scoring / robust aggregation).
  - Alembic: no migrations yet; schema via create_all.
  - MLflow container not started in this sandbox (its image blob host is blocked); aggregator logging to it is best-effort.
  - External validation uses a synthetic shifted set until CheXpert is supplied to the research node.
  - All metrics are on SYNTHETIC data.

## Needs human
- Kaggle credentials (KAGGLE_USERNAME/KAGGLE_KEY) to replace the SYNTHETIC dataset with NIH ChestX-ray14.
- Optional: allow download.pytorch.org for CPU-only torch wheels in Docker builds (PyPI torch works but pulls CUDA libs; image 3.4 GB).
- Change demo passwords / run scripts/gen_env.py before any non-demo use.

## Log
- 21:00 Env: no GPU, Docker daemon startable, no Kaggle creds -> SYNTHETIC fallback.
- 21:10 Phase 2 data pipeline: synthetic NIH-shaped set (3000 imgs), patient-level non-IID partition, DICOM PHI strip.
- 21:16 ML core + smoke: DenseNet-121 0.55 s/step @128px CPU; Grad-CAM parity with pytorch-grad-cam corr=1.0.
- 21:30 Real Flower gRPC session across 5 processes: 2 rounds FedAvg, per-site AUROC logged, registry s2-r1/s2-r2.
- 21:40 Tests: 36 unit + 8 live-API RBAC tests passing.
- 21:45 Centralised baseline (synthetic): research-val AUROC 0.983, global-test 0.981.
- 2026-12-16 Frontend (all roles) built: tsc/eslint/vite build ok, check:no-blue passes. 44 Python tests green.
- 2026-12-16 Fixed node OOM (malloc_trim after train/eval/inference, MALLOC_ARENA_MAX=2, float32 rogue scoring, launcher restart policy). demo_scenario: hospital-c label-flip flagged round 1 (z=7.3), quarantined; AUROC 0.899→0.743 poisoned round→0.974 after quarantine (docs/results/demo_scenario.json).
- 2026-12-16 Docker Compose (5 Postgres, MLflow, TLS aggregator, per-node volumes), nginx, .env.example, gen_env.py.
- 2026-12-16 Feedback loop: doctor.c signed 30 studies (76 corrections), next round used 140 local labels; hospital-c local val AUROC 0.905→0.942 (confounded with extra round; docs/results/feedback_scenario.json).
- 2026-12-16 Drift: simulate-drift at hospital-b raised prediction-drift alert at aggregator; found false alarm from small-sample PSI, fixed with bias-corrected PSI + test. Rollback s6-r1→s5-r4 verified (200).
- 2026-12-16 Playwright E2E (5 specs: doctor keyboard-only emergency read/correct/sign-off, doctor UI guard, hospital admin, platform admin, researcher) all pass. Fixed: sign-off dialog Enter hit the Close button (Radix initial focus) → data-autofocus; emergency sign-off confirmation; login node picker focus ring.
- 2026-12-16 Added node job local_eval (per-site scoring of any version). scripts/report_results.py → docs/results/RESULTS.md: global test mean AUROC baseline 0.981 vs federated s5-r4 0.975 (SYNTHETIC); per site 0.96–0.99.
- 2026-12-16 DP round (σ=1.1, C=1): ε=4.78/10 per node at aggregator /api/nodes and hospital /api/admin/privacy.
- 2026-12-16 Docs: README, ARCHITECTURE (mermaid), PRIVACY (MIA attack AUC 0.43 measured), MODEL_CARD, DEMO; CI workflow (python lint+tests, web lint/build/no-blue, compose config).
- 2026-12-16 Docker: images built; compose up → data-init (SYNTHETIC 3000 imgs, partition, certs) → aggregator HTTPS + 4 nodes on Postgres all healthy; FL round over gRPC/TLS via nginx OK (8 transfers, only global_model/model_update); Playwright 5/5 against nginx UI.
- 2026-12-16 Accessibility: axe (WCAG 2 A/AA) on login, worklist, study (dark), hospital-admin privacy, platform-admin pages → 0 serious/critical after fixes (ink tokens #8C5A10/#256A42 for text, dark-theme on-primary #121110, un-nested finding controls). Performance: inference 0.15 s/image @224 px, 1 CPU thread (14 Grad-CAMs + 20 MC passes); emergency view usable 0.42 s after opening login. Fairness page error state added.
