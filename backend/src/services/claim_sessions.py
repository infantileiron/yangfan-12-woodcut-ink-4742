"""复测领样会话：名额分配、并发领样、晚到复测重算。

一次会话绑定一张分位定位单（run），把该 run 的待查样张作为候选池。
领样一律在会话行锁内完成：两名领印员同时提交时按到达顺序串行分配，
同一样张只领一次，累计领样数不超过名额。名额中的一部分保留给随机
抽查，保证没有成对读数的纸面也有被抽中的机会。

晚到的复测记录替代原测读数重算批次与风险，剩余名额随即按新风险分配；
已领样张的通知与交回不受影响。
"""
from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from src.business import claims as risk
from src.business.claims import KIND_LABELS
from src.business.profile import PROFILE
from src.config.settings import Session
from src.constants.workflow import Stage
from src.models.claim import Claim, ClaimSession, PairDataset, Remeasure
from src.schemas.resources import claim_session_view
from src.services import datasets, runs as run_service
from src.services.audit import record

RETRIES = 3


def _run_rows(db, run_id):
    run = run_service.require(db, run_id)
    if run.status != Stage.SUCCEEDED.value or run.result is None:
        raise HTTPException(409, "计算完成后才能领样。")
    return run, datasets.require(db, run.dataset_id).rows


def _pair_rows(db, pair_dataset_id):
    if pair_dataset_id is None:
        return []
    item = db.get(PairDataset, pair_dataset_id)
    if item is None:
        raise HTTPException(404, "成对读数版本不存在。")
    return item.rows


def effective_rows(rows, remeasures):
    """用复测记录替代原测读数，返回新行列表（不改动原数据版本）。"""
    if not remeasures:
        return rows
    replaced = {
        item.sample_id: {"density": item.density, "ink_mass": item.ink_mass} for item in remeasures
    }
    effective = []
    for row in rows:
        override = replaced.get(row["sample_id"])
        effective.append({**row, **override} if override else row)
    return effective


def _recompute(db, session):
    rows = datasets.require(db, session.effective_dataset_id).rows
    effective = effective_rows(rows, remeasures_of(db, session.id))
    pair_rows = _pair_rows(db, session.pair_dataset_id)
    session.risk_snapshot = risk.estimate_risks(
        effective, pair_rows, simulations=session.simulations, seed=session.seed
    )
    session.drift_snapshot = risk.batch_drift(effective)


def create(run_id, body, actor):
    control = PROFILE["claim_parameter"]
    quota = body.quota if body.quota is not None else control["default_quota"]
    spot = body.spot_reserve if body.spot_reserve is not None else control["default_spot_reserve"]
    simulations = body.simulations if body.simulations is not None else control["risk_simulations"]
    if not 1 <= quota <= control["max_quota"]:
        raise HTTPException(422, "领样名额超出允许范围。")
    if not 0 <= spot <= quota:
        raise HTTPException(422, "抽查名额应介于 0 与领样名额之间。")
    if not control["min_simulations"] <= simulations <= control["max_simulations"]:
        raise HTTPException(422, "模拟次数超出允许范围。")
    with Session.begin() as db:
        run, rows = _run_rows(db, run_id)
        pair_rows = _pair_rows(db, body.pair_dataset_id)
        session = ClaimSession(
            run_id=run_id, pair_dataset_id=body.pair_dataset_id, effective_dataset_id=run.dataset_id,
            quota=quota, spot_reserve=spot, claimed_count=0, seed=body.seed or 0,
            simulations=simulations, actor=actor,
            risk_snapshot=risk.estimate_risks(rows, pair_rows, simulations=simulations, seed=body.seed or 0),
            drift_snapshot=risk.batch_drift(rows),
        )
        db.add(session)
        db.flush()
        record(db, actor, "claim_session_opened", session.id)
        return claim_session_view(session, [], session.risk_snapshot, session.drift_snapshot)


def get(db, session_id):
    session = db.get(ClaimSession, session_id)
    if session is None:
        raise HTTPException(404, "领样会话不存在。")
    return session


def claims_of(db, session_id):
    return db.scalars(
        select(Claim).where(Claim.session_id == session_id).order_by(Claim.created_at, Claim.id)
    ).all()


