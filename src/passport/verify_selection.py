"""Proof-qualified selection for an exact SEC fiscal key in a declared local archive."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any

POLICY = "qualified_primary_cell_v1"


class ProofState(StrEnum):
    QUALIFIED = "QUALIFIED"
    EXCLUDED = "EXCLUDED"
    UNRESOLVED = "UNRESOLVED"


@dataclass(frozen=True)
class Candidate:
    accession: str
    usable: datetime | None
    accepted: datetime | None
    state: ProofState
    reason: str
    reference: dict[str, Any] | None = None

    def trace(self) -> dict[str, str | None]:
        return {
            "accession": self.accession,
            "usable_from": self.usable.isoformat() if self.usable else None,
            "accepted_at": self.accepted.isoformat() if self.accepted else None,
            "status": self.state.value,
            "reason_code": self.reason,
        }


@dataclass(frozen=True)
class SelectionResult:
    state: str
    reason: str
    reference: dict[str, Any] | None = None
    unresolved_accessions: tuple[str, ...] = ()


def select(candidates: list[Candidate], *, complete: bool) -> SelectionResult:
    if not complete:
        return SelectionResult("unresolved", "REVIEW_EVIDENCE")
    possible = [c for c in candidates if c.state != ProofState.EXCLUDED]
    if not possible:
        return SelectionResult("no_winner", "MISSING_REFERENCE")
    if any(c.usable is None for c in possible):
        return SelectionResult(
            "unresolved",
            "REVIEW_EVIDENCE",
            unresolved_accessions=tuple(c.accession for c in possible if c.usable is None),
        )
    newest = max(c.usable for c in possible if c.usable is not None)
    front = [c for c in possible if c.usable == newest]
    if all(c.reason == "REVIEW_DERIVED" for c in front):
        return SelectionResult("unresolved", "REVIEW_DERIVED")
    if any(c.accepted is None for c in front):
        return SelectionResult("unresolved", "REVIEW_EVIDENCE")
    accepted = max(c.accepted for c in front if c.accepted is not None)
    front = [c for c in front if c.accepted == accepted]
    if any(c.state == ProofState.UNRESOLVED for c in front):
        reason = (
            "REVIEW_AMBIGUOUS"
            if all(c.reason == "REVIEW_AMBIGUOUS" for c in front)
            else "REVIEW_EVIDENCE"
        )
        return SelectionResult(
            "unresolved",
            reason,
            unresolved_accessions=tuple(
                c.accession for c in front if c.state == ProofState.UNRESOLVED
            ),
        )
    if len(front) != 1:
        return SelectionResult("unresolved", "REVIEW_AMBIGUOUS")
    return SelectionResult("exact", "PROVEN_PRIMARY_CELL", front[0].reference)
