"""Compare trusted, prebuilt v1 and v2 trees with real, public fixture keys."""
import argparse
import datetime
import hashlib
import importlib.util
import json
from pathlib import Path
import platform
import sqlite3
import ssl
import statistics
import subprocess
import sys
import tempfile
import time


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def load_profile(root, name, size):
    u = module(root / "pilot/node_update.py", name + "_update")
    # Each demo retains the actual installer from its own tree.
    sys.modules["node_update"] = u
    try:
        demo = module(root / "pilot/demo.py", name + "_demo")
    finally:
        del sys.modules["node_update"]
    require(demo.u is u and u.BODY.size == size, "unexpected profile")
    return demo


def fingerprints(demo):
    files = [demo.u.VERIFY, demo.FIXTURE, Path(demo.u.__file__), Path(demo.__file__)]
    return {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in files}


def expect_rejected(u, operation, *args):
    try:
        operation(*args)
    except u.Rejected as error:
        return str(error)
    raise RuntimeError("unexpected acceptance")


def cross_tests(profiles, keys, jobs):
    evidence = {}
    with tempfile.TemporaryDirectory() as temp:
        stations = [Path(temp) / p for p in ("old", "new")]
        for d, root in zip(profiles, stations):
            d.u.init(root, d.TARGET, d.POLICY, keys, allow_test_keys=True)
        for i, d in enumerate(profiles):
            u, root = d.u, stations[i]
            body, proof, image = jobs[i]
            foreign_body, foreign_proof, _ = jobs[1-i]
            require(body[:92] == foreign_body[:92], "metadata differs")
            require(proof != foreign_proof, "unexpected proof equality")
            outcomes = {}
            cases = [
                ("native", body, proof, b""),
                ("other_frame", foreign_body, foreign_proof, b"invalid length"),
                ("other_proof", body, foreign_proof, b"approval rejected"),
                ("other_ml", body, foreign_proof[:4627] + proof[4627:], b"approval rejected"),
                ("other_slh", body, proof[:4627] + foreign_proof[4627:], b"approval rejected"),
            ]
            for name, manifest, signatures, expected in cases:
                p = subprocess.run([u.VERIFY], input=keys + manifest + signatures,
                                   timeout=30, capture_output=True)
                require(p.returncode == (1 if expected else 0)
                        and expected in p.stderr and not p.stdout, name)
                outcomes[name] = p.returncode
            outcomes["foreign_apply"] = expect_rejected(u, u.apply, root, *jobs[1-i])
            require(u.status(root) == dict(active=None, pending=None, completed=0), "state changed")
            require(not list((root / "packages").iterdir()), "unexpected file")
            first = u.apply(root, body, proof, image)
            require(first == u.apply(root, *jobs[i]), "retry differs")
            other = stations[1-i]
            for fn, args in [(u.status, ()), (u.recover, ()), (u.apply, jobs[i])]:
                outcomes["other_station_" + fn.__name__] = expect_rejected(u, fn, other, *args)
            outcomes["frame_bytes"] = len(keys + body + proof)
            outcomes["body_hex"] = body.hex()
            outcomes["proof_sha256"] = hashlib.sha256(proof).hexdigest()
            evidence["v" + str(i+1)] = outcomes
        for d, root in zip(profiles, stations):
            status = d.u.status(root)
            require(status["completed"] == 1 and status["active"]["version"] == "1.0.0"
                    and status["pending"] is None, "foreign station altered")
    return evidence


def distribution(values):
    q1, median, q3 = statistics.quantiles(values, n=4, method="inclusive")
    return dict(p25_ns=q1, median_ns=median, p75_ns=q3)


def paired(rows, left, right, loops):
    a = [r[left] / loops for r in rows]
    b = [r[right] / loops for r in rows]
    return dict(v1=distribution(a), v2=distribution(b),
                delta_ns=statistics.median(y - x for x, y in zip(a, b)),
                ratio=statistics.median(b) / statistics.median(a))


