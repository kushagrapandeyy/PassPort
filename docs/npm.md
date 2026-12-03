# Run Passport with npm or npx

The npm archive includes the same MIT-licensed Python source used by the CLI and MCP server. It exposes two executables, `passport` and `passport-mcp`. The current release is a **downloadable development archive**. The commands below reference the archive you downloaded.

## Install or run once

Install Node.js 20+ with npm and Python 3.11+ with venv and pip. On Linux distributions that package venv separately, install the venv package for your Python version. First launch needs network access to install Python dependencies. Put the downloaded `.tgz` in the working directory, then choose one approach.

| Use case | Command |
| --- | --- |
| Try the CLI without a global install | `npx --yes --package=./passport-research-0.1.0-dev.0.tgz -- passport --help` |
| Install commands into the npm global bin directory | `npm install --global ./passport-research-0.1.0-dev.0.tgz` |
| Launch the MCP server after global install | `passport-mcp --project /absolute/path/to/research --inspection` |
| Discover source-specific options | `passport fetch edgar --help` and `passport fetch wikimedia --help` |

When running with npx, replace the trailing `passport --help` with any CLI command. The explicit `--package` selects this distribution, which supplies both executables. To build the archive yourself from the source checkout, run `npm pack`. Python-only users can install the wheel or source directly. [Python installation](install-and-mcp.md)

## Configure once

For live SEC requests set the contact identity in your shell or project's `passport.yaml`.

```sh
export PASSPORT_USER_AGENT='Passport (Your Name, you@example.org)'
```

In PowerShell use `$env:PASSPORT_USER_AGENT = 'Passport (Your Name, you@example.org)'`. Replace the example with the identity you intend to send to the SEC. A cached offline export needs no SEC identity. The CLI prints documents or paths to stdout, and setup diagnostics go to stderr.

## Runtime and projects

The launcher resolves `python3` or `python` on Unix, or `py -3` or `python` on Windows. Set `PASSPORT_PYTHON` to a specific interpreter executable if needed. On first use it installs the bundled source into a per-user virtual environment. It reuses that environment for subsequent calls that have the same packaged implementation and Python interpreter. The MCP executable installs its optional SDK in its own environment.

The runtime cache defaults to `~/.cache/passport-research`. Change it with `PASSPORT_CACHE_DIR`. Stop active servers before clearing this cache. The next launch rebuilds it. The research project resides in the calling directory or at `--project` and contains the declarations, database and raw receipts. Keep that directory on persistent storage. Dependencies are resolved within declared version ranges. Teams requiring immutable builds should install and pin their environment ahead of deployment.

## MCP host using the npm archive

Configure a host that supports local stdio servers. Use absolute paths, since GUI hosts can launch with a different working directory and PATH. An installed `passport-mcp` executable is preferable for hosts that cannot resolve npx or Windows command shims.

```json
{
  "mcpServers": {
    "passport": {
      "command": "npx",
      "args": [
        "--yes", "--package=/absolute/path/to/passport-research-0.1.0-dev.0.tgz",
        "--", "passport-mcp", "--project", "/absolute/path/to/research", "--inspection"
      ]
    }
  }
}
```

You can prewarm the runtime with the same command and `--help` before connecting a host with a short startup timeout. Ask the client to list tools, then call `observations`. Set `refresh: true` on a new project to collect SEC data. Set it to false for offline queries against previously collected records. The operator controls inspection mode at launch. [Tool arguments, examples and output schema](install-and-mcp.md)
