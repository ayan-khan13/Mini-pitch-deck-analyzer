"""Final export schema shared by disk storage, downloads and offline samples."""
from typing import Literal
from pydantic import Field, model_validator
from .schema import Evidence, FactModel, FieldsModel, FlagModel, Record, SectionModel


class PublishedEvidence(Evidence):
    verification: Literal["matched","unverified"]


class PublishedFact(FactModel[PublishedEvidence]):
    pass


class PublishedSection(SectionModel[PublishedFact]):
    source_slides: list[int]


class PublishedFields(FieldsModel[PublishedSection]):
    problem: PublishedSection
    solution: PublishedSection
    market_size: PublishedSection
    business_model: PublishedSection
    traction: PublishedSection
    team: PublishedSection
    ask: PublishedSection


class Metadata(Record):
    startup_name: str
    filename: str
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    total_slides: int = Field(ge=1)
    source_url: str | None
    model: Literal["gpt-6-luna"]
    prompt_hashes: dict[str,str]


class Score(Record):
    score: int = Field(ge=0,le=10)
    evidence: str = Field(min_length=1)
    breakdown: dict[str,int]
    citations: list[PublishedEvidence]
    source_slides: list[int]
    missing: str


class Scores(Record):
    team: Score
    market: Score
    traction: Score
    clarity: Score


class PublishedFlag(FlagModel[PublishedEvidence]):
    source_slides: list[int]


class Validation(Record):
    unverified_facts: list[list[str]]


class Request(Record):
    model: str
    stage: str
    reserved: int
    status: str
    seconds: float
    usage_unknown: bool
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    reasoning_tokens: int | None = None
    estimated_usd: float | None = None


class Metrics(Record):
    requests: list[Request]
    seconds: float


class Result(Record):
    schema_version: Literal["1.0"]
    deck_metadata: Metadata
    extracted_fields: PublishedFields
    scores: Scores
    overall_score: float
    flags: list[PublishedFlag]
    validation_summary: Validation
    processing_metrics: Metrics
    limitations: list[str]

    @model_validator(mode="after")
    def check_totals_and_pages(self):
        groups = [s.source_slides for _,s in self.extracted_fields]
        groups.extend(f.source_slides for f in self.flags)
        for _,s in self.scores:
            groups.append(s.source_slides)
            if sum(s.breakdown.values())!=s.score:
                raise ValueError("Category total differs from rubric breakdown")
        if any(not 1<=n<=self.deck_metadata.total_slides for group in groups for n in group):
            raise ValueError("Source page is outside PDF")
        if sum(s.score for _,s in self.scores)/4!=self.overall_score:
            raise ValueError("Incorrect overall score")
        return self


def finalize(result, slides, validator):
    groups = [f["evidence"] for s in result["extracted_fields"].values() for f in s["value"] or []]
    groups.extend(f["evidence"] for f in result["flags"])
    groups.extend(s["citations"] for s in result["scores"].values())
    for refs in groups:
        for ref in refs:
            citation = Evidence(**{k:ref[k] for k in Evidence.model_fields})
            ref["verification"]="matched" if validator(citation,slides) else "unverified"
    return Result.model_validate(result).model_dump(mode="json")

