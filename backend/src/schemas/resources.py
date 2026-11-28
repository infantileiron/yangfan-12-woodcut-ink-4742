from datetime import datetime, timezone

from src.business.claims import KIND_LABELS, KIND_RISK, risk_capacity


def utc(value: datetime | None):
    return value.replace(tzinfo=timezone.utc).isoformat() if value else None


def dataset_view(dataset, include_rows=False):
    item = {
        "id": dataset.id, "name": dataset.name, "count": len(dataset.rows),
        "checksum": dataset.checksum, "author": dataset.author, "created_at": utc(dataset.created_at),
    }
    if include_rows:
        item["rows"] = dataset.rows
    return item


def run_view(run, include_result=False):
    item = {
        "id": run.id, "dataset_id": run.dataset_id, "label": run.label, "parameter": run.parameter,
        "status": run.status, "error": run.error, "actor": run.actor,
        "created_at": utc(run.created_at), "started_at": utc(run.started_at),
        "finished_at": utc(run.finished_at),
    }
    if include_result:
        item["result"] = run.result
    return item


def review_view(review):
    return {
        "id": review.id, "run_id": review.run_id, "decision": review.decision,
        "samples": review.samples, "note": review.note, "reviewer": review.reviewer,
        "created_at": utc(review.created_at),
    }


def pair_dataset_view(dataset, coverage=None, include_rows=False):
    item = {
        "id": dataset.id, "name": dataset.name, "count": len(dataset.rows),
        "checksum": dataset.checksum, "author": dataset.author,
        "created_at": utc(dataset.created_at),
    }
    if coverage is not None:
        item["coverage"] = coverage
    if include_rows:
        item["rows"] = dataset.rows
    return item


def claim_session_view(session, claims, snapshot, drift):
    claimed = {item.sample_id for item in claims}
    remaining = max(0, session.quota - len(claims))
    risk_claimed = sum(1 for item in claims if item.kind == KIND_RISK)
    candidates = []
    for sample_id, entry in sorted(
        snapshot.items(), key=lambda pair: (pair[1]["paper"], pair[1]["batch"], pair[0])
    ):
        candidates.append({
            "sample_id": sample_id,
            "paper": entry["paper"],
            "batch": entry["batch"],
            "extremeness": entry["extremeness"],
            "risk": entry["risk"],
            "batch_decision": entry["base_decision"],
            "base_shift_pp": entry["base_shift_pp"],
            "claimed": sample_id in claimed,
        })
    return {
        "id": session.id,
        "run_id": session.run_id,
        "pair_dataset_id": session.pair_dataset_id,
        "quota": session.quota,
        "spot_reserve": session.spot_reserve,
        "risk_reserve": risk_capacity(session.quota, session.spot_reserve),
        "remaining": remaining,
        "risk_claimed": risk_claimed,
        "seed": session.seed,
        "simulations": session.simulations,
        "revision": session.revision,
        "actor": session.actor,
        "created_at": utc(session.created_at),
        "claims": [
            {
                "sample_id": item.sample_id, "kind": item.kind,
                "selection": KIND_LABELS[item.kind], "actor": item.actor,
                "paper": snapshot.get(item.sample_id, {}).get("paper", ""),
                "batch": snapshot.get(item.sample_id, {}).get("batch", ""),
                "created_at": utc(item.created_at),
            }
            for item in claims
        ],
        "candidates": candidates,
        "drift_batches": drift,
    }


def audit_view(event):
    return {"actor": event.actor, "action": event.action, "subject": event.subject, "created_at": utc(event.created_at)}
