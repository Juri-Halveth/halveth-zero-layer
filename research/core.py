"""Time the same Rust function in prebuilt v1 and v2 on a fixed public fixture."""
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import subprocess

from compare import load_profile, paired, require


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("v1", "v2", "core1", "core2"):
        parser.add_argument("--" + name, type=Path, required=True)
    opt = parser.parse_args()
    cases, proofs = [], {}
    image = bytes(range(256)) * 4096
    for name, size, root, core in (("v1", 124, opt.v1, opt.core1), ("v2", 220, opt.v2, opt.core2)):
        demo = load_profile(root.resolve(), name, size)
        keys, (body, proof, _) = demo.signed(image)
        demo.u.check_proof(keys, body, proof)
        frame = keys + body + proof
        # The measurement binary itself must also reject a damaged signature.
        damaged = frame[:-1] + bytes([frame[-1] ^ 1])
        cmd = [core.resolve()]
        bad = subprocess.run(cmd, input=damaged, capture_output=True, timeout=30)
        require(bad.returncode == 1 and b"verification failed" in bad.stderr, name)
        proofs[name] = dict(proof_sha256=hashlib.sha256(proof).hexdigest(),
                            harness_sha256=hashlib.sha256(core.read_bytes()).hexdigest(),
                            damaged_exit=bad.returncode)
        cases.append((name, cmd, frame))
    start = datetime.datetime.now(datetime.timezone.utc).isoformat()
    rows = []
    for n in range(20):
        row = {}
        for name, cmd, frame in (cases if n % 2 == 0 else reversed(cases)):
            p = subprocess.run(cmd, input=frame, capture_output=True, check=True, timeout=30)
            row[name] = int(p.stdout)
        rows.append(row)
    print(json.dumps(dict(start=start, stop=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                          checks=proofs, warmups_per_sample=8, calls_per_sample=128,
                          samples_ns=rows, wall=paired(rows, "v1", "v2", 128)), indent=2))


if __name__ == "__main__":
    main()
