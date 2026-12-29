from typing import Literal, Generic, TypeVar
from pydantic import BaseModel, ConfigDict, Field, model_validator


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Evidence(Record):
    slide: int = Field(ge=1)
    kind: Literal["native","ocr","visual"]
    excerpt: str = Field(min_length=1)


E = TypeVar("E", bound=Evidence)


class FactModel(Record, Generic[E]):
    value: str
    evidence: list[E] = Field(min_length=1)


class Fact(FactModel[Evidence]):
    pass


F = TypeVar("F", bound=FactModel)


class SectionModel(Record, Generic[F]):
    value: list[F] | None
    status: Literal["found","partial","uncertain","not_found"]

    @model_validator(mode="after")
    def presence(self):
        if self.status == "not_found" and self.value is not None:
            raise ValueError("Missing fields require null")
        if self.status in ("found","partial") and not self.value:
            raise ValueError("Present fields require facts")
        return self


class Section(SectionModel[Fact]):
    pass


S = TypeVar("S", bound=SectionModel)


class FieldsModel(Record, Generic[S]):
    problem: S
    solution: S
    market_size: S
    business_model: S
    traction: S
    team: S
    ask: S


class Fields(FieldsModel[Section]):
    pass


class FlagModel(Record, Generic[E]):
    claim: str
    severity: Literal["low","medium","high"]
    verification_status: Literal["unsupported","inconsistent","uncertain"]
    category: str
    evidence: list[E] = Field(min_length=1)
    reason: str
    recommendation: str


class Flag(FlagModel[Evidence]):
    pass


class Review(Record):
    extracted_fields: Fields
    flags: list[Flag]


class Grade(Record):
    points: list[int]
    evidence: str
    citations: list[Evidence]
    missing: str


class Grades(Record):
    team: Grade
    market: Grade
    traction: Grade
    clarity: Grade


class Observation(Record):
    slide: int
    observations: list[str]


class Vision(Record):
    slides: list[Observation]


class IndexedGrade(Record):
    points: list[int]
    evidence: str
    evidence_ids: list[int]
    missing: str


class IndexedGrades(Record):
    team: IndexedGrade
    market: IndexedGrade
    traction: IndexedGrade
    clarity: IndexedGrade
