"""Run the frozen v0 experiment from its original Git tree, without network access."""

import argparse
import io
import subprocess
import sys
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory

BASELINE = "37b962c4de1339664ccbc80281814d70bc93546b"
ROOT = Path(__file__).resolve().parents[1]
LAUNCH = """
import runpy, socket, sys
from pathlib import Path
def offline(*args, **kwargs):
    raise RuntimeError("Frozen replay attempted network access")
socket.socket.connect = offline
socket.getaddrinfo = offline
root = Path.cwd()
sys.path.insert(0, str(root / "src"))
sys.argv[0] = str(root / "scripts/replay_verify.py")
runpy.run_path(sys.argv[0], run_name="__main__")
"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--complete-keys", action="store_true")
    parser.add_argument("--qualified", action="store_true")
    parser.parse_args()
    tree = subprocess.run(
        ["git", "archive", BASELINE, "src", "scripts/replay_verify.py", "tests/fixtures"],
        cwd=ROOT,
        capture_output=True,
    )
    if tree.returncode:
        parser.exit(2, f"The local clone needs baseline commit {BASELINE} to replay v0.\n")
    with TemporaryDirectory(prefix="passport-v0-") as folder:
        # Extract regular files only from the pinned repository tree.
        with tarfile.open(fileobj=io.BytesIO(tree.stdout)) as archive:
            for member in archive:
                if member.isfile():
                    path = Path(folder, member.name)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    stream = archive.extractfile(member)
                    assert stream is not None
                    path.write_bytes(stream.read())
        return subprocess.run(
            [sys.executable, "-I", "-c", LAUNCH, *sys.argv[1:]], cwd=folder
        ).returncode


if __name__ == "__main__":
    sys.exit(main())
