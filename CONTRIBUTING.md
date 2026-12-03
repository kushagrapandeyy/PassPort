# Contributing

Use Python 3.11+ and install the development dependencies as described in the README.
Activate the virtual environment and run `bash scripts/check.sh` before submitting changes.
This runs Ruff lint/format checks, strict mypy, all offline pytest tests and a wheel/sdist build.

Keep source code in `src/passport` and tests in `tests/unit` or `tests/integration`.
Use timezone-aware timestamps. Keep period dates distinct from availability instants.
Preserve every vintage and record raw responses before parsing. Do not infer declarations,
reviews or historical retrieval evidence. Add schema migrations when storage changes;
never silently reinterpret an existing store.

Tests must run offline. Mark synthetic fixtures explicitly. Future recorded API fixtures
must include retrieval time, public URL and declared client label, with no credentials.
Test passport rules before adding connector code. The selfcheck belongs in CI once the
forecast engine exists; a passing placeholder selfcheck would provide false assurance.

Keep features within the current milestone. No dashboard, trading simulator or LLM
features are planned for v0.1. See `docs/roadmap.md` for the implementation sequence.
