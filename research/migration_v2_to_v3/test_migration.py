"""Synthetic migration checks using the real v2 Rust fixture and verifier."""

import argparse
from contextlib import closing
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from migrate_v2_storage import MigrationRejected, migrate


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tree_hashes(path):
    return {f.relative_to(path).as_posix(): sha(f) for f in path.rglob("*") if f.is_file()}


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def rejected(fn, expected):
    try:
        fn()
    except (MigrationRejected, ValueError, OSError) as exc:
        if expected not in str(exc):
            raise
        return str(exc)
    raise AssertionError("expected rejection: " + expected)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--old", type=Path, required=True)
    parser.add_argument("--new", type=Path, required=True)
    parser.add_argument("--new-verifier", type=Path, required=True)
    args = parser.parse_args()
    old = load(args.old / "pilot/node_update.py", "old_update")
    new = load(args.new / "pilot/node_update.py", "new_update")
    new.VERIFY = args.new_verifier
    old_verifier = old.VERIFY
    assert old_verifier.is_file() and new.VERIFY.is_file()
    assert new.STORAGE_VERSION == 3 and old.BODY.size == new.BODY.size == 220
    assert sha(args.old / "pilot/node_update.py") == "3ad2ec6ce152aeaf67e2fb74983f2cb906eb984b3eab7968ccc383987e831243"
    assert sha(args.new / "pilot/node_update.py") == "d3d18df20d31a5c3a70118402b31c008bcd6d4228d74ed76ded5e3b69f309820"
    sys.modules["node_update"] = old
    demo = load(args.old / "pilot/demo.py", "old_demo")
    del sys.modules["node_update"]
    assert demo.u is old
    image_a = b"HALVETH inert migration image A\n"
    image_b = b"HALVETH inert migration image B\n"
    pairs = [demo.signed(image_a, request=1, version=(1, 0, 0)),
             demo.signed(image_a, request=2, version=(1, 0, 1)),
             demo.signed(image_b, request=3, version=(1, 0, 2))]
    keys, jobs = pairs[0][0], [p[1] for p in pairs]
    assert all(p[0] == keys for p in pairs)
    for body, proof, image in jobs:
        old.check_proof(keys, body, proof)
        new.check_proof(keys, body, proof)
    checks = {}
    with tempfile.TemporaryDirectory(prefix="halveth-migrate-lab-") as temp:
        base = Path(temp)
        source = base / "old"
        target = base / "new"
        old.init(source, demo.TARGET, demo.POLICY, keys, allow_test_keys=True)
        old.apply(source, *jobs[0])
        old.apply(source, *jobs[1])
        with closing(old.connect(source)) as db:
            old.accept(db, *jobs[2])
        before = tree_hashes(source)
        assert len(list((source / "packages").iterdir())) == 1
        original = old.status(source)
        assert original["completed"] == 2 and original["pending"]["state"] == "accepted"
        rejected(lambda: migrate(source, target, old, new, allow_test_keys=True), "quiescence")
        rejected(lambda: migrate(source, target, old, new, allow_test_keys=True,
                                 confirmed_offline=True, max_database_bytes=1), "read limit")
        rejected(lambda: migrate(source, target, old, new, allow_test_keys=True,
                                 confirmed_offline=True, max_jobs=2), "job budget")
        rejected(lambda: migrate(source, target, old, new, allow_test_keys=True,
                                 confirmed_offline=True, max_bytes=1), "database image budget")
        rejected(lambda: migrate(source, target, old, new, allow_test_keys=True,
                                 confirmed_offline=True, max_bytes=len(image_b) + 1),
                 "migration byte budget")
        assert not target.exists()
        receipt = migrate(source, target, old, new, allow_test_keys=True, confirmed_offline=True)
        after = new.status(target)
        with closing(sqlite3.connect(source / old.DATABASE)) as db:
            assert db.execute("PRAGMA user_version").fetchone()[0] == 2
        with closing(sqlite3.connect(target / new.DATABASE)) as db:
            assert db.execute("PRAGMA user_version").fetchone()[0] == 3
        assert before == tree_hashes(source)
        assert receipt["source"]["installed"] == 2 and receipt["source"]["pending"]
        assert after["completed"] == 2 and after["active"]["request"] == (2).to_bytes(16, "big").hex()
        assert after["pending"]["request"] == (3).to_bytes(16, "big").hex()
        assert after["pending"]["state"] == "accepted"
        assert sorted(f.name for f in (target / "packages").iterdir()) == [
            "req-" + (i).to_bytes(16, "big").hex() for i in (1, 2)]
        assert all((target / "packages" / ("req-" + i.to_bytes(16, "big").hex())).read_bytes() == image_a
                   for i in (1, 2))
        assert new.apply(target, *jobs[0])["package_id"] == "req-" + (1).to_bytes(16, "big").hex()
        assert old.status(source) == original
        rejected(lambda: old.status(target), "profile required")
        rejected(lambda: new.status(source), "profile required")
        checks["deduplicated_legacy_and_pending"] = dict(sourceFiles=1, targetInstalledFiles=2,
            sourceRows=3, targetCompleted=2, pendingPreserved=True, exactSourceHashUnchanged=True,
            sourceUserVersion=2, targetUserVersion=3)
        checks["boundedness"] = dict(databasePreReadLimit=True,
            maximumRowsBeforeMaterialization=True, databaseImageSqlAggregate=True,
            installedImageAggregateBeforeRead=True)
        completed = new.recover(target)
        assert completed["version"] == "1.0.2"
        assert new.status(target)["completed"] == 3 and tree_hashes(source) == before
        checks["explicit_later_recovery"] = dict(completed=3, sourcePendingStill=True)
        # A conflicting existing target cannot be overwritten.
        occupied = base / "occupied"
        occupied.mkdir()
        marker = occupied / "marker"
        marker.write_text("owner data")
        rejected(lambda: migrate(source, occupied, old, new,
                                  allow_test_keys=True, confirmed_offline=True), "already exists")
        assert marker.read_text() == "owner data"
        checks["occupied_destination"] = True
        # No final name may appear before the publication boundary.
        for boundary in ("after_snapshot", "after_stage_init", "after_copy_0",
                         "after_database_copy", "before_publish"):
            name = base / ("abort-" + boundary)
            def stop(label):
                if label == boundary:
                    raise OSError("injected process boundary")
            rejected(lambda: migrate(source, name, old, new, allow_test_keys=True,
                                      confirmed_offline=True, checkpoint=stop), "injected process boundary")
            assert not name.exists() and tree_hashes(source) == before
        checks["prepublication_interruptions"] = 5
        published = base / "after-publish"
        def stop_after(label):
            if label == "after_publish":
                raise OSError("injected process boundary")
        rejected(lambda: migrate(source, published, old, new, allow_test_keys=True,
                                  confirmed_offline=True, checkpoint=stop_after), "injected process boundary")
        assert published.exists() and new.status(published)["completed"] == 2
        assert new.status(published)["pending"]["state"] == "accepted"
        assert tree_hashes(source) == before
        checks["postpublication_interrupt"] = dict(targetValid=True,
            sourceUnchanged=True, parentDirectorySyncNotCompleted=True)
        for boundary in ("after_copy_0", "after_publish"):
            name = base / ("real-kill-" + boundary)
            cmd = [sys.executable, "-I", "-B", Path(__file__).with_name("kill_once.py"),
                   "--old", args.old, "--new", args.new,
                   "--new-verifier", args.new_verifier, "--source", source,
                   "--destination", name, "--boundary", boundary]
            result = subprocess.run(cmd, capture_output=True, timeout=40)
            assert result.returncode == 79, result.stderr.decode(errors="replace")
            assert name.exists() == (boundary == "after_publish")
            if name.exists():
                assert new.status(name)["completed"] == 2
                assert new.status(name)["pending"]["state"] == "accepted"
            assert tree_hashes(source) == before
        checks["process_exits"] = ["after_copy_0", "after_publish"]
        # A source change after the first snapshot is observed at the second gate.
        unstable = base / "unstable"
        def mutate(label):
            if label == "after_snapshot":
                (source / "packages" / old.package_id(old.artifact_hashes(image_a))).write_bytes(b"changed")
        rejected(lambda: migrate(source, unstable, old, new, allow_test_keys=True,
                                  confirmed_offline=True, checkpoint=mutate), "historical installed image mismatch")
        assert not unstable.exists()
        checks["source_change_detected"] = True
        # A previously blocked, valid pending job is retained, not auto-completed.
        collision_source = base / "collision-old"
        collision_target = base / "collision-new"
        keys_b, pending_job = demo.signed(image_b, request=2, version=(1, 0, 1))
        assert keys_b == keys
        original_locator = old.package_id
        pair_a = old.artifact_hashes(image_a)
        pair_b = old.artifact_hashes(image_b)
        def alias(digests):
            return original_locator(pair_a) if digests == pair_b else original_locator(digests)
        with patch.object(old, "package_id", alias):
            old.init(collision_source, demo.TARGET, demo.POLICY, keys, allow_test_keys=True)
            old.apply(collision_source, *jobs[0])
            try:
                old.apply(collision_source, *pending_job)
            except old.Rejected as exc:
                assert "stored package differs" in str(exc)
            else:
                raise AssertionError("legacy conflict did not materialize")
            before_collision = tree_hashes(collision_source)
            migrated = migrate(collision_source, collision_target, old, new,
                               allow_test_keys=True, confirmed_offline=True)
            assert migrated["source"]["pending"]
        assert tree_hashes(collision_source) == before_collision
        assert new.status(collision_target)["pending"]["state"] == "installing"
        assert new.status(collision_target)["completed"] == 1
        assert new.recover(collision_target)["version"] == "1.0.1"
        checks["legacy_collision_pending"] = dict(pendingPreservedBeforeManualRecovery=True,
            explicitRecoveryCompleted=True, oldSourceUnchanged=True)
    print(json.dumps({"oldSource": sha(args.old / "pilot/node_update.py"),
                      "newSource": sha(args.new / "pilot/node_update.py"),
                      "oldRustVerifier": sha(old_verifier), "newRustVerifier": sha(new.VERIFY),
                      "checks": checks}, indent=2))


if __name__ == "__main__":
    main()
