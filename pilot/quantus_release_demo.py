"""Replay a pinned upstream ARM64 release through an isolated operator station."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
from urllib.request import urlopen

import node_update as u
from demo import signed


ASSET = "quantus-node-v1.0.5-aarch64-unknown-linux-gnu.tar.gz"
RELEASE = "https://github.com/Quantus-Network/chain/releases/download/v1.0.5/" + ASSET
ARCHIVE_HASH = "4d0d1473ec2e093b0aa6d6fc6e9018978770dc63720e06d520304e7a68e2ed24"
BINARY_HASH = "4e7ec1192f5ec9767cd3c45b836dbf4a709d5e5c8b9fa11d29cc23b5b4063c96"
ARCHIVE_BYTES = 28_152_596
TARGET = hashlib.sha256(b"HALVETH/isolated/quantus-linux-arm64/v1").digest()
POLICY = hashlib.sha256(b"HALVETH/public-fixtures/dual-approval/v2").digest()


def release_bytes(path):
    if path:
        image = u.bounded(path, ARCHIVE_BYTES)
    else:
        with urlopen(RELEASE, timeout=60) as response:
            image = response.read(ARCHIVE_BYTES + 1)
    if len(image) != ARCHIVE_BYTES or hashlib.sha256(image).hexdigest() != ARCHIVE_HASH:
        raise u.Rejected("archive differs from pinned Quantus release")
    return image


def inspect_staged(path):
    image = release_bytes(path)
    with tarfile.open(fileobj=io.BytesIO(image), mode="r:gz") as archive:
        members = archive.getmembers()
        if len(members) != 1 or members[0].name != "quantus-node" or not members[0].isreg():
            raise u.Rejected("unexpected archive layout")
        with archive.extractfile(members[0]) as node:
            digest = hashlib.file_digest(node, "sha256").hexdigest()
        if digest != BINARY_HASH:
            raise u.Rejected("embedded binary differs from reference measurement")
        return {"member": members[0].name, "bytes": members[0].size, "sha256": digest}


def must_reject(station, body, proof, image):
    try:
        u.apply(station, body, proof, image)
    except u.Rejected as error:
        if u.status(station) != {"active": None, "pending": None, "completed": 0}:
            raise RuntimeError("rejected update changed station state") from error
        return {"outcome": "rejected", "reason": str(error), "completed": 0}
    raise RuntimeError("station accepted a negative control")


def run(station, image):
    keys, (body, proof, _) = signed(image, TARGET, POLICY, version=(1, 0, 5))
    u.init(station, TARGET, POLICY, keys, allow_test_keys=True)
    changed = bytes([image[0] ^ 1]) + image[1:]
    checks = {
        "changed_byte": must_reject(station, body, proof, changed),
        "missing_slh": must_reject(station, body, proof[:4627], image),
        "missing_ml": must_reject(station, body, proof[4627:], image),
    }
    first = u.apply(station, body, proof, image)
    retry = u.apply(station, body, proof, image)
    status = u.status(station)
    if first != retry or status != {"active": first, "pending": None, "completed": 1}:
        raise RuntimeError("repeat or final state differs from expected single acceptance")
    embedded = inspect_staged(station / "packages" / first["package_id"])
    return {"package": ASSET, "upstream_url": RELEASE, "archive_bytes": len(image),
            "embedded_binary": embedded, "signers": "public local demo fixtures",
            "operation": "stage archive in isolated directory", "checks": checks,
            "first": first, "retry": retry, "completed": status["completed"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="already downloaded official release archive")
    parser.add_argument("--station", type=Path, help="new directory in an existing parent")
    parser.add_argument("--offline", action="store_true", help="use cached Cargo dependencies and --archive")
    options = parser.parse_args()
    if options.offline and not options.archive:
        parser.error("--offline requires --archive")
    if options.station and options.station.exists():
        parser.error("station already exists; choose a fresh directory")
    image = release_bytes(options.archive)
    build = ["cargo", "build", "--release", "--locked", "--bin", "verify_update",
             "--example", "update_fixture", "--target-dir", str(u.PROJECT / "target")]
    if options.offline:
        build.append("--offline")
    subprocess.run(build, cwd=u.PROJECT, check=True)
    station = options.station or Path(tempfile.mkdtemp(prefix="zero-layer-")) / "station"
    result = run(station, image)
    receipt = json.dumps(result, indent=2, ensure_ascii=False) + "\n"
    (station / "receipt.json").write_text(receipt, encoding="utf-8")
    print(receipt, end="")
    print(f"Receipt: {station.resolve() / 'receipt.json'}", file=sys.stderr)


if __name__ == "__main__":
    try:
        main()
    except (OSError, sqlite3.Error, ValueError, tarfile.TarError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
