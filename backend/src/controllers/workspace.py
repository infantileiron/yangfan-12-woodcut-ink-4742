from fastapi import Response

from src.business.pairs import coverage
from src.business.profile import PROFILE
from src.config.settings import Session
from src.schemas.resources import dataset_view, pair_dataset_view, review_view, run_view
from src.services import claim_sessions, datasets, pair_datasets, reviews, runs
from src.utils.csv_data import render_csv


def dataset_details(dataset_id):
    with Session() as db:
        return dataset_view(datasets.require(db, dataset_id), include_rows=True)


def dataset_csv(dataset_id):
    with Session() as db:
        dataset = datasets.require(db, dataset_id)
        contents = render_csv(dataset.rows, [field["key"] for field in PROFILE["columns"]])
        return Response(contents, media_type="text/csv", headers={
            "Content-Disposition": f'attachment; filename="{dataset_id}-input.csv"',
        })


def run_details(run_id):
    with Session() as db:
        result = run_view(runs.require(db, run_id), include_result=True)
        review = reviews.lookup(db, run_id)
        result["review"] = review_view(review) if review else None
        return result


# ---- 历史成对读数 ----
def pair_details(pair_dataset_id):
    with Session() as db:
        item = pair_datasets.require(db, pair_dataset_id)
        return {**pair_dataset_view(item, coverage(item.rows)), "rows": item.rows}


def pair_csv(pair_dataset_id):
    with Session() as db:
        item = pair_datasets.require(db, pair_dataset_id)
        contents = render_csv(item.rows, [field["key"] for field in PROFILE["pair_columns"]])
        return Response(contents, media_type="text/csv", headers={
            "Content-Disposition": f'attachment; filename="{pair_dataset_id}-pairs.csv"',
        })


# ---- 复测领样交接单 ----
def claim_handoff(session_id):
    with Session() as db:
        session, rows = claim_sessions.handoff_rows(db, session_id)
        keys = [field["key"] for field in PROFILE["claim_columns"]]
        contents = render_csv(rows, keys, protect=True)
        return Response(
            "﻿" + contents,
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{session_id}-claims.csv"'},
        )
