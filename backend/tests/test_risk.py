"""风险估计的统计性质与缺少成对读数时的回退。"""
from random import Random

from src.business.claims import KIND_RISK, estimate_risks, risk_sort_key


def _rows(center, noise_pairs=0.10, seed=3):
    rng = Random(seed)
    rows = []
    for index in range(72):
        rows.append({
            "sample_id": f"B{index:03}", "split": "基准", "paper": "厚竹纸", "batch": "Z-B",
            "density": 1.0 + rng.gauss(0, 0.2), "ink_mass": 500 + rng.gauss(0, 80),
        })
    for index in range(24):
        rows.append({
            "sample_id": f"H{index:03}", "split": "留出", "paper": "厚竹纸", "batch": "Z-H",
            "density": 1.0 + rng.gauss(0, 0.2), "ink_mass": 500 + rng.gauss(0, 80),
        })
    values = [center - 0.10, center - 0.06, center - 0.03, center - 0.01,
              center + 0.01, center + 0.03, center + 0.06, center + 0.12]
    for index, value in enumerate(values):
        rows.append({
            "sample_id": f"P{index}", "split": "待查", "paper": "厚竹纸", "batch": "Z-T",
            "density": value, "ink_mass": 500 + (value - 1.0) * 250,
        })
    pairs = []
    for index in range(40):
        density = 1.0 + rng.gauss(0, 0.2)
        ink = 500 + rng.gauss(0, 80)
        pairs.append({
            "sample_id": f"HP{index}", "paper": "厚竹纸",
            "density": density, "ink_mass": ink,
            "remeasure_density": density + rng.gauss(0, noise_pairs),
            "remeasure_ink_mass": ink + rng.gauss(0, 70),
        })
    return rows, pairs


def test_near_threshold_samples_get_positive_risk():
    # 批次漂移刚过阈值时，重测中央的样张最可能把决定翻回“维持试印”。
    rows, pairs = _rows(center=0.96)
    snapshot = estimate_risks(rows, pairs, simulations=600, seed=1)
    assert all(entry["base_decision"] == "维持试印" for entry in snapshot.values())
    positive = [entry for entry in snapshot.values() if entry["risk"] and entry["risk"] > 0]
    assert positive, snapshot


def test_clear_isolation_has_low_flip_probability():
    # 批次深陷低位，单张复测几乎不可能推翻隔离决定。
    rows, pairs = _rows(center=0.72)
    snapshot = estimate_risks(rows, pairs, simulations=200, seed=1)
    assert all(entry["base_decision"] == "批次隔离复测" for entry in snapshot.values())
    assert all((entry["risk"] or 0.0) < 0.05 for entry in snapshot.values())


def test_missing_pairs_yield_no_risk():
    rows, _ = _rows(center=0.9)
    snapshot = estimate_risks(rows, [], simulations=50, seed=1)
    assert all(entry["risk"] is None for entry in snapshot.values())


def test_risk_is_deterministic_for_fixed_seed():
    rows, pairs = _rows(center=0.96)
    first = estimate_risks(rows, pairs, simulations=120, seed=11)
    second = estimate_risks(rows, pairs, simulations=120, seed=11)
    assert {key: value["risk"] for key, value in first.items()} == {
        key: value["risk"] for key, value in second.items()
    }
