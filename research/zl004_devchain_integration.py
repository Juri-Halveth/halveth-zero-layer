"""Run the bounded HALVETH v2 integration scenario on an isolated local Quantus DevNet.

Run only against a separately started, operator-owned `quantus-node --dev`.
The publisher wrapper must bind the public crystal_alice development wallet.
"""
from contextlib import closing
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pilot"))
import demo
import integrated_station as station
import node_update as u
import quantus_floor as q

GENESIS = bytes.fromhex("f4fb8ac3b04539983545f3fa7ca6ead1dd22093b6b9b0506ea3bfd25f3894cc3")
ISSUER = "qzk1Nxai3dZD9Cn5kwGcgL6mKxsfxwqdis7kDQJ52aJS2vSn7"
GROUP = b"HALVETH-DEVCHAIN-ZL004".ljust(32, b"\0")


def record(message, **values):
    row = {"event": message, "at": time.time(), **values}
    print("ZL004_E2E " + json.dumps(row, sort_keys=True), flush=True)
    return row


def expect_hold(label, action, records, contains=None):
    try:
        action()
    except q.ChainHold as error:
        if contains and contains not in str(error):
            raise AssertionError(f"{label}: wrong HOLD reason: {error}") from error
        records.append(record(label, result="HOLD", reason=str(error)))
    else:
        raise AssertionError(f"{label}: unexpectedly allowed")