def hash_timing(v2, data):
    routines = dict(v1=lambda: hashlib.sha256(data).digest(),
                    v2=lambda: v2.u.artifact_hashes(data),
                    sha512=lambda: hashlib.sha512(data).digest(),
                    sha3_512=lambda: hashlib.sha3_512(data).digest())
    require(routines["v2"]() == (routines["sha512"](), routines["sha3_512"]()), "hash pair")
    loops = max(1, (1 << 20) // len(data))
    wall, cpu = [], []
    for n in range(-2, 12):
        # Balance each pair's order and alternate which pair goes first.
        order = ["v1", "v2", "sha512", "sha3_512"]
        if n % 2:
            order = [order[1], order[0], order[3], order[2]]
        if n % 4 >= 2:
            order = order[2:] + order[:2]
        row, use = {}, {}
        for label in order:
            fn = routines[label]
            start_cpu = time.process_time_ns()
            start = time.perf_counter_ns()
            for _ in range(loops):
                fn()
            row[label] = time.perf_counter_ns() - start
            use[label] = time.process_time_ns() - start_cpu
        if n >= 0:
            wall.append(row)
            cpu.append(use)
    return dict(bytes=len(data), calls_per_sample=loops, samples_ns=wall,
                process_cpu_samples_ns=cpu, wall=paired(wall, "v1", "v2", loops),
                components={k: distribution([r[k] / loops for r in wall])
                            for k in ("sha512", "sha3_512")})


def operations(profiles, keys, jobs, action, pairs):
    rows = []
    for n in range(-2, pairs):
        row = {}
        for i in ((0, 1) if n % 2 == 0 else (1, 0)):
            d = profiles[i]
            u = d.u
            body, proof, image = jobs[i]
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp) / "station"
                if action == "apply":
                    u.init(root, d.TARGET, d.POLICY, keys, allow_test_keys=True)
                start = time.perf_counter_ns()
                if action == "apply":
                    receipt = u.apply(root, body, proof, image)
                elif action == "verify":
                    u.check_proof(keys, body, proof)
                elif action == "fixture":
                    public, job = d.signed(image)
                else:
                    raise ValueError(action)
                row["v" + str(i+1)] = time.perf_counter_ns() - start
                if action == "apply":
                    require(u.status(root) == dict(active=receipt, pending=None, completed=1),
                            "invalid install")
                elif action == "fixture":
                    require(public == keys and job[0] == body and job[2] == image, "fixture")
                    u.check_proof(keys, job[0], job[1])
        if n >= 0:
            rows.append(row)
    return dict(bytes=len(jobs[0][2]), samples_ns=rows, wall=paired(rows, "v1", "v2", 1))


def count_duplicates(demo):
    # Finite consistency check only. No inference about security strength.
    seen = {key: set() for key in ("sha256", "sha512", "sha3_512", "pair")}
    count = 8192
    for i in range(count):
        data = b"HALVETH/experiment/" + i.to_bytes(4, "big")
        a, b = demo.u.artifact_hashes(data)
        for bucket, item in zip(seen.values(), (hashlib.sha256(data).digest(), a, b, (a, b))):
            bucket.add(item)
    return dict(inputs=count, duplicate_outputs={k: count-len(v) for k, v in seen.items()})


def utc():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--v1", type=Path, required=True)
    parser.add_argument("--v2", type=Path, required=True)
    args = parser.parse_args()
    result = dict(start=utc(), platform=platform.system(), machine=platform.machine(),
                  python=platform.python_version(), openssl=ssl.OPENSSL_VERSION,
                  sqlite=sqlite3.sqlite_version, clock=time.get_clock_info("perf_counter").implementation,
                  warmup_pairs=2)
    v1 = load_profile(args.v1.resolve(), "v1", 124)
    v2 = load_profile(args.v2.resolve(), "v2", 220)
    result["files"] = dict(v1=fingerprints(v1), v2=fingerprints(v2))
    image = bytes(range(256)) * 4096
    k1, job1 = v1.signed(image)
    k2, job2 = v2.signed(image)
    require(k1 == k2 and job1[2] == job2[2] == image, "different inputs")
    require(job1[0][92:] == hashlib.sha256(image).digest(), "v1 reference")
    require(job2[0][92:] == b"".join(v2.u.artifact_hashes(image)), "v2 reference")
    inputs = ((v1, v2), k1, (job1, job2))
    result["controls"] = cross_tests(*inputs)
    result["finite"] = count_duplicates(v2)
    result["hash"] = [hash_timing(v2, bytes(range(256)) * (size // 256))
                      for size in (4096, 1 << 20, 16 << 20, 64 << 20)]
    for action, pairs in (("verify", 30), ("fixture", 8), ("apply", 16)):
        result[action] = operations(*inputs, action, pairs)
    result["stop"] = utc()
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
