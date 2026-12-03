"""Declarations are evidence supplied by people, never inferred by a connector."""

from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, HttpUrl, StrictBool

from passport.config import NonBlank


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Source(Contract):
    id: NonBlank
    name: NonBlank
    url: HttpUrl
    access: Literal["public_api", "file_download", "scrape", "vendor", "other"]
    public: StrictBool
    license: NonBlank | None
    terms_url: HttpUrl | None
    personal_data: StrictBool


class Collection(Contract):
    method: NonBlank
    user_agent_declared: StrictBool
    rate_limit_respected: StrictBool
    code_version: NonBlank


class Timing(Contract):
    period_granularity: Literal["daily", "quarterly", "annual", "snapshot"]
    timing_policy: NonBlank
    verified_history: StrictBool


class Transformation(Contract):
    step: NonBlank


class Risks(Contract):
    mnpi_risk: Literal["none_declared", "unknown", "flagged"] = "unknown"
    scraping_risk: Literal["none_declared", "unknown", "flagged"] = "unknown"


class Declaration(Contract):
    declared_by: NonBlank | None = None
    declared_at: AwareDatetime | None = None


class Review(Contract):
    reviewer: NonBlank | None = None
    reviewed_at: AwareDatetime | None = None
    notes: str = ""


class Passport(Contract):
    passport_version: Literal[1]
    source: Source
    collection: Collection
    timing: Timing
    transformations: list[Transformation]
    risk_flags: Risks
    declaration: Declaration
    review: Review
