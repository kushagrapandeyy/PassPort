from importlib.resources import files

import pytest
import yaml


@pytest.fixture
def declared_passport():
    data = yaml.safe_load(files("passport.templates").joinpath("wikimedia.yaml").read_text())
    data["declaration"] = {"declared_by": "Analyst", "declared_at": "2026-11-30T12:00:00Z"}
    data["risk_flags"]["mnpi_risk"] = "none_declared"
    return data
