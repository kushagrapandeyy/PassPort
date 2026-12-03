# Public API and contributor guidelines

## Contracts for consumers

| Surface | Entry point | Contract |
| --- | --- | --- |
| Python | `from passport import Project, Feed, compare_bundles` | Use public project methods and named result fields. Aware datetimes represent cutoffs, dates represent fiscal periods. [Method reference](usage.md) |
| CLI | `passport COMMAND --help` | Commands accept long options, write successful machine output to stdout and failures to stderr. Check exit status before consuming a redirected document. |
| Documents | `Feed.to_dict()`, `Feed.to_markdown()` | JSON carries `document_version`, matched and returned counts, source findings and evidence. Markdown is intended for people. |
| Bundles | `Project.export()`, `passport export` | Parquet observations and lineage, source declarations, versioned JSON manifest and hashes. [Schema and ingestion instructions](data-feeds.md) |
| Comparison | `compare_bundles(before, after)` | JSON-compatible dictionary with `comparison_version`, before and after metadata, counts and marker rows. [Marker semantics](comparisons.md) |
| MCP | Local stdio server, `observations` tool | The host chooses project and review mode. Callers choose supported ticker, concept, fiscal period, cutoff, format, refresh and limit. [Connector guide](install-and-mcp.md) |

Use the field names in the versioned payload, tolerate unknown additive fields, and reject unsupported schema versions. Preserve explicit nulls. Check units before performing arithmetic. A missing row, zero, and an unavailable timestamp carry different meanings. Carry the cutoff, basis, vintage, source and status into downstream reports. A refresh makes network requests and stores immutable receipts. Offline reads use the existing store. Exports and MCP queries produce new bundle directories.

## Rules for changing a public surface

1. Describe the user-visible behavior and the old and new output with an example. Update CLI help and the corresponding reference in the same change.
2. Keep existing command defaults and keyword meanings compatible. Add optional fields for additive changes. Version a format before removing or renaming fields, changing units, changing marker meanings or changing key semantics. Supply migration instructions for existing consumers and a fixture for the prior format.
3. Bind SQL parameters for user values. Use explicit timezone offsets for instants. Keep source-declared publication time distinct from the modeled earliest usable instant.
4. For a connector, document supported forms or series, units, upstream identity, limits, timing basis, and failure behavior. Preserve raw bytes before parsing. Fail a partial range explicitly. Keep credentials out of fixtures, URLs, console output, and retained headers.
5. Exercise the normal Python, CLI or stdio entry point that changed. Cover blocked declarations, empty results, revisions and failures relevant to that operation. Network-independent tests must pass from a clean checkout.
6. Keep protocol stdout clean. MCP and JSON consumers depend on it. Send progress and diagnostics to stderr and return an error to the caller if collection or validation fails.

## Operating boundary

The maintainer-supported deployment is a local research project with a single writer. Use a scheduler or queue to serialize collectors. Apply OS permissions, backups, retention rules, and review procedures to the project. The manifest and hashes support integrity checks against a trusted copy. Declarations require human input. The current implementation has no hosted authentication, multi-tenant authorization, external signature verification, or statistical forecasting engine.
