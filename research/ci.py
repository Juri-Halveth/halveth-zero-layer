"""Reproduce the v2 CI job from a full checkout, or with the release test data."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys

from run_full_suite import SOURCE, main as full_suite


# Only these migration inputs come from history. Never check out a different
# branch. Read blobs as bytes so Windows checkout conversion cannot alter pins.
OLD = "3325efdc250de862c7e9958a0554aa5e38c82a0e"
V3 = "4534d371e924108c3a9d0b52d368598ab062790e"
INPUTS = {
    "v2.py": (OLD, "pilot/node_update.py",
              "3ad2ec6ce152aeaf67e2fb74983f2cb906eb984b3eab7968ccc383987e831243"),
    "v3.py": (V3, "pilot/node_update.py",
              "d3d18df20d31a5c3a70118402b31c008bcd6d4228d74ed76ded5e3b69f309820"),
    "legacy.rs": (OLD, "src/lib.rs",
                  "513d44148bb9176924d6a9d59a37da5e62a2b32cb320cea11e2648291422cb62"),
}


def fixture(name, folder):
    commit, path, digest = INPUTS[name]
    if folder is None:
        data = subprocess.check_output(["git", "cat-file", "blob", f"{commit}:{path}"], cwd=SOURCE)
    else:
        data = (folder / name).read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"migration fixture differs: {name}")
    return data


def prepare(root, folder):
    inputs = {key: fixture(key, folder) for key in INPUTS}
    old, new = root / "v2", root / "v3"
    for dest in (old, new):
        (dest / "pilot").mkdir(parents=True)
        (dest / "pilot/node_update.py").write_bytes(inputs[dest.name + ".py"])
    # Both pre-revocation revisions used byte-identical Rust source.
    # Their update binary, fixture source and dependencies are unchanged in v4.
    for name in ("Cargo.toml", "Cargo.lock", "src/bin/verify_update.rs",
                 "examples/update_fixture.rs", "pilot/demo.py"):
        (old / name).parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(SOURCE / name, old / name)
    (old / "src/lib.rs").write_bytes(inputs["legacy.rs"])
    subprocess.run(["cargo", "build", "--frozen", "--release", "--bin", "verify_update",
                    "--example", "update_fixture"], cwd=old, check=True)
    exe = "verify_update.exe" if os.name == "nt" else "verify_update"
    (new / "target/release").mkdir(parents=True)
    shutil.copy2(old / "target/release" / exe, new / "target/release" / exe)
    return old, new


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new directory outside the source tree")
    parser.add_argument("--fixtures", type=Path, help="offline migration input directory")
    args = parser.parse_args()
    if not __debug__ or os.environ.get("PYTHONOPTIMIZE"):
        raise SystemExit("Python assertions must be enabled")
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    old, new = prepare(root, args.fixtures)
    try:
        full_suite(root / "suite", old, new)
    finally:
        for path in sorted((root / "suite").glob("*.log")):
            print(f"--- {path.name} ---", flush=True)
            print(path.read_text(encoding="utf-8", errors="replace"), flush=True)
    for command in (["pilot/demo.py"], ["pilot/node_update.py", "status"]):
        subprocess.run([sys.executable, "-B", *command, root / "station"], cwd=SOURCE, check=True)


if __name__ == "__main__":
    main()
