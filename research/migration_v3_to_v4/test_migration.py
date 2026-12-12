"""Isolated storage 2 -> 3 -> 4 integration checks with genuine Rust verifiers."""
import argparse
from contextlib import closing
import hashlib
import importlib.util
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1]
sys.path.insert(0, str(SOURCE / "pilot"))
import demo
import node_update as v4
import migrate_v3_storage as m34
sys.path.insert(0, str(SOURCE / "research" / "migration_v2_to_v3"))
import migrate_v2_storage as m23

V3_HASH = "d3d18df20d31a5c3a70118402b31c008bcd6d4228d74ed76ded5e3b69f309820"
V2_HASH = "3ad2ec6ce152aeaf67e2fb74983f2cb906eb984b3eab7968ccc383987e831243"


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def main(v3_root, v2_source_file=None):
    v3_root = Path(v3_root).resolve()
    v3_file = v3_root / "pilot" / "node_update.py"
    check(sha(v3_file) == V3_HASH, "v3 source hash differs")
    v3 = load("zl_v3_node_update", v3_file)
    check(v3.STORAGE_VERSION == 3 and v4.STORAGE_VERSION == 4, "storage revisions differ")
    check(v3.VERIFY.is_file() and v4.VERIFY.is_file(), "real Rust verifiers missing")
    keys, package1 = demo.signed(b"v3-to-v4 one\n", request=101, version=(1, 0, 0))
    other, package2 = demo.signed(b"v3-to-v4 two\n", request=102, version=(1, 0, 1))
    another, package3 = demo.signed(b"v3-to-v4 pending\n", request=103, version=(1, 0, 2))
    check(keys == other == another, "fixture keys differ")
    records = []
    with tempfile.TemporaryDirectory(prefix="zl-v3-v4-") as temp:
        base = Path(temp)
        source = base / "source-v3"
        destination = base / "candidate-v4"
        v3.init(source, demo.TARGET, demo.POLICY, keys, allow_test_keys=True)
        v3.apply(source, *package1)
        v3.apply(source, *package2)
        with closing(v3.connect(source)) as db:
            v3.accept(source, db, *package3)
        source_db_sha = sha(source / v3.DATABASE)
        try:
            m34.migrate(source, source, v3, v4, confirmed_offline=True, allow_test_keys=True)
        except m34.MigrationRejected:
            records.append("overlap_rejected")
        else:
            raise AssertionError("overlap accepted")
        occupied = base / "occupied"
        occupied.mkdir()
        try:
            m34.migrate(source, occupied, v3, v4, confirmed_offline=True, allow_test_keys=True)
        except m34.MigrationRejected:
            records.append("occupied_rejected")
        else:
            raise AssertionError("occupied destination accepted")
        migration = m34.migrate(source, destination, v3, v4,
                                confirmed_offline=True, allow_test_keys=True)
        check(sha(source / v3.DATABASE) == source_db_sha, "original v3 database changed")
        check(migration["destinationStorageVersion"] == 4, "wrong destination revision")
        with closing(v4.connect(destination)) as db:
            check(db.execute("PRAGMA user_version").fetchone()[0] == 4, "v4 revision absent")
            check(db.execute("SELECT COUNT(*) FROM revocations").fetchone()[0] == 0,
                  "new revocation table not empty")
        state = v4.status(destination)
        check(state["active"]["version"] == "1.0.1" and
              state["pending"]["version"] == "1.0.2", "v4 state differs")
        v4.recover(destination)
        check(v4.status(destination)["active"]["version"] == "1.0.2",
              "pending request failed to recover")
        records.append("v3_to_v4_installed_and_pending")
        bad = base / "corrupt-v3"
        v3.init(bad, demo.TARGET, demo.POLICY, keys, allow_test_keys=True)
        v3.apply(bad, *package1)
        (bad / "packages" / v3.package_id(package1[0][64:80])).write_bytes(b"corrupt")
        rejected = base / "corrupt-destination"
        try:
            m34.migrate(bad, rejected, v3, v4, confirmed_offline=True, allow_test_keys=True)
        except m34.MigrationRejected:
            check(not rejected.exists(), "corrupt destination published")
            records.append("corrupt_package_rejected")
        else:
            raise AssertionError("corrupt source accepted")
        # Materialize the exact pinned storage-v2 source from this repository's history.
        legacy_source = (Path(v2_source_file).read_bytes() if v2_source_file else
                         subprocess.run(["git", "show", "3325efdc:pilot/node_update.py"],
                                        cwd=SOURCE, capture_output=True, check=True).stdout)
        check(hashlib.sha256(legacy_source).hexdigest() == V2_HASH, "v2 source hash differs")
        old_file = base / "pinned_v2.py"
        old_file.write_bytes(legacy_source)
        v2 = load("zl_v2_node_update", old_file)
        # Its signed wire profile is unchanged. Use the genuine built v3 Rust verifier.
        v2.VERIFY = v3.VERIFY
        old_root, middle, final = base / "source-v2", base / "middle-v3", base / "final-v4"
        v2.init(old_root, demo.TARGET, demo.POLICY, keys, allow_test_keys=True)
        v2.apply(old_root, *package1)
        old_sha = sha(old_root / v2.DATABASE)
        m23.migrate(old_root, middle, v2, v3, confirmed_offline=True, allow_test_keys=True)
        m34.migrate(middle, final, v3, v4, confirmed_offline=True, allow_test_keys=True)
        check(sha(old_root / v2.DATABASE) == old_sha, "original v2 database changed")
        check(v4.status(final)["active"]["version"] == "1.0.0", "2->3->4 result differs")
        records.append("v2_to_v3_to_v4")
    print(json.dumps({"schema": "halveth-v2-migration-integration-v1",
                      "checks": records, "passed": len(records),
                      "v2_source_sha256": V2_HASH, "v3_source_sha256": V3_HASH,
                      "v3_verifier_sha256": sha(v3.VERIFY),
                      "v4_verifier_sha256": sha(v4.VERIFY)}, sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--v3", required=True, help="pinned storage-v3 checkout")
    parser.add_argument("--v2-source", help="pinned historical v2 installer source")
    args = parser.parse_args()
    main(args.v3, args.v2_source)
