"""Install inert node-package images in an operator-owned local release directory."""
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import struct
import subprocess
import sys
import tempfile
from contextlib import closing, contextmanager


BODY = struct.Struct(">32s32s16sIII64s64s")
DATABASE = "state-v2.db"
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


def _open_input(path, flags):
    """Open the last component without following a link. Parents must be trusted."""
    if os.name == "nt":
        from ctypes import wintypes as w
        import msvcrt

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        create = kernel.CreateFileW
        create.argtypes = (w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE)
        create.restype = w.HANDLE
        # GENERIC_READ, FILE_SHARE_READ, OPEN_EXISTING, FILE_FLAG_OPEN_REPARSE_POINT.
        handle = create(os.fsdecode(path), 0x80000000, 1, None, 3, 0x00200000, None)
        if handle == w.HANDLE(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            get_info = kernel.GetFileInformationByHandleEx
            get_info.argtypes = (w.HANDLE, ctypes.c_int, w.LPVOID, w.DWORD)
            info = (w.DWORD * 2)()  # FILE_ATTRIBUTE_TAG_INFO
            if not get_info(handle, 9, info, ctypes.sizeof(info)):
                raise ctypes.WinError(ctypes.get_last_error())
            if info[0] & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                raise OSError("input is a reparse point")
            return msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY | os.O_NOINHERIT)
        except BaseException:
            kernel.CloseHandle(w.HANDLE(handle))
            raise
    if not hasattr(os, "O_NOFOLLOW"):
        raise OSError("safe file opening unavailable")
    # Do not wait for a writer if the input is a FIFO.
    return os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_NOCTTY)


def bounded(path, limit):
    with open(path, "rb", opener=_open_input) as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            raise OSError(f"{path.name} must be a regular file")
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


def _check_policy(target, policy, keys):
    fields = ((target, 32), (policy, 32), (keys, KEY_BYTES))
    if any(not isinstance(value, bytes) or len(value) != size for value, size in fields):
        raise Rejected("invalid station policy parameters")


def _policy(db):
    if db.execute("PRAGMA user_version").fetchone()[0] != 2:
        raise Rejected("v2 station profile required")
    try:
        rows = db.execute("SELECT target, policy_id, keys FROM policy LIMIT 2").fetchall()
    except sqlite3.OperationalError as error:
        if getattr(error, "sqlite_errorcode", None) == sqlite3.SQLITE_ERROR:
            raise Rejected("station policy schema missing or invalid") from error
        raise
    if len(rows) != 1:
        raise Rejected("station must have exactly one policy")
    _check_policy(*rows[0])
    return rows[0]


def _publish_station(stage, root):
    # A plain POSIX rename can silently replace an existing empty directory.
    if os.name == "nt":
        os.rename(stage, root)  # On Windows an existing destination always fails.
        return
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform.startswith("linux") and hasattr(libc, "renameat2"):
        # AT_FDCWD, RENAME_NOREPLACE
        rc = libc.renameat2(-100, os.fsencode(stage), -100, os.fsencode(root), 1)
    elif sys.platform == "darwin" and hasattr(libc, "renamex_np"):
        rc = libc.renamex_np(os.fsencode(stage), os.fsencode(root), 0x04)  # RENAME_EXCL
    else:
        raise OSError("atomic no-replace station creation unavailable")
    if rc != 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), str(root))


def init(root, target, policy, keys, *, allow_test_keys=False):
    _check_policy(target, policy, keys)
    if not allow_test_keys and any(
        hashlib.sha256(key).hexdigest() in FIXTURE_KEY_HASHES
        for key in (keys[:ML_KEY_BYTES], keys[ML_KEY_BYTES:])
    ):
        raise Rejected("public fixture key: use --allow-test-keys only in an isolated demo")
    if "\0" in str(root):
        raise ValueError("invalid station path")
    if os.path.lexists(root):
        raise FileExistsError(f"station path already exists: {root}")
    stage = Path(tempfile.mkdtemp(prefix=".halveth-init-", dir=root.parent))
    try:
        (stage / "packages").mkdir(mode=0o700)
        with closing(sqlite3.connect(stage / DATABASE, isolation_level=None)) as db, locked(db):
            db.execute("PRAGMA user_version=2")
            db.execute("CREATE TABLE policy(target BLOB NOT NULL, policy_id BLOB NOT NULL, keys BLOB NOT NULL)")
            db.execute("""CREATE TABLE jobs(id BLOB PRIMARY KEY, version BLOB NOT NULL,
                body BLOB NOT NULL, proof BLOB NOT NULL, image BLOB,
                state TEXT NOT NULL CHECK(state IN ('accepted','installing','installed')))""")
            db.execute("CREATE UNIQUE INDEX one_pending ON jobs((1)) WHERE state != 'installed'")
            db.execute("INSERT INTO policy VALUES(?,?,?)", (target, policy, keys))
            _policy(db)
        _publish_station(stage, root)
    except BaseException:
        # Only the unpublished, private directory from this call is ours.
        if stage.exists():
            shutil.rmtree(stage)
        raise


