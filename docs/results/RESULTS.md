# Results: federated vs centralised baseline

> **SYNTHETIC DATA.** These numbers come from the generated stand-in dataset, whose findings are painted-on patterns that are far easier than real radiographs. They prove the pipeline works end to end; they say nothing about clinical accuracy. Re-run `scripts/report_results.py` after loading NIH ChestX-ray14.

Federated model: `s5-r4` (strategy fedavg, excluded nodes: hospital-c). Baseline: `baseline`, trained centrally on the pooled hospital training sets (comparison only; pooling is what federated learning avoids). All evaluations at 128 px on CPU.

## Global held-out test set (research node, patients never used in training)

n = 469 images. Calibrated with each version's own temperature; thresholds from validation.

| Metric | Centralised baseline | Federated |
|---|---|---|
| Mean AUROC | 0.981 | 0.975 |
| Mean AUPRC | 0.842 | 0.831 |
| ECE | 0.078 | 0.127 |

### Per class (AUROC)

| Finding | Baseline | Federated | Δ |
|---|---|---|---|
| Atelectasis | 0.986 | 0.981 | -0.005 |
| Cardiomegaly | 1.000 | 1.000 | +0.000 |
| Effusion | 0.999 | 0.998 | -0.001 |
| Infiltration | 0.934 | 0.932 | -0.003 |
| Mass | 0.980 | 0.982 | +0.002 |
| Nodule | 0.974 | 0.944 | -0.030 |
| Pneumonia | 0.903 | 0.895 | -0.008 |
| Pneumothorax | 0.996 | 0.980 | -0.016 |
| Consolidation | 0.958 | 0.946 | -0.012 |
| Edema | 1.000 | 1.000 | +0.000 |
| Emphysema | 1.000 | 0.998 | -0.002 |
| Fibrosis | 1.000 | 1.000 | +0.000 |
| Pleural_Thickening | 1.000 | 0.998 | -0.002 |
| Hernia | 1.000 | 1.000 | +0.000 |

## Per site (each node's own validation data and scanner effects)

| Site | n | Baseline mean AUROC | Federated mean AUROC |
|---|---|---|---|
| hospital-a | 131 | 0.986 | 0.987 |
| hospital-b | 62 | 0.972 | 0.971 |
| hospital-c | 46 | 0.970 | 0.960 |
| research-institute | 321 | 0.983 | 0.978 |

Classes with no positives in a split show n/a. Small sites have few positives per class, so their per-class numbers are noisy; see `results.json` for the full breakdown.
