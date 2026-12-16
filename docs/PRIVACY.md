# Privacy

RadioFed is designed so that patient images and identifiers never leave the hospital that holds them. This document says what protects that, what is only partly protected, and what is not done yet.

## What leaves a hospital

Only three kinds of payload, all checked by `ml/fl/guard.py` before they are sent:

| Kind | Content |
|---|---|
| `model_update` | float tensors whose shapes exactly match the model's parameters |
| `evaluation_metrics` | scalars under allow-listed keys (AUROC, loss, counts, ε, ...) |
| `heartbeat` | the same scalar allow-list, plus the node's own ID |

Anything else is refused: unknown payload kinds, unknown metric keys, strings other than a node ID, byte buffers carrying PNG/JPEG/DICOM/TIFF magic numbers, and tensors of the wrong shape. The guard fails closed. A coding mistake raises an error; it does not leak data. The aggregator re-applies the same checks to what it receives.

`tests/test_outbound_payloads.py` runs a real training round and inspects every outbound payload; `tests/test_api_rbac.py` checks the aggregator rejects non-scalar reports.

Every outbound payload is also logged on the hospital (type, size, SHA-256, destination, accepted or refused). The hospital admin's **Privacy verification** page shows this log and the count of image, DICOM or PHI payloads, which is zero.

## Ingest

- DICOM: only an allow-list of technical tags (modality, view, photometric interpretation, pixel spacing, windowing) is read. Names, IDs, dates, institution, physicians and every other tag are discarded at ingest. Pixel data gets VOI LUT and MONOCHROME1 inversion.
- PNG/JPEG uploads are re-encoded to grayscale PNG, which drops EXIF and other metadata.
- Patient IDs in the NIH data are used only for splitting and stay on the node.

## Differential privacy

- Update-level DP: each site's whole round update is clipped to norm C and Gaussian noise σ·C is added. ε is tracked with an RDP accountant (δ = 1e-5) per node. It is shown to the platform admin (Nodes) and the hospital admin (Privacy). A node stops releasing updates when its budget is spent.
- Measured: one round with σ = 1.1, C = 1 spent ε = 4.78 of a budget of 10 per node.
- **Honest limitation:** with 4 sites and ~7M parameters, noise that gives a meaningful ε swamps the signal and the model does not learn. DP is therefore **off by default**, and on only for demonstration. Real deployments need many more sites, DP-SGD at the sample level (Opacus is installed), or a smaller fine-tuned head.

## Membership inference

Each hospital can run a loss-threshold membership-inference attack against its local model (Privacy page, "Run test now"). Measured on hospital-a's local model: **attack AUC 0.43** on 120 members vs 120 non-members, about chance (low risk). This attack is simple; stronger shadow-model attacks would score higher.

## Secure aggregation

**Stubbed.** `ml/fl/secagg.py` has the interface and a pairwise-mask implementation for tests. It is not in the live training path because:

1. Flower SecAgg+ needs the newer ServerApp runtime, and
2. secure aggregation hides individual updates, which would disable rogue-node scoring and robust aggregation, the protections against poisoning.

This is a real trade-off. See `docs/DECISIONS.md`.

## Transport and access

- TLS between nodes and the aggregator (HTTPS API and gRPC), using a self-signed network CA from `scripts/gen_certs.py`. Nodes pin that CA, and only the aggregator holds the server key.
- Per-service JWT secrets with issuer checks, RBAC in the backend, and hash-chained audit logs.

## Compliance report

The hospital admin can download a PDF privacy report for any round range: outbound payload summary, ε spent vs budget and the latest membership-inference result.

## Not done

- No formal DPIA, HIPAA or GDPR review. This is a simulation.
- No hardware-backed key storage. Secrets come from environment variables or a `.env` file.
- Gradient-inversion attacks on model updates are not evaluated. Without secure aggregation or DP, an honest-but-curious aggregator could attempt them.