def connect(root):
    if os.path.lexists(root / "state.db"):
        raise Rejected("legacy station cannot be opened as v2")
    if not (root / "packages").is_dir() or not (root / DATABASE).is_file():
        raise Rejected("station missing or incomplete")
    db = sqlite3.connect((root / DATABASE).absolute().as_uri() + "?mode=rw",
                         uri=True, isolation_level=None, timeout=30)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA synchronous=FULL")
        _policy(db)
    except BaseException:
        db.close()
        raise
    return db


@contextmanager
def locked(db):
    db.execute("BEGIN IMMEDIATE")
    with db:
        yield


def artifact_hashes(image):
    """Both full digests over the same immutable bytes, in wire order."""
    return hashlib.sha512(image).digest(), hashlib.sha3_512(image).digest()


def package_id(digests):
    # Short filesystem locator only. A path match never authorizes an image.
    sha2, sha3 = digests
    return (sha2[:16] + sha3[:16]).hex()


def receipt(row):
    _, _, request, major, minor, patch, sha2, sha3 = BODY.unpack(row["body"])
    return dict(request=request.hex(), version=f"{major}.{minor}.{patch}",
                profile="v2", sha512=sha2.hex(), sha3_512=sha3.hex(),
                package_id=package_id((sha2, sha3)), state=row["state"])


def validate(db, body, proof, image):
    policy = _policy(db)
    if len(body) != BODY.size:
        raise Rejected("wrong manifest length")
    target, rule, request, major, minor, patch, sha2, sha3 = BODY.unpack(body)
    if target != policy["target"] or rule != policy["policy_id"]:
        raise Rejected("different target or policy")
    if (not isinstance(image, bytes) or not image or len(image) > IMAGE_LIMIT
            or artifact_hashes(image) != (sha2, sha3)):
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


def _discard_interrupted_write(tmp, image):
    """Only reclaim a regular, single-link prefix of this pending image."""
    try:
        info = tmp.lstat()
    except FileNotFoundError:
        return
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or info.st_size > len(image)
            or not image.startswith(bounded(tmp, len(image)))):
        raise Rejected("unexpected staging file, operator review required")
    tmp.unlink()


def publish(root, digests, image):
    # Called under finish's BEGIN IMMEDIATE. The one pending job owns this
    # reserved slot even across process loss. Never sweep old tmp* names.
    folder = root / "packages"
    path = folder / package_id(digests)
    tmp = folder / f".halveth-{package_id(digests)}.part"
    _discard_interrupted_write(tmp, image)
    if os.path.lexists(path):
        # finish compares both existing and newly published files before activation.
        return
    fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0), 0o600)
    # On error retain the same bounded slot for the next validated retry.
    # Never unlink a newly created name after a successful replacement.
    with os.fdopen(fd, "wb") as stream:
        stream.write(image)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, path)


def _sync_package_directory(folder):
    if os.name == "posix":
        directory = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)


def finish(root, db, request):
    with locked(db):
        db.execute("UPDATE jobs SET state='installing' WHERE id=? AND state='accepted'", (request,))
    with locked(db):
        row = db.execute("SELECT * FROM jobs WHERE id=?", (request,)).fetchone()
        if row["state"] != "installed":
            validate(db, row["body"], row["proof"], row["image"])
            digests = BODY.unpack(row["body"])[-2:]
            publish(root, digests, row["image"])
            # Keep the recoverable DB copy until the file itself has been read back.
            if bounded(root / "packages" / package_id(digests), IMAGE_LIMIT) != row["image"]:
                raise Rejected("stored package differs from approved bytes")
            # ZL-006: a previous rename may have succeeded before directory fsync
            # failed. Every pending attempt must sync the directory before commit,
            # even if publish reused an existing file. Keep the DB copy on error.
            _sync_package_directory(root / "packages")
            db.execute("UPDATE jobs SET state='installed',image=NULL WHERE id=?", (request,))
        else:
            verify_installed(root, row)
        return receipt(db.execute("SELECT * FROM jobs WHERE id=?", (request,)).fetchone())


def verify_installed(root, row):
    digests = BODY.unpack(row["body"])[-2:]
    image = bounded(root / "packages" / package_id(digests), IMAGE_LIMIT)
    if artifact_hashes(image) != digests:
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
        _policy(db)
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
