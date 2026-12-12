"""Capture the decisive read-only Quantus DevNet RPC records after finalization."""
from contextlib import closing
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pilot"))
import integrated_station as station
import node_update as u
import quantus_floor as q


def main(station_root, block_number, output):
    station_root, output = Path(station_root), Path(output)
    config, _ = station._read_config(station_root / station.CONFIG)
    with closing(u.connect(station_root)) as db:
        policy = u._policy(db)
    certs = station._catalog(config["certificates"])
    if len(certs) != 1:
        raise ValueError("capture expects one published certificate")
    cert = q.certificate(certs[0][:q.FLOOR.size], certs[0][q.FLOOR.size:],
                         policy["keys"], genesis=config["genesis_bytes"],
                         group=config["group_bytes"], target=policy["target"],
                         policy=policy["policy_id"])
    rpc = q.Rpc(config["rpc"])
    genesis = rpc.call("chain_getBlockHash", [0])
    block_hash = rpc.call("chain_getBlockHash", [block_number])
    header = rpc.call("chain_getHeader", [block_hash])
    block = rpc.call("chain_getBlock", [block_hash])
    runtime = rpc.call("state_getRuntimeVersion", [block_hash])
    event_storage = rpc.call("state_getStorage", [q.EVENTS_KEY, block_hash])
    remarks = q._remarks(config["cli"], block_hash, config["ws"])
    if (config["issuer"], "0x" + cert["event_hash"]) not in remarks:
        raise q.ChainHold("decisive event missing")
    final_hash = rpc.call("chain_getFinalizedHead")
    final_number, _ = q._header(rpc, final_hash)
    if final_number < block_number:
        raise q.ChainHold("decisive event not finalised")
    view = q.observe(q.Rpc(config["rpc"]), config["cli"], config["ws"],
                     genesis=config["genesis_bytes"], issuer=config["issuer"],
                     group=config["group_bytes"], target=policy["target"],
                     policy=policy["policy_id"], keys=policy["keys"], catalog=certs)
    evidence = {"schema": "halveth-zl004-quantus-rpc-evidence-v1",
                "genesis": genesis, "system_chain": rpc.call("system_chain"),
                "system_health": rpc.call("system_health"),
                "issuer": config["issuer"], "group": config["group"],
                "certificate_sha512": cert["digest"].hex(),
                "certificate_hex": cert["binary"].hex(),
                "remark_ascii": cert["remark"].decode("ascii"),
                "remark_event_hash": "0x" + cert["event_hash"],
                "inclusion_number": block_number, "inclusion_hash": block_hash,
                "inclusion_header": header, "inclusion_block": block,
                "inclusion_runtime": runtime, "inclusion_system_events": event_storage,
                "decoded_remarks": remarks,
                "finalized_head_hash": final_hash,
                "finalized_head_number": final_number,
                "best_header": rpc.call("chain_getHeader"),
                "verified_view": view}
    output.write_text(json.dumps(evidence, sort_keys=True, indent=2), encoding="utf-8")
    print(json.dumps({"output": str(output), "inclusion": block_number,
                      "finalized": final_number, "minimum": view["minimum"]}))


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit("usage: capture_devchain_evidence.py STATION_ROOT BLOCK_NUMBER OUTPUT_JSON")
    main(sys.argv[1], int(sys.argv[2]), sys.argv[3])
