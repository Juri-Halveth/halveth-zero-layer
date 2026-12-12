"""Isolated v4 station entrypoint requiring a verified Quantus DevNet view."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import re
import sys
import uuid

import node_update as u
import quantus_floor as q


CONFIG = "chain-policy.json"


def _read_config(path):
    raw = u.bounded(path, 16384)
    try:
        value = json.loads(raw)
    except (ValueError, UnicodeDecodeError) as error:
        raise q.ChainHold("chain policy file invalid") from error
    required = {"schema", "rpc", "ws", "cli", "genesis", "issuer", "group", "certificates"}
    if not isinstance(value, dict) or set(value) != required or value["schema"] != "halveth-zl004-devchain-v1":
        raise q.ChainHold("chain policy fields differ")
    value["genesis_bytes"] = q._hex(value["genesis"], 32)
    value["group_bytes"] = q._hex(value["group"], 32)
    q.ss58_account(value["issuer"])
    q.Rpc(value["rpc"])
    if not re.fullmatch(r"ws://127\.0\.0\.1:[0-9]{2,5}", value["ws"]):
        raise q.ChainHold("websocket RPC must be local loopback")
    for field in ("cli", "certificates"):
        if not isinstance(value[field], str) or not Path(value[field]).is_absolute():
            raise q.ChainHold("chain tool path must be absolute")
    if not Path(value["cli"]).is_file() or not Path(value["certificates"]).is_dir():
        raise q.ChainHold("chain tool or certificate directory missing")
    return value, raw


def _catalog(folder):
    files = sorted(Path(folder).iterdir())
    if len(files) > 1024:
        raise q.ChainHold("floor certificate catalog too large")
    if any(path.suffix != ".floor" for path in files):
        raise q.ChainHold("unexpected certificate catalog entry")
    return [u.bounded(path, q.FLOOR.size + u.SIGNATURE_BYTES) for path in files]


def gate_for(root):
    config, _ = _read_config(root / CONFIG)
    with closing(u.connect(root)) as db:
        policy = u._policy(db)
        target, policy_id, keys = policy["target"], policy["policy_id"], policy["keys"]

    def gate(body):
        view = q.observe(q.Rpc(config["rpc"]), Path(config["cli"]), config["ws"],
                         genesis=config["genesis_bytes"], issuer=config["issuer"],
                         group=config["group_bytes"], target=target, policy=policy_id,
                         keys=keys, catalog=_catalog(config["certificates"]))
        q.require_version(view, body)
        return view

    return gate


def authorized_status(root):
    state = u.status(root)
    config, _ = _read_config(root / CONFIG)
    with closing(u.connect(root)) as db:
        policy = u._policy(db)
    view = q.observe(q.Rpc(config["rpc"]), Path(config["cli"]), config["ws"],
                     genesis=config["genesis_bytes"], issuer=config["issuer"],
                     group=config["group_bytes"], target=policy["target"],
                     policy=policy["policy_id"], keys=policy["keys"],
                     catalog=_catalog(config["certificates"]))
    active = state["active"]
    active_eligible = bool(active and
                           u.BODY.unpack(_body_for_request(root, bytes.fromhex(active["request"])))[3:6]
                           >= tuple(view["minimum"]))
    # An installed row remains historical even when a new floor makes it
    # ineligible. This status never switches or stops a running service.
    return dict(station=state, current_floor=list(view["minimum"]),
                active_eligible=active_eligible, finalized=view["finalized"])


def _body_for_request(root, request):
    with closing(u.connect(root)) as db:
        row = db.execute("SELECT body FROM jobs WHERE id=?", (request,)).fetchone()
        if row is None:
            raise q.ChainHold("active row missing")
        return row["body"]


def create(root, target, policy, keys, config_path, *, allow_test_keys=False):
    _, raw = _read_config(config_path)
    root = Path(root).absolute()
    if os.path.lexists(root):
        raise FileExistsError(root)
    stage = root.parent / (".halveth-integrated-" + uuid.uuid4().hex)
    u.init(stage, target, policy, keys, allow_test_keys=allow_test_keys)
    marker = stage / CONFIG
    with marker.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    u._sync_package_directory(stage)
    u._rename_noreplace(stage, root)
    return dict(station=str(root), storage_revision=u.STORAGE_VERSION, chain_bound=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("create", "apply", "recover", "status", "revoke"):
        command = commands.add_parser(action)
        command.add_argument("root", type=Path)
        if action == "create":
            command.add_argument("target_hex")
            command.add_argument("policy_hex")
            command.add_argument("keys", type=Path)
            command.add_argument("config", type=Path)
            command.add_argument("--allow-test-keys", action="store_true")
        elif action == "apply":
            for name in ("manifest", "signatures", "image"):
                command.add_argument(name, type=Path)
        elif action == "revoke":
            command.add_argument("manifest", type=Path)
            command.add_argument("signatures", type=Path)
    a = parser.parse_args()
    try:
        if a.action == "create":
            result = create(a.root, bytes.fromhex(a.target_hex), bytes.fromhex(a.policy_hex),
                            u.bounded(a.keys, u.KEY_BYTES), a.config,
                            allow_test_keys=a.allow_test_keys)
        elif a.action == "apply":
            result = u.apply(a.root, u.bounded(a.manifest, u.BODY.size),
                             u.bounded(a.signatures, u.SIGNATURE_BYTES),
                             u.bounded(a.image, u.IMAGE_LIMIT), gate=gate_for(a.root))
        elif a.action == "recover":
            result = u.recover(a.root, gate=gate_for(a.root))
        elif a.action == "revoke":
            result = u.revoke(a.root, u.bounded(a.manifest, u.BODY.size),
                              u.bounded(a.signatures, u.SIGNATURE_BYTES))
        else:
            result = authorized_status(a.root)
        print(json.dumps(result, sort_keys=True))
    except (u.Rejected, OSError, ValueError) as error:
        print(json.dumps({"decision": "HOLD", "reason": str(error)}), file=sys.stderr)
        raise SystemExit(2)


if __name__ == "__main__":
    main()
