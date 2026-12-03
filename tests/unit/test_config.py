import pytest

from passport.config import ProjectConfig


def test_paths_resolve_relative_to_project(tmp_path):
    assert ProjectConfig().storage_dir(tmp_path) == tmp_path / ".passport"
    assert ProjectConfig(data_dir="custom").storage_dir(tmp_path) == tmp_path / "custom"


def test_identity_required_before_fetching(monkeypatch):
    monkeypatch.delenv("PASSPORT_USER_AGENT", raising=False)
    with pytest.raises(ValueError, match="contact email"):
        ProjectConfig().require_client_label()
    label = "Passport/0.1 (Analyst, analyst@example.org)"
    assert ProjectConfig(client_label=label).require_client_label() == label
