"""Aggregation, DP accounting, rogue scoring, outbound guard, SecAgg stub."""

import numpy as np
import pytest

from ml.fl.aggregation import aggregate, coordinate_median, fedavg, multi_krum, trimmed_mean
from ml.fl.dp import PrivacyLedger, clip_and_noise, epsilon
from ml.fl.guard import OutboundViolation, check_outbound
from ml.fl.secagg import PairwiseMaskingDemo
from ml.monitoring.rogue import score_updates


def _updates(attacker_scale=None):
    rng = np.random.default_rng(0)
    ups = [([rng.normal(1.0, 0.01, (10,)), rng.normal(0, 0.01, (2, 2))], 10) for _ in range(4)]
    if attacker_scale:
        ups.append(([np.full((10,), attacker_scale), np.full((2, 2), attacker_scale)], 10))
    return ups


def test_fedavg_weighted():
    ups = [([np.array([0.0])], 1), ([np.array([3.0])], 2)]
    assert fedavg(ups)[0][0] == pytest.approx(2.0)


def test_robust_rules_resist_outlier():
    ups = _updates(attacker_scale=100.0)
    assert abs(fedavg(ups)[0].mean() - 1) > 10
    assert coordinate_median(ups)[0].mean() == pytest.approx(1.0, abs=0.05)
    assert trimmed_mean(ups, 0.2)[0].mean() == pytest.approx(1.0, abs=0.05)
    agg, chosen = multi_krum(ups, f=1)
    assert 4 not in chosen and agg[0].mean() == pytest.approx(1.0, abs=0.05)
    _, krum_chosen = aggregate("krum", ups, f=1)
    assert krum_chosen != [4]


def test_rogue_scoring_flags_attacker():
    rng = np.random.default_rng(1)
    honest = [rng.normal(0.1, 0.02, 500) for _ in range(4)]
    attacker = -5 * np.ones(500)
    scores = score_updates(honest + [attacker], ["a", "b", "c", "d", "evil"])
    flagged = {s["node_id"] for s in scores if s["flagged"]}
    assert flagged == {"evil"}


def test_dp_epsilon_grows_and_budget_enforced():
    e1, e5 = epsilon(1.0, 1), epsilon(1.0, 5)
    assert 0 < e1 < e5
    assert epsilon(2.0, 5) < e5
    ledger = PrivacyLedger(noise_multiplier=1.0, budget=e1 + 0.01)
    assert ledger.can_release(0) and not ledger.can_release(1)


def test_clip_and_noise_bounds_norm():
    rng = np.random.default_rng(0)
    delta = [np.full((100,), 10.0)]
    clipped, pre = clip_and_noise(delta, clip_norm=1.0, noise_multiplier=0.0, rng=rng)
    assert pre == pytest.approx(100.0)
    assert np.linalg.norm(clipped[0]) == pytest.approx(1.0, rel=1e-5)


def test_guard_accepts_model_update():
    t = [np.zeros((3, 3), np.float32)]
    sha = check_outbound("model_update", t, {"node_id": "hospital-a", "train_loss": 0.3}, [(3, 3)])
    assert len(sha) == 64


@pytest.mark.parametrize(
    "kind,tensors,metrics,shapes",
    [
        ("image_upload", None, {}, None),
        ("model_update", [np.zeros((224, 224), np.uint8)], {}, [(224, 224)]),
        ("model_update", [np.zeros((4, 4), np.float32)], {}, [(3, 3)]),
        ("evaluation_metrics", None, {"patient_id": "SYNTHETIC-000123"}, None),
        ("evaluation_metrics", None, {"node_id": "Jane Doe MRN 123"}, None),
        ("evaluation_metrics", None, {"status": b"\x89PNG\r\n"}, None),
        ("evaluation_metrics", None, {"mean_auroc": [0.1, 0.2]}, None),
        ("heartbeat", [np.zeros(3, np.float32)], {}, None),
    ],
)
def test_guard_blocks_non_model_payloads(kind, tensors, metrics, shapes):
    with pytest.raises(OutboundViolation):
        check_outbound(kind, tensors, metrics, shapes)


def test_secagg_demo_masks_cancel():
    sa = PairwiseMaskingDemo()
    vecs = {c: np.random.default_rng(i).normal(size=8) for i, c in enumerate("abc")}
    masked = [sa.mask(c, v, list(vecs), round_seed=7) for c, v in vecs.items()]
    assert not np.allclose(masked[0], vecs["a"])
    assert np.allclose(sa.unmask_sum(masked), sum(vecs.values()))
