# Architecture

## Topology

```mermaid
flowchart LR
  subgraph HA[hospital-a container]
    A_API[Node API<br/>FastAPI] --- A_DB[(Postgres)]
    A_API --- A_VOL[/data volume<br/>read-only/]
  end
  subgraph HB[hospital-b container]
    B_API[Node API] --- B_DB[(Postgres)]
    B_API --- B_VOL[/data volume/]
  end
  subgraph HC[hospital-c container]
    C_API[Node API] --- C_DB[(Postgres)]
    C_API --- C_VOL[/data volume/]
  end
  subgraph RI[research-institute container]
    R_API[Node API<br/>+ global test, XAI sanity,<br/>external validation] --- R_DB[(Postgres)]
    R_API --- R_VOL[/data volume/]
  end
  subgraph AG[aggregator container: Irynt]
    FL[Flower server<br/>gRPC + TLS :8080]
    AAPI[Aggregator API<br/>HTTPS :8000] --- AG_DB[(Postgres)]
    AAPI --- REG[(Model registry)]
    AAPI --> MLF[MLflow]
  end
  WEB[Web UI<br/>nginx :8088]

  A_API & B_API & C_API & R_API -- "heartbeat: scalar metrics only" --> AAPI
  A_API & B_API & C_API & R_API -- "model updates (dial-out)" --> FL
  WEB -- "/svc/hospital-a/..." --> A_API
  WEB -- "/svc/aggregator/..." --> AAPI
```

Every node is the same image (`services/node`) configured by environment variables. Each has its own data volume (mounted read-only), state volume, database, JWT secret and API key. No two nodes share a volume.

## Data flow

| Flow | Direction | Content | Guard |
|---|---|---|---|
| Heartbeat | node → aggregator, every 5 s | health, counts, drift scores, ε spent | `ml/fl/guard.py` allow-list on the node; re-checked by the aggregator |
| Training | node dials aggregator (gRPC, TLS) | model weights in; weight update + scalar metrics out | exact tensor shapes and allow-listed metric keys |
| Model sync | node pulls from aggregator | production weights, temperature, thresholds | node verifies SHA-256 |
| Research report | research node → aggregator | scalar global-test metrics | nested scalar check |
| Inference | browser ↔ hospital node | the doctor's own images | never leaves the hospital |

Hospitals open no inbound ports for federated learning. Nodes learn of a training session from the heartbeat response and dial out. That matches how a hospital firewall would be configured for an on-prem container.

## Federated round

1. The platform admin starts a session: strategy, rounds, local steps, μ, DP settings, optional attack simulation.
2. Each node's heartbeat sees the session and starts a Flower client.
3. `fit`: the node loads its training manifest plus doctor-confirmed local studies, trains, applies DP (if enabled), and passes the update through the outbound guard.
4. The aggregator scores each update (norm, cosine to the median update, distance to the robust aggregate), excludes quarantined nodes, and aggregates with the chosen rule.
5. `evaluate`: each node scores the new global model on its own validation set. The research node also fits temperature and per-class thresholds.
6. The registry stores the version: hash, metrics, strategy, participants, excluded nodes, ε. The admin promotes it to production, or rolls back.
7. Every send and receive is logged as a transfer event (node, round, direction, bytes), which drives the network-map animation.

## Strategies

FedAvg, FedProx (proximal term in the local loss), FedBN (BN statistics stay local; nodes overlay their own at inference), coordinate-wise median, trimmed mean, Krum and Multi-Krum. All live in `ml/fl/aggregation.py` as pure functions with tests.

## Inference

`ml/inference.py` runs on the hospital node: preprocessing, image-type and quality checks, OOD score on the embedding, one forward pass plus MC-dropout over the head, single-pass Grad-CAM for all 14 findings, then a template impression. Results are cached per study and model version. A background worker pre-reads the worklist so the study view opens instantly.

## Security

- JWT access tokens (15 min) and refresh tokens (8 h), signed per service with a per-service issuer: a token from one hospital is rejected everywhere else.
- RBAC is enforced in the backend: doctor, hospital admin, researcher, platform admin.
- Argon2 password hashes.
- Append-only, hash-chained audit log on every node and the aggregator.
- Node-to-aggregator calls carry a per-node API key; TLS with a pinned network CA.

## Frontend

React 18, TypeScript, Vite, Tailwind with a warm clinical palette (the default blue is removed from the theme, and a build check rejects blue in tokens and CSS), TanStack Query, React Router, Zustand, Recharts and react-flow. The X-ray viewer is a canvas with window/level, zoom/pan, and an inferno heatmap layer with opacity, threshold and contour modes. One SPA serves all roles. The node is chosen at login, and the browser talks to that node through `/svc/<node>/`.

## Running modes

| Mode | How | Notes |
|---|---|---|
| Docker Compose | `docker compose up --build` | TLS on, Postgres per node, MLflow |
| Local processes | `scripts/run_local.py` | SQLite per node, separate ports and directories, restart on crash |
| Tests | `pytest` | spawns real server processes for the RBAC tests |
