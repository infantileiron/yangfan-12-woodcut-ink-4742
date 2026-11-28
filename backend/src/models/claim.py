from datetime import datetime

from sqlalchemy import JSON, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base, new_id, utcnow


class PairDataset(Base):
    """同纸种历史原测 / 复测成对读数版本。"""

    __tablename__ = "pair_datasets"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    checksum: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    rows: Mapped[list] = mapped_column(JSON)
    author: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class ClaimSession(Base):
    """一次当班的复测领样名额。"""

    __tablename__ = "claim_sessions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id"), index=True)
    pair_dataset_id: Mapped[str | None] = mapped_column(ForeignKey("pair_datasets.id"), nullable=True)
    effective_dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.id"))
    quota: Mapped[int] = mapped_column(Integer)
    spot_reserve: Mapped[int] = mapped_column(Integer)
    claimed_count: Mapped[int] = mapped_column(Integer, default=0)
    seed: Mapped[int] = mapped_column(Integer, default=0)
    simulations: Mapped[int] = mapped_column(Integer, default=160)
    risk_snapshot: Mapped[dict] = mapped_column(JSON)
    drift_snapshot: Mapped[list] = mapped_column(JSON)
    revision: Mapped[int] = mapped_column(Integer, default=0)
    actor: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Claim(Base):
    __tablename__ = "claims"
    __table_args__ = (UniqueConstraint("session_id", "sample_id", name="one_claim_per_sample"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(ForeignKey("claim_sessions.id"), index=True)
    sample_id: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(12))
    actor: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Remeasure(Base):
    """晚到的复测记录，替代原测读数重算批次。"""

    __tablename__ = "remeasures"
    __table_args__ = (UniqueConstraint("session_id", "sample_id", name="one_remeasure_per_sample"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(ForeignKey("claim_sessions.id"), index=True)
    sample_id: Mapped[str] = mapped_column(String(120))
    density: Mapped[float]
    ink_mass: Mapped[float]
    actor: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
