"""端到端：开领样会话、并发领样、晚到复测重算与交接单标注。"""
import threading

from fastapi.testclient import TestClient

from tests.conftest import app_for_test, auth, make_run, token


def _open(client, run_id, pair_id=None, **kwargs):
    body = {"simulations": 40, "seed": 42}
    if pair_id:
        body["pair_dataset_id"] = pair_id
    body.update(kwargs)
    response = client.post(f"/api/runs/{run_id}/claims", headers=auth(client, "reviewer@demo.local"), json=body)
    assert response.status_code == 201, response.text
    return response.json()


def test_open_claim_session_reports_quota(seeded, client):
    run_id = make_run(client, seeded)
    session = _open(client, run_id, seeded["pair_dataset_id"], quota=6, spot_reserve=2)
    assert session["quota"] == 6
    assert session["spot_reserve"] == 2
    assert session["risk_reserve"] == 4
    assert session["remaining"] == 6
    assert session["candidates"] and all("risk" in item for item in session["candidates"])


def test_risk_first_then_spot_then_quota_exhausted(seeded, client):
    run_id = make_run(client, seeded)
    session = _open(client, run_id, seeded["pair_dataset_id"], quota=6, spot_reserve=2)
    sid = session["id"]
    kinds = []
    for _ in range(6):
        response = client.post(f"/api/claims/{sid}/claim", headers=auth(client, "reviewer@demo.local"), json={"count": 1})
        assert response.status_code == 201, response.text
        kinds.append(response.json()["claims"][-1]["kind"])
    assert kinds.count("risk") == 4
    assert kinds.count("spot") == 2
    over = client.post(f"/api/claims/{sid}/claim", headers=auth(client, "reviewer@demo.local"), json={"count": 1})
    assert over.status_code == 409
    final = client.get(f"/api/claims/{sid}", headers=auth(client, "viewer@demo.local")).json()
    ids = [item["sample_id"] for item in final["claims"]]
    assert len(ids) == len(set(ids)) == 6


