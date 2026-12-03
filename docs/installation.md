# Install the CLI, then configure live collection

The one-command POSIX installer in the [quickstart](../README.md) fetches the current public development branch. It needs curl, network access and Python 3.11+ with venv and pip. No sudo or shell startup file changes are needed. The installer verifies the packaged example before switching the active CLI. A successful run prints the absolute executable path and an Etsy value mismatch. The example’s discrepancy is the expected result.

For a reviewed checkout, run `sh install.sh .` to install that exact tree. For repeatable source selection in CI, pin both the installer and source to the same reviewed Git commit. Set PASSPORT_REV to its full SHA first:

```sh
curl -fsSL "https://raw.githubusercontent.com/kushagrapandeyy/PassPort/$PASSPORT_REV/install.sh" |
  sh -s -- "https://codeload.github.com/kushagrapandeyy/PassPort/zip/$PASSPORT_REV"
```

Dependencies resolve within the Python package's version bounds. A source pin alone does not lock dependency versions. The default install is the core CLI. Set PASSPORT_PYTHON to select an interpreter, PASSPORT_BIN_DIR for a custom absolute bin directory, or XDG_DATA_HOME for the runtime location. Rerunning installs a new verified runtime. Older runtimes remain available for in-flight processes. For removal, unlink the installer-owned passport command and remove the passport-cli directory under XDG_DATA_HOME (default ~/.local/share). Keep research project directories if you need their data.

## Configure only for the jobs you run

| Job | Configuration |
| --- | --- |
| Verify, read, compare or reconcile a saved bundle | None. Run `passport demo`, or supply the bundle path and local input. |
| Pull current filings | Set PASSPORT_USER_AGENT to your organization's name and contact email. Choose a persistent project directory. The [quickstart](../README.md#collect-your-own-data) shows the first pull. |
| Publish a declared feed | Complete the relevant source declaration and required review in the project. The installer never supplies signatures. |
| Import Passport in a notebook | Install the source checkout into that notebook's interpreter with `python -m pip install .`. |
| Start a local MCP server | Install `python -m pip install '.[mcp]'` in a dedicated environment and set the host's executable and project path. [MCP setup](install-and-mcp.md) |
| Run from Node | Build or install the npm development archive. [npm guide](npm.md) |

On Windows, from the checkout run `py -3 -m venv .venv`, then `.\.venv\Scripts\python -m pip install .` and `.\.venv\Scripts\passport demo`. Python 3.11+ is required.
