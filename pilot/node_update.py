"""Install inert node-package images in an operator-owned local release directory."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import struct
import subprocess
import sys
import tempfile
from contextlib import closing, contextmanager


BODY = struct.Struct(">32s32s16sIII32s")
ML_KEY_BYTES = 2592
KEY_BYTES = ML_KEY_BYTES + 64
# SHA-256 of each public key from update_fixture, including both alternate fixtures.
# This guards against accidental reuse of these examples, not other public test keys.
FIXTURE_KEY_HASHES = {
    "ce2acc0495fd8ba20b7cafb87baba23e0c4285988a7c11a0b32defd26d7d35b1",
    "586e0951f84db8e88e5a0ca1b28a4491d005d1a8f4b2e2c537600834b9841458",
    "9a63a7eab7509906505d7bf5130c2ff90fd31cae010f0740529cedb37c2882ea",
    "42a556da522d4e3b0cb5a301e9e517fad525ac50b261752123857556bcf28633",
}
SIGNATURE_BYTES = 4627 + 29792
IMAGE_LIMIT = 64 * 1024 * 1024  # Local fixture profile
PROJECT = Path(__file__).resolve().parents[1]
VERIFY = PROJECT / "target/release" / ("verify_update.exe" if os.name == "nt" else "verify_update")


class Rejected(ValueError):
    pass


def bounded(path, limit):
    if path.is_symlink() or not path.is_file():
        raise OSError(f"{path.name} must be a regular file, not a link")
    with path.open("rb") as f:
        data = f.read(limit + 1)
    if len(data) > limit:
        raise Rejected(f"{path.name} exceeds local size limit")
    return data


def check_proof(keys, body, proof):
    if len(keys) != KEY_BYTES or len(body) != BODY.size or len(proof) != SIGNATURE_BYTES:
        raise Rejected("wrong key, manifest or signature length")
    result = subprocess.run([VERIFY], input=keys + body + proof, capture_output=True, timeout=30)
    if result.returncode:
        raise Rejected("dual signature check failed")


def init(root, target, policy, keys, *, allow_test_keys=False):
    if len(target) != 32 or len(policy) != 32 or len(keys) != KEY_BYTES:
        raise Rejected("invalid policy parameters")
    if not allow_test_keys and any(
        hashlib.sha256(key).hexdigest() in FIXTURE_KEY_HASHES
        for key in (keys[:ML_KEY_BYTES], keys[ML_KEY_BYTES:])
    ):
        raise Rejected("public fixture key: use --allow-test-keys only in an isolated demo")
    root.mkdir(mode=0o700)  # Deliberately refuses existing directories.
    (root / "packages").mkdir()
    with closing(sqlite3.connect(root / "state.db")) as db, db:
        db.executescript("""
            CREATE TABLE policy(target BLOB NOT NULL, policy_id BLOB NOT NULL, keys BLOB NOT NULL);
            CREATE TABLE jobs(id BLOB PRIMARY KEY, version BLOB NOT NULL,
                body BLOB NOT NULL, proof BLOB NOT NULL, image BLOB,
                state TEXT NOT NULL CHECK(state IN ('accepted','installing','installed')));
            CREATE UNIQUE INDEX one_pending ON jobs((1)) WHERE state != 'installed';
        """)
        db.execute("INSERT INTO policy VALUES(?,?,?)", (target, policy, keys))


def connect(root):
    db = sqlite3.connect((root / "state.db").resolve().as_uri() + "?mode=rw",
                         uri=True, isolation_level=None, timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA synchronous=FULL")
    return db


@contextmanager
def locked(db):
    db.execute("BEGIN IMMEDIATE")
    with db:
        yield


def receipt(row):
    _, _, request, major, minor, patch, digest = BODY.unpack(row["body"])
    return dict(request=request.hex(), version=f"{major}.{minor}.{patch}",
                sha256=digest.hex(), state=row["state"])


def validate(db, body, proof, image):
    policy = db.execute("SELECT * FROM policy").fetchone()
    if len(body) != BODY.size:
        raise Rejected("wrong manifest length")
    target, rule, request, major, minor, patch, digest = BODY.unpack(body)
    if target != policy["target"] or rule != policy["policy_id"]:
        raise Rejected("different target or policy")
    if not image or len(image) > IMAGE_LIMIT or hashlib.sha256(image).digest() != digest:
        raise Rejected("package bytes differ or size invalid")
    check_proof(policy["keys"], body, proof)
    return request, struct.pack(">III", major, minor, patch)


def accept(db, body, proof, image):
    with locked(db):
        request, version = validate(db, body, proof, image)
        previous = db.execute("SELECT body FROM jobs WHERE id=?", (request,)).fetchone()
        if previous:
            if previous["body"] != body:
                raise Rejected("request ID already bound to another manifest")
            return request
        if db.execute("SELECT 1 FROM jobs WHERE state != 'installed'").fetchone():
            raise Rejected("another accepted request requires recovery")
        if db.execute("SELECT 1 FROM jobs WHERE version >= ?", (version,)).fetchone():
            raise Rejected("version must increase")
        db.execute("INSERT INTO jobs VALUES(?,?,?,?,?, 'accepted')",
                   (request, version, body, proof, image))
        return request


def publish(root, digest, image):
    # A package file alone is inactive. Readers resolve the version through SQLite.
    folder = root / "packages"
    path = folder / digest.hex()
    if path.exists() or path.is_symlink():
        # finish compares both existing and newly published files before activation.
        return
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=folder, delete=False) as stream:
            tmp = Path(stream.name)
            stream.write(image)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
        if os.name == "posix":
            directory = os.open(folder, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def finish(root, db, request):
    with locked(db):
        db.execute("UPDATE jobs SET state='installing' WHERE id=? AND state='accepted'", (request,))
    with locked(db):
        row = db.execute("SELECT * FROM jobs WHERE id=?", (request,)).fetchone()
        if row["state"] != "installed":
            validate(db, row["body"], row["proof"], row["image"])
            digest = BODY.unpack(row["body"])[-1]
            publish(root, digest, row["image"])
            # Keep the recoverable DB copy until the file itself has been read back.
            if bounded(root / "packages" / digest.hex(), IMAGE_LIMIT) != row["image"]:
                raise Rejected("stored package differs from approved bytes")
            db.execute("UPDATE jobs SET state='installed',image=NULL WHERE id=?", (request,))
        else:
            verify_installed(root, row)
        return receipt(db.execute("SELECT * FROM jobs WHERE id=?", (request,)).fetchone())


def verify_installed(root, row):
    digest = BODY.unpack(row["body"])[-1]
    if hashlib.sha256(bounded(root / "packages" / digest.hex(), IMAGE_LIMIT)).digest() != digest:
        raise Rejected("installed package digest differs")


def apply(root, body, proof, image):
    with closing(connect(root)) as db:
        return finish(root, db, accept(db, body, proof, image))


def recover(root):
    with closing(connect(root)) as db:
        row = db.execute("SELECT id FROM jobs WHERE state != 'installed'").fetchone()
        return finish(root, db, row["id"]) if row else status(root)


def status(root):
    with closing(connect(root)) as db:
        db.execute("BEGIN")
        active = db.execute("SELECT * FROM jobs WHERE state='installed' ORDER BY version DESC LIMIT 1").fetchone()
        pending = db.execute("SELECT * FROM jobs WHERE state != 'installed'").fetchone()
        if active:
            verify_installed(root, active)
        return dict(active=receipt(active) if active else None, pending=receipt(pending) if pending else None,
                    completed=db.execute("SELECT COUNT(*) FROM jobs WHERE state='installed'").fetchone()[0])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("init", "apply", "status", "recover"):
        command = commands.add_parser(action)
        command.add_argument("root", type=Path)
        if action == "init":
            command.add_argument("target_hex")
            command.add_argument("policy_hex")
            command.add_argument("keys", type=Path)
            command.add_argument("--allow-test-keys", action="store_true",
                                 help="allow published fixture keys for an isolated demo")
        if action == "apply":
            for name in ("manifest", "signatures", "image"):
                command.add_argument(name, type=Path)
    a = parser.parse_args()
    if a.action == "init":
        init(a.root, bytes.fromhex(a.target_hex), bytes.fromhex(a.policy_hex),
             bounded(a.keys, KEY_BYTES), allow_test_keys=a.allow_test_keys)
        result = status(a.root)
    elif a.action == "apply":
        result = apply(a.root, bounded(a.manifest, BODY.size), bounded(a.signatures, SIGNATURE_BYTES),
                       bounded(a.image, IMAGE_LIMIT))
    else:
        result = (recover if a.action == "recover" else status)(a.root)
    print(json.dumps(result))


if __name__ == "__main__":
    try:
        main()
    except (OSError, sqlite3.Error, ValueError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
