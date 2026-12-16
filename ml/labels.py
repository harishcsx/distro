"""Shared label schema for RadioFed.

Every dataset adapter maps its native labels onto this schema so training,
federated aggregation and the UI never depend on a specific source dataset.
"""

from __future__ import annotations

LABELS: list[str] = [
    "Atelectasis",
    "Cardiomegaly",
    "Effusion",
    "Infiltration",
    "Mass",
    "Nodule",
    "Pneumonia",
    "Pneumothorax",
    "Consolidation",
    "Edema",
    "Emphysema",
    "Fibrosis",
    "Pleural_Thickening",
    "Hernia",
]
NUM_CLASSES = len(LABELS)
NO_FINDING = "No Finding"

# Urgency tiers used by the doctor worklist. Critical findings float to the top.
SEVERITY: dict[str, str] = {
    "Pneumothorax": "critical",
    "Edema": "critical",
    "Pneumonia": "urgent",
    "Effusion": "urgent",
    "Consolidation": "urgent",
    "Mass": "urgent",
    "Cardiomegaly": "routine",
    "Atelectasis": "routine",
    "Infiltration": "routine",
    "Nodule": "routine",
    "Emphysema": "routine",
    "Fibrosis": "routine",
    "Pleural_Thickening": "routine",
    "Hernia": "routine",
}
SEVERITY_RANK = {"critical": 3, "urgent": 2, "routine": 1}


def display_name(label: str) -> str:
    return label.replace("_", " ")


def encode(findings: str | list[str]) -> list[int]:
    """Encode an NIH-style 'A|B' string (or list) to a multi-hot vector."""
    if isinstance(findings, str):
        items = [f.strip() for f in findings.split("|") if f.strip()]
    else:
        items = list(findings)
    vec = [0] * NUM_CLASSES
    for item in items:
        if item in LABELS:
            vec[LABELS.index(item)] = 1
    return vec


def decode(vec: list[int] | list[float], threshold: float = 0.5) -> list[str]:
    return [LABELS[i] for i, v in enumerate(vec) if v >= threshold]
