"""复测领样测试的公共夹具。

使用进程内 SQLite 与 FastAPI TestClient。测试不依赖 MySQL、Redis 或 Compose，
后台任务通过直接调用 executor 的 claim/execute 完成。
"""
import os
import tempfile

os.environ.setdefault("DATABASE_URL", "sqlite:///" + tempfile.mktemp(suffix=".db"))
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/15")
os.environ.setdefault("JWT_SECRET", "test-secret-" + "x" * 40)
os.environ.setdefault("JWT_ISSUER", "test-issuer")
os.environ.setdefault("SEED_DEMO", "false")
os.environ.setdefault("ARTIFACTS_DIR", tempfile.mkdtemp())

import pytest
from fastapi.testclient import TestClient

from migrations.bootstrap import migrate
from scripts.seed_demo import seed
from src.config.settings import Session, engine
from src.models.claim import Claim, ClaimSession, PairDataset, Remeasure
from src.models.dataset import Dataset
from src.models.run import Run
from src.models.review import Review
from src.models.audit import Event
from src.models.account import Account

PASSWORD = "Yangfan-demo-2026"


@pytest.fixture(autouse=True)
def clean_db():
    from src.middlewares import throttle
    from src.models.base import Base
    throttle._attempts.clear()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)
    throttle._attempts.clear()


@pytest.fixture
def seeded():
    seed()
    with Session() as db:
        dataset = db.query(Dataset).first()
        pairs = db.query(PairDataset).first()
        return {"dataset_id": dataset.id, "pair_dataset_id": pairs.id}


@pytest.fixture
def client():
    return TestClient(app_for_test())


def app_for_test():
    from src.main import app
    return app


def token(client, email):
    response = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200, response.text
    return response.json()["token"]


def auth(client, email):
    return {"Authorization": f"Bearer {token(client, email)}"}


def make_run(client, seeded, parameter=0.1):
    from src.services.executor import claim as worker_claim, execute
    response = client.post(
        "/api/runs", headers=auth(client, "analyst@demo.local"),
        json={"dataset_id": seeded["dataset_id"], "label": "测试", "parameter": parameter},
    )
    assert response.status_code == 202, response.text
    run_id = response.json()["id"]
    execute(worker_claim())
    result = client.get(f"/api/runs/{run_id}", headers=auth(client, "analyst@demo.local"))
    assert result.json()["status"] == "succeeded", result.text
    return run_id
