# RadioFed build progress

## Current phase
Phase 1: Scaffold

## Tasks

### Phase 1: Scaffold
- [ ] 1.1 Monorepo layout, pyproject (ruff/black/mypy), .gitignore, .env.example
- [ ] 1.2 Docker Compose + Dockerfiles (aggregator, node, web)
- [ ] 1.3 CI workflow (lint, tests, web build)
- [ ] 1.4 README skeleton, docs/DECISIONS.md

### Phase 2: Data
- [ ] 2.1 scripts/download_data.py (Kaggle, idempotent, disk check, --subset) with SYNTHETIC fallback
- [ ] 2.2 Patient-level split + global test + research validation slice
- [ ] 2.3 Non-IID partition (sizes, Dirichlet α, site effects) into per-node manifests and volumes
- [ ] 2.4 DICOM ingest with PHI stripping (VOI LUT, MONOCHROME1)
- [ ] 2.5 DatasetAdapter interface (NIH, CheXpert, folder) + shared label schema
- [ ] 2.6 Tests: no patient in two splits, global test isolated

### Phase 3: Centralised baseline
- [ ] 3.1 DenseNet-121 (ImageNet weights via HF mirror), 14 sigmoid heads, weighted BCE / focal
- [ ] 3.2 Train loop with wall-time cap, metrics (AUROC, AUPRC, sens/spec, ECE)
- [ ] 3.3 Temperature scaling + per-class thresholds (Youden)
- [ ] 3.4 Baseline saved in registry as `baseline`

### Phase 4: Federated training
- [ ] 4.1 Flower client (node) + server (aggregator) over gRPC
- [ ] 4.2 FedAvg, FedProx, FedBN
- [ ] 4.3 Per-site + global metrics; model registry with versions, rollback
- [ ] 4.4 Transfer event log (node, round, direction, bytes, time)

### Phase 5: Privacy & robustness
- [ ] 5.1 DP (clip + Gaussian noise) with RDP ε accounting per node, budget stop
- [ ] 5.2 Robust aggregation: median, trimmed mean, Krum, Multi-Krum
- [ ] 5.3 Rogue-update scoring + quarantine
- [ ] 5.4 Attack simulation (label flip, noise)
- [ ] 5.5 Membership-inference test
- [ ] 5.6 Outbound traffic log + guard; SecAgg interface/stub; TLS certs script

### Phase 6: XAI + inference
- [ ] 6.1 Grad-CAM / Grad-CAM++ per finding; caption + bbox
- [ ] 6.2 Uncertainty (MC-dropout/TTA), OOD guard, quality checks
- [ ] 6.3 Structured impression draft
- [ ] 6.4 Inference API on node

### Phase 7: Auth + RBAC + audit
- [ ] 7.1 JWT access/refresh, Argon2 hashing
- [ ] 7.2 RBAC enforced in backend, append-only audit log
- [ ] 7.3 Seeded demo users per role per node
- [ ] 7.4 API tests: cross-hospital and admin endpoints denied

### Phase 8: Frontend
- [ ] 8.1 Vite + React + TS + Tailwind (no blue) + tokens, layout, login
- [ ] 8.2 Doctor worklist
- [ ] 8.3 Study viewer: canvas, heatmap overlay (inferno), zoom/pan/WL, threshold, contour
- [ ] 8.4 Corrections, sign-off, upload, emergency mode, shortcuts
- [ ] 8.5 Hospital admin views
- [ ] 8.6 Platform admin views (nodes, training, rogue, drift, registry, network map)
- [ ] 8.7 Research views

### Phase 9: Feedback loop
- [ ] 9.1 Corrections become local labels in next round; before/after metric

### Phase 10: Drift + registry ops
- [ ] 10.1 Input/prediction/performance drift + alerts
- [ ] 10.2 Compare/promote/rollback

### Phase 11: Hardening
- [ ] 11.1 Unit + API tests green
- [ ] 11.2 Playwright E2E per role
- [ ] 11.3 Accessibility + performance pass

### Phase 12: Docs + demo
- [ ] 12.1 MODEL_CARD.md, PRIVACY.md, ARCHITECTURE.md, DEMO.md

## Acceptance criteria
- [ ] `docker compose up` starts all 5 nodes + frontend from a clean clone
- [ ] No image/DICOM/patient identifier sent from hospital to aggregator (tested)
- [ ] Patient-level split verified by test; global test never used in training
- [ ] Federated mean AUROC reported next to centralised baseline, per class and per site
- [ ] Grad-CAM renders for every finding with opacity/toggle/threshold, no-blue colormap
- [ ] Simulated poisoned node detected + quarantined; global metric recovers
- [ ] DP ε tracked per node, shown in admin + hospital-admin views
- [ ] Doctor: login → read, corrected, signed-off emergency case, keyboard only
- [ ] RBAC: Hospital A doctor cannot access Hospital B or admin endpoints (API test)
- [ ] Grep of frontend build finds no blue in theme tokens
- [ ] Every screen has loading, empty, error states
- [ ] On-screen decision-support notice

## Blocked

## Needs human

## Log