def test_concurrent_claims_never_exceed_quota(seeded, client):
    run_id = make_run(client, seeded)
    session = _open(client, run_id, seeded["pair_dataset_id"], quota=4, spot_reserve=0)
    sid = session["id"]
    barrier = threading.Barrier(2)
    results = []
    lock = threading.Lock()

    def submit():
        local = TestClient(app_for_test())
        barrier.wait()
        response = local.post(
            f"/api/claims/{sid}/claim", headers=auth(local, "reviewer@demo.local"), json={"count": 4},
        )
        with lock:
            results.append(response.status_code)

    threads = [threading.Thread(target=submit) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == [201, 409]
    final = client.get(f"/api/claims/{sid}", headers=auth(client, "reviewer@demo.local")).json()
    assert len(final["claims"]) == 4


def test_late_remeasure_replaces_original(seeded, client):
    run_id = make_run(client, seeded)
    session = _open(client, run_id, seeded["pair_dataset_id"], quota=3, spot_reserve=0)
    sid = session["id"]
    claimed = client.post(f"/api/claims/{sid}/claim", headers=auth(client, "reviewer@demo.local"), json={"count": 3}).json()
    target = claimed["claims"][0]["sample_id"]
    before = {batch["batch"]: batch["priority_pp"] for batch in claimed["drift_batches"]}
    response = client.post(
        f"/api/claims/{sid}/remeasure", headers=auth(client, "reviewer@demo.local"),
        json={"sample_id": target, "density": 2.2, "ink_mass": 1400},
    )
    assert response.status_code == 201, response.text
    after = {batch["batch"]: batch["priority_pp"] for batch in response.json()["drift_batches"]}
    assert response.json()["revision"] == 1
    assert before != after  # 复测替代原测后批次漂移随之重算
    # 已领样仍保留在会话里，交接单可继续交回。
    handoff = client.get(f"/api/claims/{sid}/handoff.csv", headers=auth(client, "viewer@demo.local"))
    assert handoff.status_code == 200
    assert target in handoff.text
    assert "是" in handoff.text


def test_duplicate_remeasure_and_unclaimed_rejected(seeded, client):
    run_id = make_run(client, seeded)
    session = _open(client, run_id, seeded["pair_dataset_id"], quota=3, spot_reserve=0)
    sid = session["id"]
    claimed = client.post(f"/api/claims/{sid}/claim", headers=auth(client, "reviewer@demo.local"), json={"count": 1}).json()
    target = claimed["claims"][0]["sample_id"]
    payload = {"sample_id": target, "density": 1.0, "ink_mass": 400}
    assert client.post(f"/api/claims/{sid}/remeasure", headers=auth(client, "reviewer@demo.local"), json=payload).status_code == 201
    assert client.post(f"/api/claims/{sid}/remeasure", headers=auth(client, "reviewer@demo.local"), json=payload).status_code == 409
    unclaimed = next(item["sample_id"] for item in claimed["candidates"] if not item["claimed"])
    other = {"sample_id": unclaimed, "density": 1.0, "ink_mass": 400}
    assert client.post(f"/api/claims/{sid}/remeasure", headers=auth(client, "reviewer@demo.local"), json=other).status_code == 422


def test_handoff_marks_selection_reason(seeded, client):
    run_id = make_run(client, seeded)
    session = _open(client, run_id, seeded["pair_dataset_id"], quota=4, spot_reserve=1)
    sid = session["id"]
    client.post(f"/api/claims/{sid}/claim", headers=auth(client, "reviewer@demo.local"), json={"count": 4})
    handoff = client.get(f"/api/claims/{sid}/handoff.csv", headers=auth(client, "viewer@demo.local"))
    assert handoff.status_code == 200
    text = handoff.text
    assert "按风险入选" in text and "随机抽中" in text


def test_paper_without_pairs_still_sampled(seeded, client):
    run_id = make_run(client, seeded)
    session = _open(client, run_id, quota=4, spot_reserve=2)  # 不传成对读数
    assert all(item["risk"] is None for item in session["candidates"])
    sid = session["id"]
    claimed = client.post(f"/api/claims/{sid}/claim", headers=auth(client, "reviewer@demo.local"), json={"count": 4}).json()
    assert len(claimed["claims"]) == 4
    assert all(item["kind"] == "spot" for item in claimed["claims"])


def test_role_guards(seeded, client):
    run_id = make_run(client, seeded)
    body = {"quota": 2, "spot_reserve": 0, "simulations": 40}
    assert client.post(f"/api/runs/{run_id}/claims", headers=auth(client, "viewer@demo.local"), json=body).status_code == 403
    session = _open(client, run_id, quota=2, spot_reserve=0)
    assert client.post(
        f"/api/claims/{session['id']}/claim", headers=auth(client, "viewer@demo.local"), json={"count": 1},
    ).status_code == 403


def test_mixed_pair_coverage_keeps_both_papers_sampled(seeded, client):
    """只有竹纸有成对读数时，棉纸仍能通过随机抽查被选中。"""
    from src.business.demo import demo_rows
    from src.business.pair_demo import pair_rows
    from src.utils.csv_data import render_csv
    from src.business.profile import PROFILE

    pairs = [row for row in pair_rows() if row["paper"] == "厚竹纸"]
    csv_text = render_csv(pairs, [column["key"] for column in PROFILE["pair_columns"]])
    imported = client.post(
        "/api/pairs", headers=auth(client, "analyst@demo.local"),
        json={"name": "仅竹纸成对读数", "csv": csv_text},
    )
    assert imported.status_code == 201, imported.text
    pair_id = imported.json()["id"]

    run_id = make_run(client, seeded)
    session = _open(client, run_id, pair_id, quota=6, spot_reserve=3)
    by_paper = {}
    for item in session["candidates"]:
        by_paper.setdefault(item["paper"], set()).add(item["risk"] is None)
    assert by_paper["厚竹纸"] == {False}
    assert by_paper["压光棉纸"] == {True}

    sid = session["id"]
    claimed = client.post(f"/api/claims/{sid}/claim", headers=auth(client, "reviewer@demo.local"), json={"count": 6}).json()
    papers = {item["paper"] for item in claimed["claims"]}
    assert "压光棉纸" in papers  # 无成对读数的纸种也分到了名额
    assert sum(1 for item in claimed["claims"] if item["kind"] == "spot") == 3


def test_remeasured_sample_not_reclaimable(seeded, client):
    run_id = make_run(client, seeded)
    session = _open(client, run_id, seeded["pair_dataset_id"], quota=2, spot_reserve=0)
    sid = session["id"]
    claimed = client.post(f"/api/claims/{sid}/claim", headers=auth(client, "reviewer@demo.local"), json={"count": 2}).json()
    ids = [item["sample_id"] for item in claimed["claims"]]
    client.post(
        f"/api/claims/{sid}/remeasure", headers=auth(client, "reviewer@demo.local"),
        json={"sample_id": ids[0], "density": 1.0, "ink_mass": 400},
    )
    # 名额已满，即便重新提交也拿不到已领 / 已复测的样张。
    again = client.post(f"/api/claims/{sid}/claim", headers=auth(client, "reviewer@demo.local"), json={"count": 1})
    assert again.status_code == 409
    final = client.get(f"/api/claims/{sid}", headers=auth(client, "viewer@demo.local")).json()
    assert [item["sample_id"] for item in final["claims"]] == ids


def test_existing_analysis_contract_unchanged(seeded, client):
    """新增领样功能不应改变既有分位定位单的验收口径。"""
    run_id = make_run(client, seeded)
    batches = client.get(f"/api/domain/proof-batch-drift/{run_id}", headers=auth(client, "analyst@demo.local"))
    assert batches.status_code == 200
    result = client.get(f"/api/runs/{run_id}", headers=auth(client, "analyst@demo.local")).json()["result"]
    rows = {row["sample_id"]: row for row in result["rows"]}
    assert rows["SL-Z01"]["density_percentile"] == 0
    assert rows["SL-Z01"]["decision"] == "复测墨层"
    assert 35 <= rows["SL-C01"]["density_percentile"] <= 70
    assert rows["SL-C01"]["decision"] == "常规抽检"


def test_pair_dataset_routes(seeded, client):
    listing = client.get("/api/pairs", headers=auth(client, "analyst@demo.local"))
    assert listing.status_code == 200
    pair_id = listing.json()[0]["id"]
    details = client.get(f"/api/pairs/{pair_id}", headers=auth(client, "analyst@demo.local"))
    assert details.status_code == 200
    assert details.json()["rows"]
    exported = client.get(f"/api/pairs/{pair_id}/csv", headers=auth(client, "analyst@demo.local"))
    assert exported.status_code == 200
    assert exported.text.lstrip("﻿").startswith("sample_id,paper,density,ink_mass")


def test_pair_import_dedupes(seeded, client):
    from src.business.pair_demo import pair_rows
    from src.business.profile import PROFILE
    from src.utils.csv_data import render_csv

    csv_text = render_csv(pair_rows(), [column["key"] for column in PROFILE["pair_columns"]])
    first = client.post("/api/pairs", headers=auth(client, "analyst@demo.local"),
                        json={"name": "重复导入", "csv": csv_text})
    second = client.post("/api/pairs", headers=auth(client, "analyst@demo.local"),
                         json={"name": "重复导入", "csv": csv_text})
    assert first.status_code == 201
    assert second.status_code == 201
    assert second.json()["created"] is False
    assert second.json()["id"] == first.json()["id"]


def test_claim_session_requires_succeeded_run(seeded, client):
    queued = client.post(
        "/api/runs", headers=auth(client, "analyst@demo.local"),
        json={"dataset_id": seeded["dataset_id"], "label": "未完成", "parameter": 0.1},
    )
    run_id = queued.json()["id"]
    response = client.post(f"/api/runs/{run_id}/claims", headers=auth(client, "reviewer@demo.local"),
                           json={"quota": 2, "spot_reserve": 0, "simulations": 40})
    assert response.status_code == 409
