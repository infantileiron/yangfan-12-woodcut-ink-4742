from fastapi import APIRouter, Depends

from src.controllers import workspace
from src.routes.dependencies import analyst, current_account, staff
from src.schemas.requests import (
    ClaimRequest,
    ClaimSessionRequest,
    PairImport,
    RemeasureRequest,
)
from src.services import claim_sessions, pair_datasets

router = APIRouter(dependencies=[Depends(current_account)])


# ---- 历史成对读数 ----
@router.get("/pairs")
def list_pairs():
    return pair_datasets.list_pairs()


@router.post("/pairs", status_code=201)
def import_pairs(body: PairImport, account=Depends(analyst)):
    return pair_datasets.ingest(body.name, body.csv, account.email)


router.add_api_route("/pairs/{pair_dataset_id}", workspace.pair_details, methods=["GET"])
router.add_api_route("/pairs/{pair_dataset_id}/csv", workspace.pair_csv, methods=["GET"])


# ---- 复测领样会话 ----
@router.post("/runs/{run_id}/claims", status_code=201)
def open_claims(run_id: str, body: ClaimSessionRequest, account=Depends(staff)):
    return claim_sessions.create(run_id, body, account.email)


router.add_api_route("/claims/{session_id}", claim_sessions.details, methods=["GET"])
router.add_api_route("/claims/{session_id}/handoff.csv", workspace.claim_handoff, methods=["GET"])


@router.post("/claims/{session_id}/claim", status_code=201)
def submit_claim(session_id: str, body: ClaimRequest, account=Depends(staff)):
    return claim_sessions.claim(session_id, body, account.email)


@router.post("/claims/{session_id}/remeasure", status_code=201)
def submit_remeasure(session_id: str, body: RemeasureRequest, account=Depends(staff)):
    return claim_sessions.remeasure(session_id, body, account.email)
