"""Reproduce the update with inert bytes and public test keys in a new directory."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess

import node_update as u

FIXTURE = u.PROJECT / "target/release/examples" / ("update_fixture.exe" if os.name == "nt" else "update_fixture")
TARGET, POLICY = b"T" * 32, b"P" * 32
IMAGE = b"HALVETH inert node image version 1\n"


def signed(image=IMAGE, target=TARGET, policy=POLICY, request=1, version=(1, 0, 0), signer=None):
    # struct.pack silently pads or truncates fixed-width byte strings.
    if len(target) != 32 or len(policy) != 32:
        raise ValueError("target and policy must be exactly 32 bytes each")
    body = u.BODY.pack(target, policy, request.to_bytes(16, "big"), *version, hashlib.sha256(image).digest())
    command = [FIXTURE] + ([signer] if signer else [])
    output = subprocess.run(command, input=body, capture_output=True, check=True).stdout
    return output[:u.KEY_BYTES], (body, output[u.KEY_BYTES:], image)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("new_directory", type=Path)
    root = parser.parse_args().new_directory
    keys, job = signed()
    u.init(root, TARGET, POLICY, keys, allow_test_keys=True)
    first = u.apply(root, *job)
    second = u.apply(root, *job)
    print(json.dumps(dict(first=first, retry=second, status=u.status(root)), indent=2))
