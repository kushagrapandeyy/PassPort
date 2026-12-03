import yaml
from typer.testing import CliRunner

from passport import __version__
from passport.cli import app
from passport.store.duck import open_store

runner = CliRunner()


def test_version_and_help():
    assert __version__ in runner.invoke(app, ["--version"]).output
    assert runner.invoke(app, ["--help"]).exit_code == 0


def test_init_blocks_unsigned_and_preserves_edits(tmp_path):
    assert runner.invoke(app, ["init", str(tmp_path)]).exit_code == 0
    database = tmp_path / ".passport/passport.duckdb"
    assert database.is_file()
    connection = open_store(database)
    tables = {row[0] for row in connection.execute("SHOW TABLES").fetchall()}
    connection.close()
    assert {
        "content_blob",
        "fetch_event",
        "passport",
        "series",
        "observation",
        "derivation_input",
        "run",
        "schema_version",
    } <= tables
    config = tmp_path / "passport.yaml"
    config.write_text(config.read_text() + "# preserved edit\n")
    passport_file = tmp_path / "passports/wikimedia.yaml"
    passport_file.write_text(passport_file.read_text() + "# preserved passport\n")
    assert runner.invoke(app, ["init", str(tmp_path)]).exit_code == 0
    assert "# preserved edit" in config.read_text()
    assert "# preserved passport" in passport_file.read_text()
    result = runner.invoke(app, ["check", "--project", str(tmp_path)])
    assert result.exit_code == 1
    assert "declaration_required" in result.output
    assert "review_required" in result.output


def test_declared_project_passes_provenance_only(tmp_path, declared_passport):
    runner.invoke(app, ["init", str(tmp_path)])
    (tmp_path / "passports/edgar.yaml").unlink()
    (tmp_path / "passports/wikimedia.yaml").write_text(yaml.safe_dump(declared_passport))
    result = runner.invoke(app, ["check", "--project", str(tmp_path)])
    assert result.exit_code == 0
    assert "not yet available" in result.output


def test_missing_project_or_passports_blocks(tmp_path):
    assert runner.invoke(app, ["check", "--project", str(tmp_path)]).exit_code == 1
    runner.invoke(app, ["init", str(tmp_path)])
    for path in (tmp_path / "passports").glob("*.yaml"):
        path.unlink()
    result = runner.invoke(app, ["check", "--project", str(tmp_path)])
    assert result.exit_code == 1
    assert "no passports" in result.output


def test_custom_storage_path(tmp_path):
    (tmp_path / "passport.yaml").write_text("data_dir: custom-data\n")
    assert runner.invoke(app, ["init", str(tmp_path)]).exit_code == 0
    assert (tmp_path / "custom-data/passport.duckdb").is_file()


def test_broken_config_blocks_init(tmp_path):
    (tmp_path / "passport.yaml").write_text("data_dir: ''\n")
    assert runner.invoke(app, ["init", str(tmp_path)]).exit_code == 1
    assert not (tmp_path / ".passport").exists()
