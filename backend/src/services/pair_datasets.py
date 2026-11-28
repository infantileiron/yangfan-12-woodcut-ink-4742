from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from src.business.pairs import coverage
from src.business.profile import PROFILE
from src.config.settings import Session
from src.models.claim import PairDataset
from src.schemas.resources import pair_dataset_view
from src.services.audit import record
from src.utils.csv_data import digest, parse_csv


def require(db, pair_dataset_id):
    item = db.get(PairDataset, pair_dataset_id)
    if item is None:
        raise HTTPException(404, "成对读数版本不存在。")
    return item


def list_pairs():
    with Session() as db:
        items = db.scalars(select(PairDataset).order_by(PairDataset.created_at.desc(), PairDataset.id.desc()))
        return [pair_dataset_view(item, coverage(item.rows)) for item in items]


def save_in(db, name, rows, author, audit=True):
    checksum = digest(rows)
    existing = db.scalar(select(PairDataset).where(PairDataset.checksum == checksum))
    if existing is not None:
        return existing, False
    item = PairDataset(name=name, checksum=checksum, rows=rows, author=author)
    try:
        with db.begin_nested():
            db.add(item)
            db.flush()
    except IntegrityError:
        existing = db.scalar(select(PairDataset).where(PairDataset.checksum == checksum).with_for_update())
        if existing is None:
            raise
        return existing, False
    if audit:
        record(db, author, "pair_dataset_imported", item.id)
    return item, True


def ingest(name, contents, author):
    try:
        rows = parse_csv(contents, PROFILE["pair_columns"])
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    with Session.begin() as db:
        item, created = save_in(db, name, rows, author)
        return {**pair_dataset_view(item, coverage(item.rows)), "created": created}
