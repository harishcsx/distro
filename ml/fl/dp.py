"""Update-level differential privacy (clip + Gaussian noise) with RDP accounting.

Each round a site releases one clipped, noised model update. With sampling
rate 1 this is the Gaussian mechanism with sensitivity C and noise sigma*C,
whose Renyi DP at order a is a / (2 sigma^2). RDP composes additively over
rounds and converts to (eps, delta)-DP. This protects the *site's* update as a
whole (a stronger unit than a single example); see docs/PRIVACY.md.
"""

from __future__ import annotations

import math

import numpy as np

ORDERS = [1.25, 1.5, 1.75, 2, 2.5, 3, 4, 5, 6, 8, 10, 12, 16, 20, 32, 64, 128, 256]


def clip_and_noise(
    delta: list[np.ndarray], clip_norm: float, noise_multiplier: float, rng: np.random.Generator
) -> tuple[list[np.ndarray], float]:
    norm = float(np.sqrt(sum(float((d.astype(np.float64) ** 2).sum()) for d in delta)))
    scale = min(1.0, clip_norm / (norm + 1e-12))
    sigma = noise_multiplier * clip_norm
    out = [
        (d * scale + rng.normal(0, sigma, d.shape)).astype(d.dtype) if sigma > 0 else d * scale
        for d in delta
    ]
    return out, norm


def rdp_gaussian(noise_multiplier: float, steps: int) -> list[float]:
    if noise_multiplier <= 0:
        return [math.inf] * len(ORDERS)
    return [steps * a / (2 * noise_multiplier**2) for a in ORDERS]


def epsilon(noise_multiplier: float, steps: int, delta: float = 1e-5) -> float:
    if steps == 0:
        return 0.0
    rdp = rdp_gaussian(noise_multiplier, steps)
    return float(min(r + math.log(1 / delta) / (a - 1) for r, a in zip(rdp, ORDERS)))


class PrivacyLedger:
    """Tracks rounds released per node and the resulting epsilon."""

    def __init__(self, noise_multiplier: float, budget: float, delta: float = 1e-5):
        self.noise_multiplier = noise_multiplier
        self.budget = budget
        self.delta = delta

    def spent(self, rounds: int) -> float:
        return epsilon(self.noise_multiplier, rounds, self.delta)

    def can_release(self, rounds_so_far: int) -> bool:
        return self.spent(rounds_so_far + 1) <= self.budget
