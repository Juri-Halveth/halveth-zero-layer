"""Fail-closed ZL-004 minimum-version observer for one pinned Quantus DevNet.

Only finalised System.Remarked events from one dedicated issuer order decisions.
The associated certificates remain HALVETH dual-signed. An independently
controlled local node and its RPC endpoint are explicit trust assumptions.
"""
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import time
from urllib.request import Request, urlopen

import node_update as u


FLOOR = struct.Struct(">8s32s32s32s32sQIII64s")
MAGIC = b"HZL4MIN\0"
MARKER = b"HALVETH-ZL004-V1:"
EVENTS_KEY = "0x26aa394eea5630e07c48ae0c9558cef780d41e5e16056765bc8461851072c9d7"
EVENT = re.compile(r"System\(Remarked\s*\{\s*sender:\s*(qz[1-9A-HJ-NP-Za-km-z]+),\s*hash:\s*(0x[0-9a-fA-F]{64})\s*\}\)")
ADDRESS = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


class ChainHold(u.Rejected):
    pass


def _hex(value, size):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-fA-F]{%d}" % (2 * size), value):
        raise ChainHold("invalid pinned chain or policy hex")
    return bytes.fromhex(value)


def ss58_account(address):
    """Decode and checksum the pinned two-byte-prefix AccountId32 address."""
    number = 0
    for char in address:
        if char not in ADDRESS:
            raise ChainHold("invalid issuer address")
        number = number * 58 + ADDRESS.index(char)
    raw = number.to_bytes((number.bit_length() + 7) // 8, "big")
    raw = b"\0" * (len(address) - len(address.lstrip("1"))) + raw
    if len(raw) != 36:
        raise ChainHold("issuer address length differs")
    checksum = hashlib.blake2b(b"SS58PRE" + raw[:-2], digest_size=64).digest()[:2]
    if raw[-2:] != checksum:
        raise ChainHold("issuer address checksum differs")
    return raw[2:34]


def certificate(body, proof, keys, *, genesis, group, target, policy):
    if len(body) != FLOOR.size or len(proof) != u.SIGNATURE_BYTES:
        raise ChainHold("minimum-version certificate length differs")
    magic, g, gp, t, p, sequence, major, minor, patch, previous = FLOOR.unpack(body)
    if (magic, g, gp, t, p) != (MAGIC, genesis, group, target, policy):
        raise ChainHold("minimum-version certificate scope differs")
    binary = u.PROJECT / "target/release" / ("verify_floor.exe" if u.os.name == "nt" else "verify_floor")
    result = subprocess.run([binary], input=keys + body + proof, capture_output=True, timeout=30)
    if result.returncode:
        raise ChainHold("HALVETH minimum-version dual signature rejected")
    cert = body + proof
    digest = hashlib.sha512(cert).digest()
    remark = MARKER + digest.hex().encode("ascii")
    event_hash = hashlib.blake2b(remark, digest_size=32).hexdigest()
    return dict(binary=cert, digest=digest, remark=remark, event_hash=event_hash,
                sequence=sequence, version=(major, minor, patch), previous=previous)


class Rpc:
    def __init__(self, url):
        if not re.fullmatch(r"http://127\.0\.0\.1:[0-9]{2,5}", url):
            raise ChainHold("RPC must be local loopback")
        self.url = url
        self.counter = 0

    def call(self, method, params=()):
        self.counter += 1
        data = json.dumps({"jsonrpc": "2.0", "id": self.counter,
                           "method": method, "params": list(params)}).encode()
        try:
            with urlopen(Request(self.url, data=data, headers={"Content-Type": "application/json"}), timeout=8) as response:
                raw = response.read(1048577)
            if len(raw) > 1048576:
                raise ChainHold("Quantus RPC response exceeds local bound")
            result = json.loads(raw)
        except Exception as error:
            raise ChainHold("Quantus RPC unavailable") from error
        if result.get("id") != self.counter or "error" in result or "result" not in result:
            raise ChainHold("Quantus RPC response invalid")
        return result["result"]


def _header(rpc, block_hash):
    row = rpc.call("chain_getHeader", [block_hash])
    if not isinstance(row, dict) or not re.fullmatch(r"0x[0-9a-fA-F]+", row.get("number", "")):
        raise ChainHold("missing chain header")
    return int(row["number"], 16), row["parentHash"]


def _remarks(cli, block_hash, ws_url):
    result = subprocess.run([str(cli), "events", "--block-hash", block_hash,
                             "--pallet", "System", "--node-url", ws_url],
                            capture_output=True, text=True, timeout=30)
    if result.returncode or "Block Events:" not in result.stdout or "Summary:" not in result.stdout:
        raise ChainHold("Quantus event decoding incomplete")
    lines = result.stdout.splitlines()
    marked = [line for line in lines if "System.Remarked" in line]
    decoded = EVENT.findall(result.stdout)
    if len(marked) != len(decoded):
        raise ChainHold("Quantus Remarked event format differs")
    return [(sender, event_hash.lower()) for sender, event_hash in decoded]


def observe(rpc, cli, ws_url, *, genesis, issuer, group, target, policy, keys,
            catalog, progress_wait=8.0, max_finality_gap=512):
    """Return a bounded trusted view or raise ChainHold. Never infer freshness from RPC agreement."""
    if rpc.call("system_chain") != "Quantus DevNet":
        raise ChainHold("wrong chain name")
    health = rpc.call("system_health")
    if health != {"peers": 0, "isSyncing": False, "shouldHavePeers": False}:
        raise ChainHold("isolated development-node health differs")
    if rpc.call("chain_getBlockHash", [0]).lower() != "0x" + genesis.hex():
        raise ChainHold("wrong genesis")
    first_best = rpc.call("chain_getHeader")
    if not first_best or not isinstance(first_best.get("number"), str):
        raise ChainHold("missing best head")
    deadline = time.monotonic() + progress_wait
    while True:
        time.sleep(min(0.5, max(0, deadline - time.monotonic())))
        last_best = rpc.call("chain_getHeader")
        if int(last_best["number"], 16) > int(first_best["number"], 16):
            break
        if time.monotonic() >= deadline:
            raise ChainHold("no fresh block progression observed")
    final_hash = rpc.call("chain_getFinalizedHead")
    final_number, _ = _header(rpc, final_hash)
    best_number = int(last_best["number"], 16)
    if final_number > best_number or best_number - final_number > max_finality_gap:
        raise ChainHold("finality lag outside bounded devchain policy")
    issuer_raw = ss58_account(issuer)
    parsed = [certificate(item[:FLOOR.size], item[FLOOR.size:], keys,
                          genesis=genesis, group=group, target=target, policy=policy)
              for item in catalog]
    by_hash = {item["event_hash"]: item for item in parsed}
    if len(by_hash) != len(parsed):
        raise ChainHold("duplicate floor certificate catalog")
    previous_hash = "0x" + genesis.hex()
    sequence, previous_cert, minimum = 0, bytes(64), (0, 0, 0)
    seen = []
    for number in range(1, best_number + 1):
        block_hash = rpc.call("chain_getBlockHash", [number])
        if not isinstance(block_hash, str):
            raise ChainHold("incomplete canonical block range")
        header_number, parent = _header(rpc, block_hash)
        if header_number != number or parent.lower() != previous_hash.lower():
            raise ChainHold("chain history continuity differs")
        previous_hash = block_hash
        runtime = rpc.call("state_getRuntimeVersion", [block_hash])
        if not isinstance(runtime, dict) or (
                runtime.get("specVersion"), runtime.get("transactionVersion")) != (153, 6):
            raise ChainHold("unpinned DevNet runtime in observed history")
        event_bytes = rpc.call("state_getStorage", [EVENTS_KEY, block_hash])
        # System.Events is ValueQuery in this pinned runtime: absent storage
        # represents an empty event vector. The successful runtime-state read
        # above distinguishes this from an unavailable historical state.
        if event_bytes is None:
            continue
        if not isinstance(event_bytes, str) or not event_bytes.startswith("0x"):
            raise ChainHold("event storage missing")
        if issuer_raw.hex() not in event_bytes.lower():
            continue
        for sender, event_hash in _remarks(cli, block_hash, ws_url):
            if sender != issuer:
                continue
            if number > final_number:
                raise ChainHold("issuer publication is not finalised")
            item = by_hash.get(event_hash.removeprefix("0x"))
            if item is None:
                raise ChainHold("issuer publication absent from certificate catalog")
            if item["sequence"] != sequence + 1 or item["previous"] != previous_cert:
                raise ChainHold("minimum-version journal sequence or predecessor differs")
            if item["version"] < minimum:
                raise ChainHold("minimum-version downgrade in journal")
            sequence += 1
            previous_cert = item["digest"]
            minimum = item["version"]
            seen.append(dict(block=number, certificate=item["digest"].hex(), version=".".join(map(str, minimum))))
    if rpc.call("chain_getBlockHash", [final_number]).lower() != final_hash.lower():
        raise ChainHold("finalised head changed during read")
    if len(seen) != len(parsed):
        raise ChainHold("certificate catalog contains unpublished entries")
    return dict(minimum=minimum, sequence=sequence, finalized=final_number,
                best=best_number, genesis=genesis.hex(), seen=seen,
                observed_at=time.time())


def require_version(view, body):
    version = u.BODY.unpack(body)[3:6]
    if version < tuple(view["minimum"]):
        raise ChainHold("package version below finalised HALVETH minimum")
