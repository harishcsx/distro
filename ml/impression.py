"""Template-based AI draft impression (no free-form generation).

Every sentence comes from a fixed template keyed on a finding and a confidence
band, so the draft can never invent findings the model did not output.
"""

from __future__ import annotations

from ml.labels import SEVERITY, display_name

PHRASES = {
    "Pneumothorax": "pneumothorax",
    "Effusion": "pleural effusion",
    "Cardiomegaly": "enlarged cardiac silhouette (cardiomegaly)",
    "Edema": "pulmonary oedema pattern",
    "Pneumonia": "airspace opacity suggestive of pneumonia",
    "Consolidation": "consolidation",
    "Atelectasis": "atelectasis",
    "Infiltration": "infiltrative opacity",
    "Mass": "mass lesion",
    "Nodule": "pulmonary nodule",
    "Emphysema": "emphysematous changes",
    "Fibrosis": "fibrotic changes",
    "Pleural_Thickening": "pleural thickening",
    "Hernia": "hiatus hernia",
}


def band(p: float, thr: float) -> str:
    if p >= max(0.8, thr + 0.3):
        return "Findings consistent with"
    if p >= thr:
        return "Possible"
    return "Low probability of"


def draft(findings: list[dict]) -> str:
    """``findings``: [{label, probability, threshold, positive, zone?}] ranked."""
    positives = [f for f in findings if f["positive"]]
    lines: list[str] = []
    if not positives:
        lines.append("No finding above the model's alert threshold.")
    for f in positives[:4]:
        where = f" ({f['zone']})" if f.get("zone") else ""
        lines.append(f"{band(f['probability'], f['threshold'])} {PHRASES.get(f['label'], display_name(f['label']))}{where}.")
    crit = [f for f in positives if SEVERITY.get(f["label"]) == "critical"]
    if crit:
        lines.append("Critical finding flagged: urgent clinician review recommended.")
    lines.append("AI draft for decision support only; requires clinician confirmation.")
    return " ".join(lines)
