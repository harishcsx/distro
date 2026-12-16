"""Secure aggregation interface (HONEST STUB).

Flower's SecAgg+ requires the newer ServerApp/ClientApp + mods runtime and is
incompatible with per-client anomaly scoring and robust aggregation (the server
would only ever see the masked sum, so it could not score or quarantine a
rogue node). RadioFed therefore ships:

* ``SecureAggregator`` - the interface real deployments plug into, and
* ``PairwiseMaskingDemo`` - an educational pairwise additive-masking
  implementation used in tests to show masks cancel in the sum.

Production aggregation in this build is NOT secure-aggregated; this is stated
in docs/DECISIONS.md and docs/PRIVACY.md. DP noise + TLS are active instead.
"""

from __future__ import annotations

import hashlib
from abc import ABC, abstractmethod

import numpy as np


class SecureAggregator(ABC):
    enabled: bool = False

    @abstractmethod
    def mask(self, client_id: str, vector: np.ndarray, peers: list[str], round_seed: int) -> np.ndarray: ...

    @abstractmethod
    def unmask_sum(self, masked: list[np.ndarray]) -> np.ndarray: ...


class PairwiseMaskingDemo(SecureAggregator):
    """Each pair (i, j) shares a seed; i adds PRG(seed), j subtracts it."""

    enabled = False  # demonstration only; not wired into the live strategy

    def mask(self, client_id, vector, peers, round_seed):
        out = vector.astype(np.float64).copy()
        for peer in peers:
            if peer == client_id:
                continue
            a, b = sorted([client_id, peer])
            seed = int(hashlib.sha256(f"{a}|{b}|{round_seed}".encode()).hexdigest()[:8], 16)
            noise = np.random.default_rng(seed).normal(0, 1e3, vector.shape)
            out += noise if client_id == a else -noise
        return out

    def unmask_sum(self, masked):
        return np.sum(masked, axis=0)
