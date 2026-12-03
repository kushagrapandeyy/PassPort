"""Connector boundary; implementations arrive in subsequent milestones."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from passport.config import ProjectConfig
from passport.passport_.schema import Passport


@dataclass(frozen=True)
class RawArtifact:
    source_id: str
    url: str
    body: bytes
    requested_at: datetime
    response_received_at: datetime
    http_status: int
    response_headers: dict[str, str]
    client_label: str


class Connector(Protocol):
    source_id: str

    def fetch(self, config: ProjectConfig) -> Iterator[RawArtifact]:
        """Yield responses for persistence before parsing, honoring source access policies."""
        ...

    def draft_passport(self) -> Passport:
        """Return an unsigned draft; never invent declarations or reviews."""
        ...
