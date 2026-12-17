# Install the CLI, then configure live collection

The POSIX installer in the [quickstart](../README.md) accepts an exact Git revision or a locally built wheel. It needs Python 3.11+ with venv and pip, and network access for dependencies. A successful run prints the verified executable path after replaying Berkshire and Hertz filing receipts. The two historical value differences and incomplete-inventory review are expected. Run `passport demo --json` to inspect source hashes and statement cells offline.

For a reviewed checkout, run `sh install.sh .` to install that exact tree. For repeatable source selection in CI, pin both the installer and source to the same reviewed Git commit. Set PASSPORT_REV to its full SHA first:

```sh
curl -fsSL "https://raw.githubusercontent.com/kushagrapandeyy/PassPort/$PASSPORT_REV/install.sh" |
  sh -s -- "https://codeload.github.com/kushagrapandeyy/PassPort/zip/$PASSPORT_REV"
```

Dependencies resolve within the Python package's version bounds. A source pin alone does not lock dependency versions. The default install is the core CLI. Set PASSPORT_PYTHON to select an interpreter, PASSPORT_BIN_DIR for a custom absolute bin directory, or XDG_DATA_HOME for the runtime location. Rerunning installs a new verified runtime. Older runtimes remain available for in-flight processes. For removal, unlink the installer-owned passport command and remove the passport-cli directory under XDG_DATA_HOME (default ~/.local/share). Keep research project directories if you need their data.

## First launch and returning users

Run `passport start` (or `~/.local/bin/passport start` if needed). The browser opens a local desk. Pick **Explore offline example** to follow a recorded filing change, or **Set up my own data instead** to go directly to your settings. Closing the browser preserves the account. Stop the server with Ctrl+C.

The default account lives at `~/.local/share/passport/personal`. Use `passport start --account ./research` to open an existing account. Automation can set `PASSPORT_ACCOUNT` for the start command, or use `--no-open` to print the local URL. Each account has its own watchlist, incidents, practice area and saved connection settings.

Use **Workspace setup** to add one service at a time. Browser-saved credentials go into the selected account’s private `.env.local` file. Settings exported in the launching shell take precedence and can apply to multiple accounts. GLEIF and OpenFIGI are available when you open an incident. Phone alerts require a test and receipt confirmation in the desk. Recurring checks require a running watch process or scheduler.

![Workspace setup showing independent connections and the optional notification test](images/workspace-setup.png)

## Configure only for the jobs you run

| Job | Configuration |
| --- | --- |
| Read or compare a saved bundle | No keys. Supply a bundle path and, for reconciliation, an input. |
| Verify a filing at a cutoff | No keys for the read. Supply a prepared declared project with archived receipts and a frozen inventory. [Try a local example](verify.md#try-the-public-example-offline). |
| Pull current filings | Set PASSPORT_USER_AGENT to your organization's name and contact email. Choose a persistent project directory. The [CLI guide](usage.md#advanced-and-automation) describes collection. |
| Publish a declared feed | Complete the relevant source declaration and required review in the project. The installer never supplies signatures. |
| Import Passport in a notebook | Install the source checkout into that notebook's interpreter with `python -m pip install .`. |
| Start a local MCP server | Install `python -m pip install '.[mcp]'` in a dedicated environment and set the host's executable and project path. [MCP setup](install-and-mcp.md) |
| Run from Node | Build or install the npm development archive. [npm guide](npm.md) |

On Windows, from the checkout run `py -3 -m venv .venv`, then `.\.venv\Scripts\python -m pip install .` and `.\.venv\Scripts\passport demo`. Python 3.11+ is required.

## FRED and ALFRED macroeconomic data

Set `FRED_API_KEY` in a local file named `.env.local` in your research project, or export it from your shell. Passport reads the file for FRED requests. The shell value takes precedence. Use `--project PATH` when running outside that directory. Keep real keys out of source control and command history.

```dotenv
FRED_API_KEY=
```

```sh
passport fred UNRATE --limit 3
passport fred GDP --start 2020-01-01 --end 2020-01-01 --as-of 2020-06-01
passport fred GDP --start 2020-01-01 --end 2020-01-01 --as-of 2021-06-01
```

The GDP commands ask for the same observation using two historical vintages. Compare their values to see whether the reported figure changed. An empty list means the service returned no rows for the selection. The JSON distinguishes observation date, requested vintage date and actual retrieval timestamp. FRED missing values become null; numeric values remain decimal strings. Results are bounded by --limit (default 10, newest observations first); total_available reports the count before that limit. For Python use `from passport import fred_observations` and pass dates as `datetime.date` objects. Raw responses are saved under the project's configured store, with a credential-free source URL. These queries are independent of SEC incident monitoring.

Passport uses FRED API v1 series/observations with realtime_start and realtime_end set to the requested vintage date. Series revisions and coverage vary. These dates establish daily vintage selection; they cannot establish an intraday release time. [FRED observations](https://fred.stlouisfed.org/docs/api/fred/series_observations.html) · [Real-time periods](https://fred.stlouisfed.org/docs/api/fred/realtime_period.html)
