"""Local project configuration; no network access or credentials at import time."""

import os
from pathlib import Path
from typing import Annotated, Literal

import yaml
from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, StringConstraints

NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class ProjectConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    config_version: Literal[1] = 1
    data_dir: NonBlank = ".passport"
    client_label: NonBlank | None = None

    def storage_dir(self, project: Path) -> Path:
        return (project / self.data_dir).resolve()

    def require_client_label(self) -> str:
        """Connectors must call this before making an external request."""
        label = os.environ.get("PASSPORT_USER_AGENT") or self.client_label
        if not label:
            raise ValueError(
                "Set PASSPORT_USER_AGENT or client_label in passport.yaml with a contact email."
            )
        return label


def load_config(project: Path) -> ProjectConfig:
    config = ProjectConfig.model_validate(yaml.safe_load((project / "passport.yaml").read_text()))
    contact = dotenv_values(project / ".env.local", interpolate=False).get("PASSPORT_USER_AGENT")
    if contact:
        config.client_label = contact
    return config
