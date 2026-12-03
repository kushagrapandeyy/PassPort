"""Local project configuration; no network access or credentials at import time."""

from pathlib import Path
from typing import Annotated, Literal

import yaml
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
        if self.client_label is None:
            raise ValueError("Set client_label in passport.yaml with your name and contact email.")
        return self.client_label


def load_config(project: Path) -> ProjectConfig:
    return ProjectConfig.model_validate(yaml.safe_load((project / "passport.yaml").read_text()))
