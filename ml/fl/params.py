"""Model <-> list-of-ndarray conversion, with FedBN key filtering."""

from __future__ import annotations

from collections import OrderedDict

import numpy as np
import torch
import torch.nn as nn


def _is_bn_key(key: str) -> bool:
    # DenseNet names its BatchNorm layers norm0/norm1/norm2/norm5.
    return ".norm" in key or key.startswith("norm")


def shared_keys(model: nn.Module, fedbn: bool = False) -> list[str]:
    keys = [k for k in model.state_dict() if not k.endswith("num_batches_tracked")]
    if fedbn:
        keys = [k for k in keys if not _is_bn_key(k)]
    return keys


def get_parameters(model: nn.Module, fedbn: bool = False) -> list[np.ndarray]:
    sd = model.state_dict()
    return [sd[k].detach().cpu().numpy().copy() for k in shared_keys(model, fedbn)]


def set_parameters(model: nn.Module, params: list[np.ndarray], fedbn: bool = False) -> None:
    keys = shared_keys(model, fedbn)
    if len(keys) != len(params):
        raise ValueError(f"Parameter count mismatch: model {len(keys)} vs received {len(params)}")
    sd = model.state_dict()
    new = OrderedDict()
    for k, v in zip(keys, params):
        if tuple(sd[k].shape) != tuple(v.shape):
            raise ValueError(f"Shape mismatch for {k}: {sd[k].shape} vs {v.shape}")
        new[k] = torch.from_numpy(np.asarray(v)).to(sd[k].dtype)
    model.load_state_dict(new, strict=False)


def expected_shapes(model: nn.Module, fedbn: bool = False) -> list[tuple[int, ...]]:
    sd = model.state_dict()
    return [tuple(sd[k].shape) for k in shared_keys(model, fedbn)]


def flatten(params: list[np.ndarray]) -> np.ndarray:
    return np.concatenate([np.asarray(p, dtype=np.float32).ravel() for p in params])


def nbytes(params: list[np.ndarray]) -> int:
    return int(sum(np.asarray(p).nbytes for p in params))
