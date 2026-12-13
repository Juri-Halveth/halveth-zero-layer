# Reproduce the HALVETH v2 Quantus DevNet demo

Run the two station models against one fresh local Quantus node. Watch both install
1.0.0, wait for a signed minimum of 1.0.1 to finalize, then see the old release
rejected and the new one accepted. The package is inert. The tests use public,
deterministic signing keys. Anyone can reproduce these signatures.

The demo exercises the [original scenario](../zl004_devchain_integration.py)
and [observer](../../pilot/quantus_floor.py) from
`45fd1710c62d287b084dc8d357644594c63e6cc8`. HALVETH authorizes each minimum
with ML-DSA-87 and SLH-DSA-SHA2-256s. A dedicated Quantus development account
publishes an ASCII reference to the certificate via `System.remark_with_event`.
The chain orders that reference. Both station directories read the same local
catalog of complete, independently verifiable certificates.

The hosted Linux CI job explicitly selects Docker with networking disabled.
It imports an empty local filesystem layout and mounts the runner tools and
scenario read-only. The process runs as the runner user with all capabilities
dropped, a temporary home and a writable evidence directory. Both launchers
check for loopback as the sole interface before starting the same scenario.
Local runs use Bubblewrap. Isolation failures stop the test.

## Requirements

Use a disposable Linux x86-64 environment with a native Linux filesystem,
Python 3.11 or later including SQLite, Rustup, Bash, GNU core utilities,
curl, tar, patch, a C/C++ toolchain, make, Perl, pkg-config, CA certificates
and Bubblewrap with working unprivileged user and network namespaces.
The recorded run used Ubuntu 26.04 under WSL2. Put the output directories on
ext4. Windows mounted drives under WSL may lack the required rename operation.
Use a normal user. If namespace setup fails, stop and use a compatible test
environment. The script has no mode that connects to an existing RPC.

## Run from the repository root

The first stage needs network access for public tools and dependencies.
Keep the same shell for both stages. Use an ordinary Cargo target directory.

```bash
set -euo pipefail
lab=$(mktemp -d)
printf 'Lab directory %s\n' "$lab"
rustup toolchain install 1.97.0 --profile minimal
rustup toolchain install 1.93.0 --profile minimal
cargo +1.97.0 build --release --locked --bins --examples
bash research/devnet/prepare.sh "$lab/tools"
```

[prepare.sh](prepare.sh) verifies SHA-256 for the
[Quantus node v1.0.10](https://github.com/Quantus-Network/chain/releases/tag/v1.0.10),
[CLI v2.3.0 reader](https://github.com/Quantus-Network/quantus-cli/releases/tag/v2.3.0)
and [CLI source](https://github.com/Quantus-Network/quantus-cli/tree/v2.3.0)
before extraction. For cached archives, pass their directory as a second
argument. The three filenames are specified in the script. Cargo also needs
its dependencies cached for an offline build.

The stock CLI provides the event reader. For the publisher, the build applies
the existing [local CLI patch](../quantus-cli-remark-with-event.patch) for the
event-emitting call and vendored OpenSSL. The matching [lockfile patch](cli-lock.patch)
pins the build dependency. The node binary is used as distributed.
The CLI reports tested runtime versions up to 149. This scenario checks
DevNet runtime 153 with transaction version 6. Other runtimes are outside scope.

```bash
bash research/devnet/run.sh "$lab/tools" "$lab/results"
python3 -m json.tool "$lab/results/run/evidence.json"
```

[run.sh](run.sh) creates an empty result directory and a network namespace
containing only loopback. A temporary home holds the CLI's public development
fixtures. The fresh `--dev` node uses an ephemeral archive database and RPC on
port 9945. The offline case uses an unserved loopback port. The host wallet,
host RPC and production data are outside this namespace. The scenario waits
up to 900 seconds for finalization. The outer timeout is 25 minutes.
A normal exit stops the test node. The temporary home and node state disappear
with the namespace. Logs, demonstration station files and evidence remain
in the result directory. Use a new result directory for each run.

## What to check

| Evidence inside the result directory | Expected observation |
| --- | --- |
| `run/evidence.json` | 16 ordered records. Both model stations first install 1.0.0. |
| `published`, `included`, `unfinalized_hold`, `finalized` | The publisher submits the reference. The station holds while it is unfinalized. Finalized height reaches or exceeds inclusion. |
| `trusted_view` | Sequence 1 and minimum `[1, 0, 1]` for the pinned group and policy. |
| `pc_old_rejected`, `pi_old_rejected`, `pc_new_installed`, `pi_new_installed` | Both stations reject the old version and accept 1.0.1. |
| `reset_old_rejected`, `open_old_finish_rejected` | A fresh station and a previously accepted old request both respect the new minimum. |
| `revoked_open_rejected`, `offline_new_hold` | A locally revoked request cannot finish. A disconnected station cannot accept a new installation. |
| `chain-proof.json` | The node's inclusion header, extrinsics, event storage, decoded issuer, certificate, final head and observed minimum. |
| `timing-before.jsonl`, `timing-after.jsonl` | Three complete observer samples each. See [scan cost](COST.md). |

A successful run ends with exit code zero after the final three measurements.
Height, timestamps and processing times vary. The scenario explicitly requires a
pre-finality observation. If a timeout or an unexpected decision occurs, use
`scenario.log` and `node.log` to identify the last observed stage. A partial
record is insufficient to claim success.

## Verify the certificate reference

```bash
python3 - "$lab/results" <<'PY'
import hashlib, json, pathlib, sys
root = pathlib.Path(sys.argv[1])
proof = json.loads((root / "chain-proof.json").read_text())
cert = (root / "run/certificates/0001.floor").read_bytes()
digest = hashlib.sha512(cert).hexdigest()
remark = "HALVETH-ZL004-V1:" + digest
event = "0x" + hashlib.blake2b(remark.encode("ascii"), digest_size=32).hexdigest()
checks = (len(cert) == 34639, cert.hex() == proof["certificate_hex"],
          digest == proof["certificate_sha512"], remark == proof["remark_ascii"],
          [proof["issuer"], event] in proof["decoded_remarks"],
          proof["finalized_head_number"] >= proof["inclusion_number"],
          proof["verified_view"]["minimum"] == [1, 0, 1])
if not all(checks):
    raise SystemExit("inconsistent evidence")
print("Certificate reference and recorded issuer event agree")
PY
```

This last check compares the saved records. During the run the Rust verifier
checks the two HALVETH signatures. The observer relies on the operator's local
node and CLI for chain data and finality. The captured RPC responses cannot
independently prove consensus or global freshness. Both models run on the same
host. Distribution of certificates, remote revocations and atomic ordering
across machines remain open. No mainnet endpoint or production key is required.
