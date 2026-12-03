# Install Passport for a terminal, notebook or MCP host

Passport is distributed as the Python package `passport-research` under the MIT
license. The import name and CLI command are both `passport`. The optional
`mcp` extra installs the official MCP Python SDK for the local stdio server.
Use Python 3.11 or later.

## Install a download

Unzip the source download, change into the directory containing `pyproject.toml`,
and install into a virtual environment. No editable checkout or development
dependencies are required.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install '.[mcp]'
passport --version
passport-mcp --help
```

For a downloaded wheel, replace `.[mcp]` with the wheel path including the extra,
for example `'./passport_research-0.1.0.dev0-py3-none-any.whl[mcp]'`.
Use `python -m pip install .` for the CLI and library alone.

## Pull into a file

Configure your SEC contact once, either in the environment or in the project's
`passport.yaml`. Replace the example identity before the first SEC request.

```bash
export PASSPORT_USER_AGENT='Passport (Your Name, you@example.org)'
passport pull ETSY --project research --inspection --format md > revenue.md
passport pull ETSY --project research --inspection --format json > revenue.json
```

Each pull refreshes the SEC inputs and retains its underlying Parquet bundle.
The shell writes stdout to the named file. Check the process exit status before
consuming the file. The default format, `path`, prints the bundle directory.
Pass `--as-of 2026-01-01T00:00:00Z` for a historical cutoff. An inspection
document carries the declaration status and findings. Remove `--inspection`
to require a declared feed.

## Use the same data in Python

```python
import json
from datetime import date
from pathlib import Path

from passport import Project

feed = Project("research").pull("ETSY", inspection=True)
quarter = date(2025, 9, 30)
Path("quarter.json").write_text(json.dumps(feed.to_dict(period_end=quarter)), encoding="utf-8")
Path("quarter.md").write_text(feed.to_markdown(period_end=quarter), encoding="utf-8")
```

Use `Project("research").export(["edgar:ETSY:revenue"], inspection=True)` to
create a feed from previously collected evidence offline. Both renderers accept
`period_end` and an optional positive `limit`. Rows are sorted by latest fiscal
period first. An empty match returns an empty observations list.

## Connect a local MCP host

Run `command -v passport-mcp` in your active virtual environment to find the
executable. In a host that supports `mcpServers` JSON configuration, replace both
absolute paths below. For hosts with a different config syntax, use the same stdio
command and argument list. The server runs with the project and inspection policy
selected by the host operator.

```json
{
  "mcpServers": {
    "passport": {
      "command": "/absolute/path/to/.venv/bin/passport-mcp",
      "args": ["--project", "/absolute/path/to/research", "--inspection"]
    }
  }
}
```

For declared feeds, omit `--inspection` and complete the project's declarations.
For live refreshes, set `client_label` in that project or configure
`PASSPORT_USER_AGENT` in the host's server environment. For offline queries,
collect the series once before starting. Each successful query exports a local
snapshot under the project's storage directory. The service uses stdio and the
existing single-writer local database.

Ask the host: “Use Passport to give me Etsy's Q3 2025 revenue as known on January
1, 2026, in Markdown, including the filing accession.” The advertised MCP tool
is `observations`. Its arguments for that request are:

```json
{
  "ticker": "ETSY",
  "concept": "revenue",
  "as_of": "2026-01-01T00:00:00Z",
  "period_end": "2025-09-30",
  "format": "md",
  "refresh": false,
  "limit": 1
}
```

Set `refresh` to true to pull SEC data before querying. The tool supports
`revenue` and `operating_income`, defaults to cached data, and returns 20 rows by
default (maximum 100). Both dates serve distinct purposes: `period_end` selects
the fiscal period and `as_of` limits which filing vintages are eligible.
Coverage follows the SEC connector's supported USD facts and filing forms.

## Output contract and distribution

JSON document version 1 contains the cutoff, purpose, declaration status, per-source
findings, period filter, matched and returned counts, and observation records. Dates
and offset-aware timestamps use ISO strings, missing observed times use JSON null,
and numeric values carry an explicit unit. MCP JSON responses include both text
and structured content. Markdown is a compact table with the filing vintage,
observed and usable timestamps, basis and fetch ID. The underlying bundle holds
raw hashes, detailed lineage and the local declarations. [Bundle contract](data-feeds.md)

The repository already contains the license and package build configuration. To
distribute a version, choose a release version, keep package metadata and
`src/passport/_version.py` consistent, run the release checks, and build the
wheel and source archive with `python -m build`. Share those artifacts directly,
or publish the versioned source and upload the distributions to an index under a
name you control. After publication the install command becomes
`python -m pip install 'passport-research[mcp]'` if that is the registered name.
[Python packaging guide](https://packaging.python.org/en/latest/tutorials/packaging-projects/)
