"""Side-by-side prototype for migrating a v2 station from storage 3 to 4.

This module takes already inspected storage-v3 and storage-v4 installer modules. It never
selects or imports code from a station directory. It does not activate a node.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import uuid
from contextlib import closing


class MigrationRejected(ValueError):
    pass


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def regular(path, directory=False):
    info = path.lstat()
    mode_ok = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)
    if not mode_ok or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise MigrationRejected("non-regular or reparse source component")
    return info


def stable_read(path, limit, opener):
    if not isinstance(limit, int) or limit < 1:
        raise MigrationRejected("invalid read limit")
    first = regular(path)
    if first.st_size > limit:
        raise MigrationRejected("source file exceeds read limit")
    with open(path, "rb", opener=opener) as stream:
        opened = os.fstat(stream.fileno())
        if not stat.S_ISREG(opened.st_mode) or opened.st_size > limit:
            raise MigrationRejected("opened source file invalid or oversized")
        data = stream.read(limit + 1)
        closed = os.fstat(stream.fileno())
    last = regular(path)
    # Windows path-stat and fd-stat expose different ctime semantics.
    fields = ("st_dev", "st_ino", "st_size", "st_mtime_ns")
    if any(getattr(first, field) != getattr(other, field)
           for other in (opened, closed, last) for field in fields):
        raise MigrationRejected("source file changed during read")
    if first.st_ctime_ns != last.st_ctime_ns or opened.st_ctime_ns != closed.st_ctime_ns:
        raise MigrationRejected("source creation/change time moved during read")
    if len(data) > limit or len(data) != first.st_size:
        raise MigrationRejected("source read exceeded limit or changed")
    return data


def sync_directory(path):
    if os.name == "posix":
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def snapshot(root, old, new, *, max_jobs, max_bytes, max_database_bytes):
    """Read and validate one quiet legacy state. No source write is intended."""
    if any(not isinstance(value, int) or value < 1
           for value in (max_jobs, max_bytes, max_database_bytes)):
        raise MigrationRejected("invalid migration resource budget")
    regular(root, directory=True)
    regular(root / "packages", directory=True)
    root_names = {entry.name for entry in root.iterdir()}
    if not {old.DATABASE, "packages"}.issubset(root_names) or root_names - {
            old.DATABASE, "packages", "migration.json"}:
        raise MigrationRejected("unclassified source station entry")
    marker = root / "migration.json"
    marker_bytes = stable_read(marker, 65536, old._open_input) if os.path.lexists(marker) else None
    database = root / old.DATABASE
    regular(database)
    for suffix in ("-journal", "-wal", "-shm"):
        if os.path.lexists(str(database) + suffix):
            raise MigrationRejected("live or unexpected SQLite sidecar")
    before_database = stable_read(database, max_database_bytes, old._open_input)
    db = sqlite3.connect(database.absolute().as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        if db.execute("PRAGMA journal_mode").fetchone()[0] != "delete":
            raise MigrationRejected("unsupported legacy journal mode")
        if db.execute("PRAGMA user_version").fetchone()[0] != 3:
            raise MigrationRejected("source is not storage v3")
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise MigrationRejected("legacy SQLite integrity check failed")
        schema = {(r[0], r[1], r[2]) for r in db.execute(
            "SELECT type,name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'")}
        expected_schema = {
            ("table", "policy", "CREATE TABLE policy(target BLOB NOT NULL, policy_id BLOB NOT NULL, keys BLOB NOT NULL)"),
            ("table", "jobs", """CREATE TABLE jobs(id BLOB PRIMARY KEY, version BLOB NOT NULL,
                body BLOB NOT NULL, proof BLOB NOT NULL, image BLOB,
                state TEXT NOT NULL CHECK(state IN ('accepted','installing','installed')))"""),
            ("index", "one_pending", "CREATE UNIQUE INDEX one_pending ON jobs((1)) WHERE state != 'installed'"),
        }
        if schema != expected_schema:
            raise MigrationRejected("unexpected legacy schema")
        policies = db.execute("SELECT target,policy_id,keys FROM policy LIMIT 2").fetchall()
        if len(policies) != 1:
            raise MigrationRejected("legacy policy cardinality")
        target, policy, keys = policies[0]
        old._check_policy(target, policy, keys)
        job_count, database_image_bytes = db.execute(
            "SELECT COUNT(*), COALESCE(SUM(LENGTH(image)),0) FROM jobs").fetchone()
        if job_count > max_jobs:
            raise MigrationRejected("job budget exceeded")
        if database_image_bytes > max_bytes:
            raise MigrationRejected("database image budget exceeded")
        rows = db.execute(
            "SELECT id,version,body,proof,image,state FROM jobs ORDER BY version,id LIMIT ?",
            (max_jobs + 1,)).fetchall()
        if len(rows) > max_jobs:
            raise MigrationRejected("job budget exceeded")
        if sum(r["state"] != "installed" for r in rows) > 1:
            raise MigrationRejected("multiple pending jobs")
        copies = []
        installed_names = set()
        pending = None
        total = 0
        versions = set()
        for row in rows:
            request, version, body, proof, image, state = tuple(row)
            if not isinstance(request, bytes) or len(request) != 16:
                raise MigrationRejected("invalid stored request ID")
            if not isinstance(version, bytes) or len(version) != 12 or version in versions:
                raise MigrationRejected("invalid or duplicate version")
            versions.add(version)
            if not isinstance(body, bytes) or len(body) != old.BODY.size:
                raise MigrationRejected("invalid stored manifest")
            if not isinstance(proof, bytes) or len(proof) != old.SIGNATURE_BYTES:
                raise MigrationRejected("invalid stored signatures")
            fields = old.BODY.unpack(body)
            digests = fields[-2:]
            if (fields[0], fields[1], fields[2], body[80:92]) != (target, policy, request, version):
                raise MigrationRejected("stored manifest does not bind row or policy")
            old.check_proof(keys, body, proof)
            new.check_proof(keys, body, proof)
            if state == "installed":
                if image is not None:
                    raise MigrationRejected("installed row retained image")
                name = old.package_id(request)
                old_path = root / "packages" / name
                allowance = max_bytes - total
                if allowance < 1:
                    raise MigrationRejected("migration byte budget exceeded")
                if regular(old_path).st_size > allowance:
                    raise MigrationRejected("migration byte budget exceeded")
                data = stable_read(old_path, min(old.IMAGE_LIMIT, allowance), old._open_input)
                if not data or old.artifact_hashes(data) != digests:
                    raise MigrationRejected("historical installed image mismatch")
                installed_names.add(name)
                copies.append((request, data))
                total += len(data)
            elif state in ("accepted", "installing"):
                if not isinstance(image, bytes) or not image or len(image) > old.IMAGE_LIMIT:
                    raise MigrationRejected("pending image missing or unbounded")
                if total + len(image) > max_bytes:
                    raise MigrationRejected("migration byte budget exceeded")
                if old.artifact_hashes(image) != digests:
                    raise MigrationRejected("pending image mismatch")
                pending = (request, old.package_id(request), image)
                total += len(image)
            else:
                raise MigrationRejected("unknown job state")
        if pending and versions and pending[0] != rows[-1]["id"]:
            raise MigrationRejected("pending job is not latest version")
        if total > max_bytes:
            raise MigrationRejected("migration byte budget exceeded")
        known = set(installed_names)
        if pending:
            known.add(pending[1])
            known.add(".halveth-" + pending[1] + ".part")
        inventory = {}
        for number, entry in enumerate((root / "packages").iterdir()):
            if number > max_jobs + 1:
                raise MigrationRejected("package inventory budget exceeded")
            if entry.name not in known:
                raise MigrationRejected("unclassified legacy package entry")
            data = stable_read(entry, old.IMAGE_LIMIT, old._open_input)
            if entry.name.startswith(".halveth-"):
                if not pending or len(data) > len(pending[2]) or not pending[2].startswith(data):
                    raise MigrationRejected("invalid pending staging prefix")
            inventory[entry.name] = sha256(data)
        if not installed_names.issubset(inventory):
            raise MigrationRejected("missing installed package")
        db.execute("COMMIT")
    finally:
        db.close()
    after_database = stable_read(database, max_database_bytes, old._open_input)
    if before_database != after_database:
        raise MigrationRejected("legacy database changed during snapshot")
    record = {
        "legacyDatabaseSha256": sha256(before_database),
        "legacyPackageSha256": inventory,
        "sourceMigrationMarkerSha256": sha256(marker_bytes) if marker_bytes is not None else None,
        "rows": [(r["id"].hex(), sha256(r["body"]), sha256(r["proof"]),
                  sha256(r["image"]) if r["image"] is not None else None, r["state"])
                 for r in rows],
        "policyPublicKeysSha256": sha256(keys),
        "installed": len(copies), "pending": bool(pending), "copyBytes": total,
    }
    return (target, policy, keys), [tuple(r) for r in rows], copies, record


def migrate(source, destination, old, new, *, max_jobs=10000,
            max_bytes=256 * 1024 * 1024,
            max_database_bytes=256 * 1024 * 1024, allow_test_keys=False,
            confirmed_offline=False, checkpoint=None):
    """Prepare v4 beside a quiescent v3 source, with an explicit publish edge.

    Process interruption before the final rename leaves destination absent.
    The private staging directory is intentionally retained for inspection.
    """
    if not confirmed_offline:
        raise MigrationRejected("operator must establish source quiescence")
    source = Path(source).absolute()
    destination = Path(destination).absolute()
    if destination == source or source in destination.parents or destination in source.parents:
        raise MigrationRejected("source and destination overlap")
    regular(destination.parent, directory=True)
    if os.path.lexists(destination):
        raise MigrationRejected("destination already exists")
    if old.BODY.size != new.BODY.size or old.BODY.size != 220:
        raise MigrationRejected("wire profile differs")
    if old.DATABASE != new.DATABASE or old.DATABASE != "state-v2.db":
        raise MigrationRejected("database name differs")
    if old.STORAGE_VERSION != 3 or new.STORAGE_VERSION != 4:
        raise MigrationRejected("destination storage version differs")
    initial = snapshot(source, old, new, max_jobs=max_jobs, max_bytes=max_bytes,
                       max_database_bytes=max_database_bytes)
    policy, rows, copies, receipt = initial
    source_db_size = (source / old.DATABASE).stat().st_size
    if shutil.disk_usage(destination.parent).free < receipt["copyBytes"] + source_db_size + 1048576:
        raise MigrationRejected("destination space estimate insufficient")
    if checkpoint:
        checkpoint("after_snapshot")
    stage = destination.parent / (".halveth-migrate-" + uuid.uuid4().hex)
    new.init(stage, *policy, allow_test_keys=allow_test_keys)
    if checkpoint:
        checkpoint("after_stage_init")
    for number, (request, data) in enumerate(copies):
        path = stage / "packages" / new.package_id(request)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
        with os.fdopen(fd, "wb") as writer:
            writer.write(data)
            writer.flush()
            os.fsync(writer.fileno())
        if new.bounded(path, new.IMAGE_LIMIT) != data:
            raise MigrationRejected("copied image readback differs")
        if checkpoint:
            checkpoint("after_copy_" + str(number))
    with closing(new.connect(stage)) as db:
        with new.locked(db):
            for row in rows:
                db.execute("INSERT INTO jobs(id,version,body,proof,image,state) VALUES(?,?,?,?,?,?)", row)
    if checkpoint:
        checkpoint("after_database_copy")
    with closing(new.connect(stage)) as db:
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise MigrationRejected("destination SQLite integrity check failed")
        after = [tuple(r) for r in db.execute(
            "SELECT id,version,body,proof,image,state FROM jobs ORDER BY version,id")]
        if rows != after:
            raise MigrationRejected("destination rows differ")
        for row in db.execute("SELECT * FROM jobs WHERE state='installed'"):
            new.verify_installed(stage, row)
    expected_active = max((r for r in rows if r[5] == "installed"),
                          key=lambda r: r[1], default=None)
    st = new.status(stage)
    if st["completed"] != receipt["installed"] or bool(st["pending"]) != receipt["pending"]:
        raise MigrationRejected("destination status differs")
    if (st["active"] or {}).get("request") != (expected_active[0].hex() if expected_active else None):
        raise MigrationRejected("destination active ID differs")
    # A second full read binds endpoints. The offline precondition remains essential.
    latest = snapshot(source, old, new, max_jobs=max_jobs, max_bytes=max_bytes,
                      max_database_bytes=max_database_bytes)
    if latest[3] != receipt or latest[1] != rows:
        raise MigrationRejected("source changed before publication")
    metadata = {"kind": "v2-storage-v3-to-v4-migration", "source": receipt,
                "destinationStorageVersion": 4,
                "pendingRetainedWithoutRecovery": receipt["pending"],
                "authority": "local operator-controlled preparation only"}
    marker = stage / "migration.json"
    with marker.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(metadata, stream, sort_keys=True, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    sync_directory(stage / "packages")
    sync_directory(stage)
    sync_directory(destination.parent)
    if checkpoint:
        checkpoint("before_publish")
    new._rename_noreplace(stage, destination)
    if checkpoint:
        checkpoint("after_publish")
    sync_directory(destination.parent)
    return metadata
