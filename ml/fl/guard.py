"""Outbound payload guard: the only gate for data leaving a hospital node.

Every message a node sends to the aggregator passes through ``check_outbound``.
It enforces an allow-list: model weight tensors whose shapes exactly match the
model's parameter shapes, and scalar metrics with allow-listed key prefixes.
Images, DICOM bytes, strings with identifiers and anything unexpected are
refused, so a coding mistake fails closed instead of leaking data.
"""

from __future__ import annotations

import hashlib
import re

import numpy as np

ALLOWED_KINDS = {"model_update", "evaluation_metrics", "heartbeat"}
METRIC_KEY = re.compile(
    r"^(node_id|round|train_loss|val_loss|steps|samples|seconds|eps_spent|eps_budget|dp_sigma|"
    r"dp_clip|update_norm|skipped|stopped_early|attack|mean_auroc|mean_auprc|ece|n|temperature|"
    r"auroc/[A-Za-z_]+|thr/[A-Za-z_]+|corrections_used|drift_[a-z_]+|status|dataset_count|"
    r"cpu_percent|gpu|version|approved|inference_count|agreement_rate|mia_auc|online)$"
)
NODE_ID = re.compile(r"^(hospital-[a-z]|research-institute)$")
IMAGE_MAGIC = (b"\x89PNG", b"\xff\xd8\xff", b"DICM", b"II*\x00", b"MM\x00*")


class OutboundViolation(Exception):
    pass


def _check_scalar(key: str, value) -> None:
    if not METRIC_KEY.match(key):
        raise OutboundViolation(f"metric key not allow-listed: {key!r}")
    if isinstance(value, bool) or value is None:
        return
    if isinstance(value, (int, float, np.integer, np.floating)):
        return
    if isinstance(value, str):
        if key in ("node_id",) and NODE_ID.match(value):
            return
        if key in ("skipped", "attack", "status", "version", "gpu") and len(value) <= 64 and re.fullmatch(
            r"[A-Za-z0-9_.:\- ]*", value
        ):
            return
        raise OutboundViolation(f"string metric not allowed for {key!r}")
    raise OutboundViolation(f"metric {key!r} has non-scalar type {type(value).__name__}")


def check_outbound(
    kind: str,
    tensors: list[np.ndarray] | None,
    metrics: dict | None,
    expected_shapes: list[tuple[int, ...]] | None = None,
) -> str:
    """Validate a payload; return its sha256. Raises OutboundViolation."""
    if kind not in ALLOWED_KINDS:
        raise OutboundViolation(f"payload kind not allowed: {kind}")
    h = hashlib.sha256()
    tensors = tensors or []
    if tensors and kind != "model_update":
        raise OutboundViolation("only model updates may carry tensors")
    if kind == "model_update":
        if expected_shapes is None or len(tensors) != len(expected_shapes):
            raise OutboundViolation("model update does not match model parameter list")
        for t, shape in zip(tensors, expected_shapes):
            arr = np.asarray(t)
            if tuple(arr.shape) != tuple(shape):
                raise OutboundViolation(f"tensor shape {arr.shape} != model shape {shape}")
            if arr.dtype.kind not in "f":
                raise OutboundViolation(f"non-float tensor dtype {arr.dtype}")
            h.update(arr.tobytes())
    for k, v in (metrics or {}).items():
        if isinstance(v, (bytes, bytearray)):
            if any(bytes(v).startswith(m) for m in IMAGE_MAGIC):
                raise OutboundViolation(f"image bytes detected in metric {k!r}")
            raise OutboundViolation(f"raw bytes not allowed in metric {k!r}")
        _check_scalar(k, v)
        h.update(f"{k}={v}".encode())
    return h.hexdigest()
