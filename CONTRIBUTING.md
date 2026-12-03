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

## Issues and pull requests

For a bug, include the package version, operating system, Python and Node versions if applicable, the smallest command or Python call that reproduces it, expected behavior, and redacted output. A synthetic CSV or trimmed filing excerpt is usually sufficient. Keep private research bundles, contact identities and tokens out of issues. For a feature request, describe the user decision it would enable and the format a downstream consumer needs.

For setup, activate a virtual environment and run `python -m pip install -e '.[dev]'`. Follow the [public API guidelines](docs/api-guidelines.md). In a pull request include the affected interfaces, compatibility implications, evidence from offline checks and a working usage example.

## Release checklist

Keep Python metadata and `_version.py` aligned. Express the corresponding npm version in SemVer (for example Python `0.1.0.dev0` maps to npm `0.1.0-dev.0`). Run `bash scripts/check.sh`, build the npm archive with `npm pack`, and inspect its file list with `npm pack --dry-run`. Install the wheel and the npm archive outside the checkout. Check CLI help, a real record, and stdio tool discovery. Supply the MIT license, source, version, checksums and release notes with distributed artifacts. Registry publication requires a maintainer-controlled package name and account.

## Branches and promotion

Use `dev` for integration and `main` for production source. Start a topic branch
from the latest `origin/dev`, keep each commit focused on one change and its tests,
and target `dev` for review. Explain the user-visible change in the subject;
use the body to document evidence, data or API compatibility, and failure behavior.

For a release, identify the exact tested `dev` commit, fetch both branches, and
confirm that `origin/main` is its ancestor. Promote that commit to `main` with
a fast-forward so both branches share the reviewed commits. If production has
diverged, integrate the production change into dev and retest before promotion.
To undo a published change, revert it on a topic branch and promote the fix.
Package publication is a separate maintainer action.

See the [developer handbook](docs/development.md) for the data flow, test strategy,
and release verification commands.

For user-visible changes, update the Unreleased section of [the changelog](CHANGELOG.md) and exercise the documented public entry point. For documentation screenshots, run the commands against the versioned example bundles and keep their text equivalents alongside the images.
