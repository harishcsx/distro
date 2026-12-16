# Model card: RadioFed chest X-ray model

## Summary

| | |
|---|---|
| Architecture | DenseNet-121 (torchvision), ImageNet-pretrained, dropout 0.2 then a 14-way sigmoid head (CheXNet-style) |
| Task | Multi-label classification of 14 thoracic findings on frontal chest X-rays |
| Training | Federated learning across 3 hospitals and 1 research node (Flower); FedAvg, FedProx, FedBN or robust aggregation |
| Output | Calibrated probability per finding, per-class threshold, uncertainty flag, Grad-CAM heatmap, template impression draft |
| Owner | Irynt Pvt Ltd |
| Status | **Research prototype. Not a medical device. Not cleared for clinical use.** |

## Intended use

Decision support for clinicians reading frontal (PA/AP) adult chest X-rays: triage of a worklist by AI urgency, a second look at findings, and an explanation of where the model looked. **The clinician makes the diagnosis.** Every screen says so.

Out of scope: lateral views, paediatric images, non-chest images (the OOD guard warns but cannot catch everything), CT, final reports without clinician review, and any use where the model's output is acted on without a qualified reader.

## Data

- **Designed for:** NIH ChestX-ray14 (~112k images, ~30k patients, 14 findings). Labels were mined from radiology reports by NLP and are known to be noisy (published estimates put some classes well below 90% label accuracy). Metrics on NIH labels measure agreement with those noisy labels, not with ground truth.
- **This build was trained on SYNTHETIC data** (no Kaggle credentials were available). The generator draws simple patterns for each finding on random noise images. It is far easier than real radiographs. **Every number below comes from synthetic data and must not be read as clinical performance.**
- Split by patient: 15% of patients form a global test set no client trains on; the research node holds a validation slice; the rest are partitioned across hospitals non-IID (Dirichlet α = 0.5 label skew, 50/30/20 sizes, per-site scanner effects: contrast, brightness, noise, blur).
- Training-set sizes in this build: hospital-a 759, hospital-b 441, hospital-c 262, research 308 images.

## Training details

- Input 128 px in this CPU build (224 px default; 320/512 configurable), grayscale replicated to 3 channels, ImageNet normalisation.
- BCE with per-class positive weights (focal loss optional). Mild augmentation: rotation, scale, brightness/contrast. **No horizontal flips** (anatomy is not symmetric).
- Calibration: temperature scaling on the research validation set each round. Thresholds: Youden's J per class, stored with the version.
- Uncertainty: MC-dropout spread over the head; high-spread or near-threshold findings are flagged "Needs radiologist review".

## Results (SYNTHETIC data, 128 px, CPU)

From `docs/results/RESULTS.md`, produced by `scripts/report_results.py`:

| | Centralised baseline | Federated (`s5-r4`, FedAvg, hospital-c quarantined) |
|---|---|---|
| Global test mean AUROC (n = 469) | 0.981 | 0.975 |
| Global test mean AUPRC | 0.842 | 0.831 |
| ECE | 0.078 | 0.127 |

Per site (own validation data and scanner): hospital-a 0.986 → 0.987, hospital-b 0.972 → 0.971, hospital-c 0.970 → 0.960, research 0.983 → 0.978 (baseline → federated). Hardest classes: Pneumonia (0.895 federated), Nodule (0.944), Infiltration (0.932).

Fairness slices on the global test set (federated): female 0.972, male 0.978; age < 40: 0.971, 40–59: 0.967, 60+: 0.982 mean AUROC. On synthetic data, these slices only check that the reporting works.

The federated model is slightly worse calibrated (ECE 0.127 vs 0.078) because its temperature is fitted on one site's validation set each round.

## Robustness

- A label-flipping hospital was flagged in round 1 (update-norm z = 7.3) and quarantined. That poisoned round dropped global validation AUROC from 0.899 to 0.743; after quarantine it recovered to 0.974 (`docs/results/demo_scenario.json`).
- Drift: a simulated scanner change raised prediction-drift alerts at the aggregator. PSI is bias-corrected for small sample counts.

## Explainability

Grad-CAM on the last dense block, computed for all 14 findings in one pass and checked against `pytorch-grad-cam` (correlation 1.0). Shown with the inferno colormap. The research node runs a weight-randomisation sanity check and a pointing-game/IoU check against the bounding boxes. **The heatmap shows where the model looked, not proof of disease.**

## Limitations and risks

- **No real-data results yet.** Load NIH ChestX-ray14 and re-run `scripts/report_results.py` before drawing any conclusion.
- NIH label noise caps measurable performance and can hide failure modes.
- Synthetic findings are near-separable, so the AUROC values above are inflated.
- External validation runs on a synthetic shifted set unless CheXpert is supplied to the research node.
- Differential privacy at useful ε destroys utility with 4 sites. DP is off by default (see PRIVACY.md).
- Automation bias: clinicians may over-trust confident outputs. The UI shows uncertainty, labels drafts as AI, and requires sign-off.

## Versioning

Every global round creates a registry version with SHA-256, metrics, strategy, participants, excluded nodes and ε. Promotion and rollback are audited. Each signed report records the model version used.