def main(run_dir, publisher, reader, rpc_url="http://127.0.0.1:9945", ws_url="ws://127.0.0.1:9945"):
    run_dir, publisher, reader = Path(run_dir), Path(publisher), Path(reader)
    if run_dir.exists():
        raise FileExistsError(run_dir)
    run_dir.mkdir(parents=True)
    catalog_dir = run_dir / "certificates"
    catalog_dir.mkdir()
    records = []
    config = {"schema": "halveth-zl004-devchain-v1", "rpc": rpc_url, "ws": ws_url,
              "cli": str(reader.resolve()), "genesis": GENESIS.hex(),
              "issuer": ISSUER, "group": GROUP.hex(),
              "certificates": str(catalog_dir.resolve())}
    config_file = run_dir / "devchain-policy.json"
    config_file.write_text(json.dumps(config, sort_keys=True), encoding="utf-8")
    rpc = q.Rpc(rpc_url)
    if rpc.call("chain_getBlockHash", [0]) != "0x" + GENESIS.hex():
        raise q.ChainHold("real DevNet genesis differs")
    keys, old = demo.signed(b"inert version 1.0.0\n", request=401,
                            version=(1, 0, 0))
    new_keys, new = demo.signed(b"inert version 1.0.1\n", request=402,
                               version=(1, 0, 1))
    assert keys == new_keys
    pc, pi, pending, reset, offline = (run_dir / name for name in
                                       ("pc-model", "pi-model", "pending-model", "reset-model", "offline-model"))
    for path in (pc, pi, pending):
        station.create(path, demo.TARGET, demo.POLICY, keys, config_file, allow_test_keys=True)
    for label, path in (("pc_initial", pc), ("pi_initial", pi)):
        result = u.apply(path, *old, gate=station.gate_for(path))
        if result["version"] != "1.0.0":
            raise AssertionError("initial install differs")
        records.append(record(label, result="installed", receipt=result))
    with closing(u.connect(pending)) as db:
        open_request = u.accept(pending, db, *old, gate=station.gate_for(pending))
    records.append(record("pending_before_publication", request=open_request.hex()))
    floor_body = q.FLOOR.pack(q.MAGIC, GENESIS, GROUP, demo.TARGET, demo.POLICY,
                              1, 1, 0, 1, bytes(64))
    signed = subprocess.run([ROOT / "target/release/examples/floor_fixture"],
                            input=floor_body, capture_output=True, check=True, timeout=30).stdout
    if signed[:u.KEY_BYTES] != keys:
        raise AssertionError("floor signer keys differ from station policy")
    proof = signed[u.KEY_BYTES:]
    cert = q.certificate(floor_body, proof, keys, genesis=GENESIS, group=GROUP,
                         target=demo.TARGET, policy=demo.POLICY)
    before_best = int(rpc.call("chain_getHeader")["number"], 16)
    submitted = subprocess.run([str(publisher), "call", "--pallet", "System",
                                "--call", "remark_with_event", "--args",
                                json.dumps([cert["remark"].decode("ascii")]),
                                "--from", "crystal_alice", "--wait-for-transaction",
                                "--node-url", ws_url], input="\n", capture_output=True,
                               text=True, timeout=60)
    if submitted.returncode or "Transaction" not in submitted.stdout:
        raise AssertionError("DevNet publication failed: " + submitted.stdout + submitted.stderr)
    (catalog_dir / "0001.floor").write_bytes(cert["binary"])
    records.append(record("published", transaction_output=submitted.stdout.strip(),
                          certificate_sha512=cert["digest"].hex(),
                          remark_event_hash=cert["event_hash"]))
    issuer_raw = q.ss58_account(ISSUER).hex()
    inclusion = None
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline and inclusion is None:
        best = int(rpc.call("chain_getHeader")["number"], 16)
        for number in range(before_best + 1, best + 1):
            block_hash = rpc.call("chain_getBlockHash", [number])
            events = rpc.call("state_getStorage", [q.EVENTS_KEY, block_hash])
            if isinstance(events, str) and issuer_raw in events.lower():
                if (ISSUER, "0x" + cert["event_hash"]) in q._remarks(reader, block_hash, ws_url):
                    inclusion = number
                    break
        if inclusion is None:
            time.sleep(2)
    if inclusion is None:
        raise AssertionError("signed Remarked event not found in canonical best chain")
    records.append(record("included", block=inclusion))
    expect_hold("unfinalized_hold", lambda: station.gate_for(pc)(new[0]),
                records, "not finalised")
    deadline = time.monotonic() + 900
    while True:
        final_hash = rpc.call("chain_getFinalizedHead")
        final_number, _ = q._header(rpc, final_hash)
        if final_number >= inclusion:
            break
        if time.monotonic() >= deadline:
            raise TimeoutError("DevNet publication did not finalize")
        if int(time.monotonic()) % 30 == 0:
            record("awaiting_finality", finalized=final_number, inclusion=inclusion)
        time.sleep(5)
    records.append(record("finalized", finalized=final_number, block=inclusion))
    view = q.observe(q.Rpc(rpc_url), reader, ws_url, genesis=GENESIS, issuer=ISSUER,
                     group=GROUP, target=demo.TARGET, policy=demo.POLICY,
                     keys=keys, catalog=[cert["binary"]])
    if tuple(view["minimum"]) != (1, 0, 1) or view["sequence"] != 1:
        raise AssertionError("finalized minimum differs")
    records.append(record("trusted_view", view=view))
    for label, path in (("pc_old_rejected", pc), ("pi_old_rejected", pi)):
        expect_hold(label, lambda path=path: u.apply(path, *old, gate=station.gate_for(path)),
                    records, "below")
    for label, path in (("pc_new_installed", pc), ("pi_new_installed", pi)):
        result = u.apply(path, *new, gate=station.gate_for(path))
        if result["version"] != "1.0.1":
            raise AssertionError(label)
        records.append(record(label, result="installed", receipt=result))
    station.create(reset, demo.TARGET, demo.POLICY, keys, config_file, allow_test_keys=True)
    expect_hold("reset_old_rejected", lambda: u.apply(reset, *old, gate=station.gate_for(reset)),
                records, "below")
    with closing(u.connect(pending)) as db:
        expect_hold("open_old_finish_rejected", lambda: u.finish(pending, db, open_request,
                    gate=station.gate_for(pending)), records, "below")
    # A separate live open approval is revoked before its local completion.
    with closing(u.connect(reset)) as db:
        request = u.accept(reset, db, *new, gate=station.gate_for(reset))
    revoked = subprocess.run([ROOT / "target/release/examples/revoke_fixture"],
                             input=new[0], capture_output=True, check=True, timeout=30).stdout[u.KEY_BYTES:]
    u.revoke(reset, new[0], revoked)
    with closing(u.connect(reset)) as db:
        try:
            u.finish(reset, db, request, gate=station.gate_for(reset))
        except u.Rejected as error:
            records.append(record("revoked_open_rejected", reason=str(error)))
        else:
            raise AssertionError("revoked open approval completed")
    # Disconnected model: same pinned genesis and certificates, unavailable loopback endpoint.
    offline_config = dict(config, rpc="http://127.0.0.1:19945")
    offline_file = run_dir / "offline-policy.json"
    offline_file.write_text(json.dumps(offline_config, sort_keys=True), encoding="utf-8")
    station.create(offline, demo.TARGET, demo.POLICY, keys, offline_file, allow_test_keys=True)
    expect_hold("offline_new_hold", lambda: u.apply(offline, *new,
                gate=station.gate_for(offline)), records, "unavailable")
    result = {"schema": "halveth-zl004-devchain-e2e-v1", "records": records,
              "genesis": GENESIS.hex(), "issuer": ISSUER, "group": GROUP.hex()}
    output = run_dir / "evidence.json"
    output.write_text(json.dumps(result, sort_keys=True, indent=2), encoding="utf-8")
    record("complete", evidence=str(output), checks=len(records))


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit("usage: zl004_devchain_integration.py RUN_DIR PUBLISHER_WRAPPER READER_WRAPPER")
    main(*sys.argv[1:])
