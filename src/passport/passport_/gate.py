"""The single provenance gate rule set from architecture section 6.3."""

from dataclasses import dataclass
from pathlib import Path

import yaml
from pydantic import ValidationError

from passport.passport_.schema import Passport


@dataclass(frozen=True)
class Finding:
    code: str
    message: str


def gate(passport: Passport) -> list[Finding]:
    findings: list[Finding] = []
    declaration = passport.declaration
    review = passport.review
    if declaration.declared_by is None or declaration.declared_at is None:
        findings.append(
            Finding("declaration_required", "A named, timestamped declaration is required.")
        )
    requires_review = (
        not passport.source.public
        or passport.source.access in {"scrape", "vendor", "other"}
        or passport.risk_flags.mnpi_risk != "none_declared"
        or passport.source.personal_data
        or passport.source.license is None
        or passport.source.terms_url is None
    )
    if (review.reviewer is None) != (review.reviewed_at is None):
        findings.append(
            Finding("incomplete_review", "Reviewer and reviewed_at must be set together.")
        )
    if requires_review and (review.reviewer is None or review.reviewed_at is None):
        findings.append(Finding("review_required", "This source requires a separate reviewer."))
    if review.reviewer is not None:
        if (
            declaration.declared_by is not None
            and review.reviewer.casefold() == declaration.declared_by.casefold()
        ):
            findings.append(Finding("separate_reviewer", "Reviewer must differ from declarant."))
        if (
            review.reviewed_at is not None
            and declaration.declared_at is not None
            and review.reviewed_at < declaration.declared_at
        ):
            findings.append(Finding("review_order", "Review cannot precede declaration."))
    if passport.source.access == "scrape":
        if not passport.collection.user_agent_declared:
            findings.append(
                Finding("user_agent_required", "Scraping requires a declared User-Agent.")
            )
        if not passport.collection.rate_limit_respected:
            findings.append(
                Finding("rate_limit_required", "Scraping requires rate-limit attestation.")
            )
    return findings


def check_file(path: Path) -> list[Finding]:
    try:
        passport = Passport.model_validate(yaml.safe_load(path.read_text()))
    except (OSError, UnicodeError, yaml.YAMLError, ValidationError) as exc:
        return [Finding("invalid_passport", str(exc))]
    return gate(passport)
