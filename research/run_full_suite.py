"""Run and hash every local v2 integration test log on one native platform."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import time

SOURCE = Path(__file__).resolve().parents[1]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main(output, v2, v3):
    output, v2, v3 = (Path(value).resolve() for value in (output, v2, v3))
    output.mkdir(parents=True, exist_ok=False)
    executable = "verify_update.exe" if os.name == "nt" else "verify_update"
    jobs = [
        ("rust-test", ["cargo", "test", "--frozen", "--release"], 300),
        ("rust-binaries-examples", ["cargo", "build", "--frozen", "--release", "--bins", "--examples"], 300),
        ("station-regression", [sys.executable, "-B", "pilot/test_node_update.py"], 180),
        ("revocation", [sys.executable, "-B", "pilot/test_revocation.py"], 180),
        ("integrated-unit", [sys.executable, "-B", "pilot/test_integrated_station.py"], 180),
        ("zl004-offline-model", [sys.executable, "-B", "research/zl004_offline_model.py"], 60),
        ("migration-2-to-3", [sys.executable, "-B", "research/migration_v2_to_v3/test_migration.py",
                              "--old", str(v2), "--new", str(v3),
                              "--new-verifier", str(v3 / "target/release" / executable)], 180),
        ("migration-3-to-4-and-chain", [sys.executable, "-B", "research/migration_v3_to_v4/test_migration.py",
                                        "--v3", str(v3), "--v2-source",
                                        str(v2 / "pilot/node_update.py")], 180),
    ]
    results = []
    for name, command, limit in jobs:
        logfile = output / (name + ".log")
        start = time.monotonic()
        started = datetime.now(timezone.utc).isoformat()
        try:
            with logfile.open("wb") as stream:
                result = subprocess.run(command, cwd=SOURCE, stdout=stream,
                                        stderr=subprocess.STDOUT, timeout=limit)
            code = result.returncode
        except subprocess.TimeoutExpired:
            code = "TIMEOUT"
        duration = round(time.monotonic() - start, 3)
        content = logfile.read_text(encoding="utf-8", errors="replace")
        row = dict(name=name, command=command, exit_code=code, started_at=started,
                   duration_seconds=duration, log_sha256=sha(logfile),
                   log_bytes=logfile.stat().st_size,
                   python_test_counts=re.findall(r"Ran (\d+) tests?", content),
                   skipped=re.findall(r"skipped=(\d+)", content))
        results.append(row)
        print(json.dumps({"name": name, "exit_code": code,
                          "duration_seconds": duration}), flush=True)
        if code != 0:
            break
    receipt = {"schema": "halveth-v2-full-suite-receipt-v1",
               "platform": platform.platform(), "python": sys.version.split()[0],
               "source": str(SOURCE), "results": results,
               "all_passed": len(results) == len(jobs) and all(r["exit_code"] == 0 for r in results)}
    (output / "receipt.json").write_text(json.dumps(receipt, sort_keys=True, indent=2),
                                           encoding="utf-8")
    if not receipt["all_passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    parser.add_argument("--v2", required=True)
    parser.add_argument("--v3", required=True)
    args = parser.parse_args()
    main(args.output, args.v2, args.v3)
