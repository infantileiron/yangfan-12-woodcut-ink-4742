from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, StringConstraints
from typing import Annotated

from src.constants.workflow import Decision

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(Request):
    email: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    password: Annotated[str, StringConstraints(min_length=1, max_length=200)]


class Import(Request):
    name: Name
    csv: Annotated[str, StringConstraints(min_length=1, max_length=1_000_000)]


class RunRequest(Request):
    dataset_id: Annotated[str, StringConstraints(min_length=36, max_length=36)]
    label: Name
    parameter: FiniteFloat


class ReviewRequest(Request):
    decision: Decision
    samples: Annotated[list[Annotated[str, StringConstraints(min_length=1, max_length=120)]], Field(max_length=500)]
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=1000)]


class PairImport(Request):
    name: Name
    csv: Annotated[str, StringConstraints(min_length=1, max_length=1_000_000)]


class ClaimSessionRequest(Request):
    pair_dataset_id: Annotated[str, StringConstraints(min_length=36, max_length=36)] | None = None
    quota: Annotated[int, Field(ge=1, le=200)] | None = None
    spot_reserve: Annotated[int, Field(ge=0, le=200)] | None = None
    simulations: Annotated[int, Field(ge=20, le=1000)] | None = None
    seed: Annotated[int, Field(ge=0, le=2_147_483_647)] | None = None


class ClaimRequest(Request):
    count: Annotated[int, Field(ge=1, le=100)] = 1


class RemeasureRequest(Request):
    sample_id: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    density: Annotated[FiniteFloat, Field(ge=0.1, le=3)]
    ink_mass: Annotated[FiniteFloat, Field(ge=50, le=3000)]
