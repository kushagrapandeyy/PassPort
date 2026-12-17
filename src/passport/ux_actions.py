"""User jobs and effects shared by terminal help and the local workspace."""

from dataclasses import dataclass

FRONT_DOORS = {
    "demo": "Learn from an example",
    "verify": "Check a file",
    "start": "Open the local workspace",
}


@dataclass(frozen=True)
class Job:
    title: str
    commands: tuple[str, ...]
    effects: str
    detail: str


JOBS = (
    Job(
        "Prepare evidence",
        ("init", "fetch", "import-csv", "freeze-inventory"),
        "Local writes · optional network",
        "Initialize a project, import CSV data, retrieve SEC evidence, or activate a "
        "frozen inventory after reviewing its filing window.",
    ),
    Job(
        "Read or compare snapshots",
        ("read", "compare", "vintages", "check", "reconcile", "export", "pull"),
        "Local reads · export writes · pull collects",
        "Inspect a saved bundle, compare two bundles, or check submitted rows against one. "
        "Export writes a new bundle. Pull requests live sources and writes local evidence.",
    ),
    Job(
        "Monitor and review",
        ("watch",),
        "Local writes · optional network and notifications",
        "Bookmark companies, review incidents and hand off to a reviewer. "
        "A live scan can contact SEC and deliver explicitly enabled alerts.",
    ),
    Job(
        "Other data sources",
        ("fred",),
        "Opt-in network · optional model fees",
        "Collect Wikimedia pageviews, query FRED vintages, or look up instrument "
        "and legal entity candidates for a selected incident.",
    ),
)