def remeasures_of(db, session_id):
    return db.scalars(
        select(Remeasure).where(Remeasure.session_id == session_id).order_by(Remeasure.created_at, Remeasure.id)
    ).all()


def _claim_locked(db, session_id):
    session = db.scalar(select(ClaimSession).where(ClaimSession.id == session_id).with_for_update())
    if session is None:
        raise HTTPException(404, "领样会话不存在。")
    return session


def claim(session_id, body, actor):
    last = None
    for _ in range(RETRIES):
        try:
            return _claim_once(session_id, body, actor)
        except IntegrityError:
            last = "这些样张刚被同班同事领走，请重试。"
        except _Conflict:
            last = "领样名额刚被同班同事占用，请重试。"
    raise HTTPException(409, last or "领样冲突，请重试。")


class _Conflict(Exception):
    pass


def _claim_once(session_id, body, actor):
    with Session.begin() as db:
        session = _claim_locked(db, session_id)
        existing = claims_of(db, session_id)
        observed = session.claimed_count
        claimed_kinds = {item.sample_id: item.kind for item in existing}
        candidates = list(session.risk_snapshot.values())
        picks = risk.plan_picks(
            candidates, claimed_kinds, session.quota, session.spot_reserve,
            body.count, session.seed, session.revision * 1000 + observed,
        )
        if not picks:
            raise HTTPException(409, "本班名额已满或没有未领样张。")
        # 原子占用名额：只有计数仍是刚才读到的值、且加上本次不超额时才成功。
        # 不支持行锁的后端（如 SQLite）或极端并发下，后到者的条件更新失败并整体
        # 回滚，由外层重试重读会话后再分配，保证不超额、不重复。
        bumped = db.execute(
            update(ClaimSession)
            .where(
                ClaimSession.id == session.id,
                ClaimSession.claimed_count == observed,
                ClaimSession.claimed_count + len(picks) <= ClaimSession.quota,
            )
            .values(claimed_count=ClaimSession.claimed_count + len(picks))
        )
        if bumped.rowcount != 1:
            raise _Conflict()
        for sample_id, kind in picks:
            db.add(Claim(session_id=session.id, sample_id=sample_id, kind=kind, actor=actor))
        record(db, actor, "claim_submitted", session.id)
        db.flush()
        return claim_session_view(session, claims_of(db, session_id), session.risk_snapshot, session.drift_snapshot)


def remeasure(session_id, body, actor):
    with Session.begin() as db:
        session = _claim_locked(db, session_id)
        claims = claims_of(db, session_id)
        if body.sample_id not in {item.sample_id for item in claims}:
            raise HTTPException(422, "只有本班已领样的样张可以录入复测。")
        if body.sample_id in {item.sample_id for item in remeasures_of(db, session_id)}:
            raise HTTPException(409, "该样张的复测记录已录入。")
        db.add(Remeasure(
            session_id=session.id, sample_id=body.sample_id,
            density=body.density, ink_mass=body.ink_mass, actor=actor,
        ))
        db.flush()
        _recompute(db, session)
        session.revision += 1
        record(db, actor, "remeasure_recorded", session.id)
        return claim_session_view(session, claims, session.risk_snapshot, session.drift_snapshot)


def details(session_id):
    with Session() as db:
        session = get(db, session_id)
        return claim_session_view(session, claims_of(db, session_id), session.risk_snapshot, session.drift_snapshot)


def handoff_rows(db, session_id):
    session = get(db, session_id)
    claims = claims_of(db, session_id)
    measured = {item.sample_id: item for item in remeasures_of(db, session_id)}
    rows = []
    for item in claims:
        entry = session.risk_snapshot.get(item.sample_id, {})
        record_ = measured.get(item.sample_id)
        rows.append({
            "sample_id": item.sample_id,
            "paper": entry.get("paper", ""),
            "batch": entry.get("batch", ""),
            "selection": KIND_LABELS[item.kind],
            "risk": "" if entry.get("risk") is None else f"{entry['risk']:.4f}",
            "batch_decision": entry.get("base_decision", ""),
            "claimed_by": item.actor,
            "remeasured": "是" if record_ else "否",
            "remeasure_density": "" if record_ is None else record_.density,
            "remeasure_ink_mass": "" if record_ is None else record_.ink_mass,
            "claimed_at": item.created_at.isoformat(sep=" ", timespec="seconds"),
        })
    return session, rows
