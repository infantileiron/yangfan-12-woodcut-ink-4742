from src.business.claims import KIND_RISK, KIND_SPOT, next_pick, plan_picks, risk_capacity


def _candidates(risks):
    return [
        {"sample_id": sid, "risk": risk, "extremeness": 0.0, "paper": "厚竹纸", "batch": "Z-T"}
        for sid, risk in risks.items()
    ]


def test_risk_capacity_holds_spot_reserve():
    assert risk_capacity(6, 2) == 4
    assert risk_capacity(3, 0) == 3
    assert risk_capacity(2, 5) == 0


def test_highest_risk_picked_first():
    candidates = _candidates({"A": 0.1, "B": 0.9, "C": 0.4})
    sample, kind = next_pick(candidates, {}, quota=3, spot_reserve=0, seed=1, ordinal=0)
    assert (sample, kind) == ("B", KIND_RISK)


def test_spot_reserve_leaves_room_for_sampling():
    # 名额 3、抽查保留 2：最多 1 张按风险，其余进入随机池。
    candidates = _candidates({"A": 0.9, "B": 0.8, "C": 0.7, "D": None})
    picks = plan_picks(candidates, {}, quota=3, spot_reserve=2, count=3, seed=9, ordinal=0)
    kinds = [kind for _, kind in picks]
    assert kinds[0] == KIND_RISK
    assert kinds.count(KIND_RISK) == 1
    assert kinds.count(KIND_SPOT) == 2
    # 没有成对读数的纸面（risk 为 None）仍能通过抽查被选中。
    assert "D" in [sample for sample, _ in picks]


def test_no_double_claiming_and_quota():
    candidates = _candidates({"A": 0.9, "B": 0.2, "C": 0.3})
    picks = plan_picks(candidates, {}, quota=5, spot_reserve=0, count=5, seed=1, ordinal=0)
    ids = [sample for sample, _ in picks]
    assert len(ids) == len(set(ids)) == 3


def test_claimed_are_skipped():
    candidates = _candidates({"A": 0.9, "B": 0.8})
    sample, kind = next_pick(candidates, {"A": KIND_RISK}, quota=2, spot_reserve=0, seed=1, ordinal=0)
    assert sample == "B"
