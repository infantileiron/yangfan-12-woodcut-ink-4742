"""复测领样的风险估计与名额分配。

风险口径：对每张待查样张，用同纸面历史成对读数（原测 -> 复测）的偏差
自助抽样，把该样张的读数替换成“模拟复测后”的读数，重算所在批次的两维
分位中位数漂移，统计批次隔离决定发生翻转的次数比例。比例越高，说明重测
这一张越可能改变整批的隔离决定。

没有成对读数的纸面无法估计风险（risk 为 None），只能进入随机抽查池；
随机抽查对每张未领样等概率，保证任何一张都有机会被抽中。
"""
import hashlib
from random import Random
from statistics import median

from .drift import DRIFT_LIMIT, measure_drift
from .pairs import error_deltas
from .percentiles import EmpiricalRanks
from .profile import PROFILE
from .proofs import INDICATORS, group_proofs

BOUNDS = {
    column["key"]: (column.get("min"), column.get("max"))
    for column in PROFILE["columns"]
    if column["type"] == "number"
}
KIND_RISK = "risk"
KIND_SPOT = "spot"
KIND_LABELS = {KIND_RISK: "按风险入选", KIND_SPOT: "随机抽中"}


def clamp(name, value):
    low, high = BOUNDS[name]
    return min(max(value, low), high)


def seeded_rng(seed, name):
    digest = hashlib.sha256(f"{seed}:{name}".encode()).digest()
    return Random(int.from_bytes(digest[:8], "big"))


def _decision(ranks, holdout_medians):
    shift = max(
        (median(row[indicator] for row in ranks) - holdout_medians[indicator] for indicator in INDICATORS),
        key=abs,
    )
    return abs(shift) >= DRIFT_LIMIT, abs(shift)


def _simulate(transformer, holdout_medians, ranks, index, original, density_delta, ink_delta):
    simulated = list(ranks)
    simulated[index] = {
        "density": transformer.rank("density", clamp("density", original["density"] + density_delta)),
        "ink_mass": transformer.rank("ink_mass", clamp("ink_mass", original["ink_mass"] + ink_delta)),
    }
    return _decision(simulated, holdout_medians)


def estimate_risks(rows, pair_rows=None, simulations=160, seed=0):
    """返回 {sample_id: 风险明细}。rows 为完整试印行。"""
    errors = error_deltas(pair_rows or [])
    snapshot = {}
    for paper, reference, holdout, batches in group_proofs(rows):
        transformer = EmpiricalRanks(reference)
        holdout_ranks = transformer.transform(holdout)
        holdout_medians = {
            indicator: median(row[indicator] for row in holdout_ranks) for indicator in INDICATORS
        }
        deltas = errors.get(paper, [])
        for batch, pending in sorted(batches.items()):
            ranks = transformer.transform(pending)
            isolated, shift = _decision(ranks, holdout_medians)
            for index, (row, rank) in enumerate(zip(pending, ranks)):
                extremeness = max(abs(value - 0.5) for value in rank.values()) * 100
                entry = {
                    "sample_id": row["sample_id"],
                    "paper": paper,
                    "batch": batch,
                    "base_decision": "批次隔离复测" if isolated else "维持试印",
                    "base_shift_pp": round(shift * 100, 3),
                    "extremeness": round(extremeness, 3),
                    "risk": None,
                    "flips": 0,
                    "simulations": 0,
                }
                if deltas:
                    rng = seeded_rng(seed, f"risk:{row['sample_id']}")
                    flips = 0
                    for _ in range(simulations):
                        density_delta, ink_delta = rng.choice(deltas)
                        flipped, _ = _simulate(
                            transformer, holdout_medians, ranks, index, row, density_delta, ink_delta
                        )
                        flips += flipped != isolated
                    entry["risk"] = round(flips / simulations, 4)
                    entry["flips"] = flips
                    entry["simulations"] = simulations
                snapshot[row["sample_id"]] = entry
    return snapshot


def batch_drift(rows):
    """按当前读数重算各待查批的漂移与隔离决定。"""
    result = []
    for paper, reference, holdout, batches in group_proofs(rows):
        transformer = EmpiricalRanks(reference)
        holdout_ranks = transformer.transform(holdout)
        for batch, pending in sorted(batches.items()):
            result.append(measure_drift(paper, batch, holdout_ranks, transformer.transform(pending)))
    result.sort(key=lambda item: (-item["priority_pp"], item["paper"], item["batch"]))
    return result


def risk_sort_key(entry):
    risk = entry["risk"] if entry["risk"] is not None else -1.0
    return (-risk, -float(entry.get("extremeness", 0.0)), entry["sample_id"])


def risk_capacity(quota, spot_reserve):
    return max(0, quota - spot_reserve)


def next_pick(candidates, claimed_kinds, quota, spot_reserve, seed, ordinal):
    """按“风险优先、保留抽查名额”的规则挑下一张未领样。

    candidates: 可领样明细（含 sample_id / risk）。
    claimed_kinds: {已领 sample_id: kind}。
    返回 (sample_id, kind)；无剩余名额或无未领样时返回 None。
    """
    if quota - len(claimed_kinds) <= 0:
        return None
    unclaimed = [item for item in candidates if item["sample_id"] not in claimed_kinds]
    if not unclaimed:
        return None
    risk_claimed = sum(1 for kind in claimed_kinds.values() if kind == KIND_RISK)
    risk_pool = [item for item in unclaimed if item.get("risk") is not None]
    if risk_claimed < risk_capacity(quota, spot_reserve) and risk_pool:
        return sorted(risk_pool, key=risk_sort_key)[0]["sample_id"], KIND_RISK
    rng = seeded_rng(seed, f"spot:{ordinal}")
    return rng.choice(sorted(unclaimed, key=lambda item: item["sample_id"]))["sample_id"], KIND_SPOT


def plan_picks(candidates, claimed_kinds, quota, spot_reserve, count, seed, ordinal):
    """连续挑选至多 count 张，返回 [(sample_id, kind), ...]。"""
    picks = []
    taken = dict(claimed_kinds)
    for step in range(count):
        picked = next_pick(candidates, taken, quota, spot_reserve, seed, ordinal + step)
        if picked is None:
            break
        sample_id, kind = picked
        picks.append((sample_id, kind))
        taken[sample_id] = kind
    return picks
