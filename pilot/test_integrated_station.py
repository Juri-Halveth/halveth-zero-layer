"""Local integration invariants using genuine Rust signatures and verifiers."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import demo
import node_update as u
import quantus_floor as q
import integrated_station as station


FLOOR_FIXTURE = u.PROJECT / "target/release/examples" / (
    "floor_fixture.exe" if os.name == "nt" else "floor_fixture")


class IntegrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.keys, cls.old = demo.signed(b"inert version 1.0.0\n", request=201,
                                         version=(1, 0, 0))
        new_keys, cls.new = demo.signed(b"inert version 1.0.1\n", request=202,
                                        version=(1, 0, 1))
        assert cls.keys == new_keys

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="zl004-integration-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "station"
        u.init(self.root, demo.TARGET, demo.POLICY, self.keys, allow_test_keys=True)

    def floor(self, version=(1, 0, 1)):
        genesis, group = bytes([7]) * 32, bytes([8]) * 32
        body = q.FLOOR.pack(q.MAGIC, genesis, group, demo.TARGET, demo.POLICY,
                            1, *version, bytes(64))
        output = subprocess.run([FLOOR_FIXTURE], input=body, capture_output=True,
                                check=True, timeout=30).stdout
        self.assertEqual(output[:u.KEY_BYTES], self.keys)
        proof = output[u.KEY_BYTES:]
        return genesis, group, body, proof

    def test_floor_certificate_binds_scope_both_signatures_and_marker(self):
        genesis, group, body, proof = self.floor()
        cert = q.certificate(body, proof, self.keys, genesis=genesis, group=group,
                             target=demo.TARGET, policy=demo.POLICY)
        self.assertEqual(cert["sequence"], 1)
        self.assertEqual(cert["version"], (1, 0, 1))
        self.assertEqual(cert["remark"], q.MARKER + hashlib.sha512(body + proof).hexdigest().encode())
        with self.assertRaises(q.ChainHold):
            q.certificate(body, proof, self.keys, genesis=bytes(32), group=group,
                          target=demo.TARGET, policy=demo.POLICY)
        for offset in (0, 4627):
            altered = bytearray(proof)
            altered[offset] ^= 1
            with self.subTest(offset=offset), self.assertRaises(q.ChainHold):
                q.certificate(body, bytes(altered), self.keys, genesis=genesis, group=group,
                              target=demo.TARGET, policy=demo.POLICY)

    def test_local_gate_enforces_minimum_and_stale_hold(self):
        u.apply(self.root, *self.old)
        self.assertEqual(u.status(self.root)["active"]["version"], "1.0.0")
        def gate(body):
            q.require_version({"minimum": (1, 0, 1)}, body)
        with self.assertRaisesRegex(q.ChainHold, "below"):
            u.apply(self.root, *self.old, gate=gate)
        u.apply(self.root, *self.new, gate=gate)
        self.assertEqual(u.status(self.root)["active"]["version"], "1.0.1")
        with self.assertRaisesRegex(q.ChainHold, "below"):
            u.apply(self.root, *self.old, gate=gate)
        with self.assertRaisesRegex(q.ChainHold, "stale"):
            u.apply(self.root, *self.new, gate=lambda _: (_ for _ in ()).throw(
                q.ChainHold("stale chain")))

    def test_chain_bound_station_cannot_use_unchecked_entrypoints(self):
        (self.root / "chain-policy.json").write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(u.Rejected, "chain-bound"):
            u.apply(self.root, *self.old)
        with self.assertRaisesRegex(u.Rejected, "chain-bound"):
            u.recover(self.root)
        with closing(u.connect(self.root)) as db:
            with self.assertRaisesRegex(u.Rejected, "chain-bound"):
                u.accept(self.root, db, *self.old)
        self.assertEqual(u.status(self.root)["completed"], 0)

    def test_integrated_create_and_authorized_status(self):
        certs = Path(self.temporary.name) / "certs"
        certs.mkdir()
        config = {"schema": "halveth-zl004-devchain-v1",
                  "rpc": "http://127.0.0.1:19945", "ws": "ws://127.0.0.1:19945",
                  "cli": str(Path(__file__).resolve()),
                  "genesis": "07" * 32,
                  "issuer": "qzk1Nxai3dZD9Cn5kwGcgL6mKxsfxwqdis7kDQJ52aJS2vSn7",
                  "group": "08" * 32,
                  "certificates": str(certs.resolve())}
        config_file = Path(self.temporary.name) / "policy.json"
        config_file.write_text(json.dumps(config), encoding="utf-8")
        other = Path(self.temporary.name) / "integrated"
        created = station.create(other, demo.TARGET, demo.POLICY, self.keys,
                                 config_file, allow_test_keys=True)
        self.assertEqual(created["storage_revision"], 4)
        self.assertTrue((other / station.CONFIG).is_file())
        with self.assertRaisesRegex(u.Rejected, "chain-bound"):
            u.apply(other, *self.old)
        u.apply(self.root, *self.old)
        (self.root / station.CONFIG).write_text(json.dumps(config), encoding="utf-8")
        with patch.object(q, "observe", return_value={"minimum": (1, 0, 1), "finalized": 10}):
            status = station.authorized_status(self.root)
        self.assertEqual(status["station"]["active"]["version"], "1.0.0")
        self.assertFalse(status["active_eligible"])

    def test_floor_change_between_accept_and_finish_is_rechecked(self):
        minimum = [(1, 0, 0)]
        def gate(body):
            q.require_version({"minimum": minimum[0]}, body)
        with closing(u.connect(self.root)) as db:
            request = u.accept(self.root, db, *self.old, gate=gate)
            minimum[0] = (1, 0, 1)
            with self.assertRaisesRegex(q.ChainHold, "below"):
                u.finish(self.root, db, request, gate=gate)
        self.assertEqual(u.status(self.root)["pending"]["version"], "1.0.0")

    def test_revocation_between_accept_and_finish_stops_completion(self):
        with closing(u.connect(self.root)) as db:
            request = u.accept(self.root, db, *self.new)
        revoked = subprocess.run([u.PROJECT / "target/release/examples" /
                                  ("revoke_fixture.exe" if os.name == "nt" else "revoke_fixture")],
                                 input=self.new[0], capture_output=True, check=True,
                                 timeout=30).stdout[u.KEY_BYTES:]
        u.revoke(self.root, self.new[0], revoked)
        with closing(u.connect(self.root)) as db:
            with self.assertRaisesRegex(u.Rejected, "revoked"):
                u.finish(self.root, db, request)
        self.assertIsNone(u.status(self.root)["pending"])

    def test_observer_requires_progress_finality_complete_catalog_and_order(self):
        genesis, group, body, proof = self.floor()
        cert = q.certificate(body, proof, self.keys, genesis=genesis, group=group,
                             target=demo.TARGET, policy=demo.POLICY)
        issuer = "qzk1Nxai3dZD9Cn5kwGcgL6mKxsfxwqdis7kDQJ52aJS2vSn7"
        account = q.ss58_account(issuer).hex()
        h1, h2 = "0x" + "11" * 32, "0x" + "22" * 32

        class FakeRpc:
            def __init__(self, *, final=h2, progress=True, reported_genesis=genesis):
                self.final = final
                self.progress = progress
                self.reported_genesis = reported_genesis
                self.best_reads = 0

            def call(self, method, params=()):
                if method == "system_chain":
                    return "Quantus DevNet"
                if method == "system_health":
                    return {"peers": 0, "isSyncing": False, "shouldHavePeers": False}
                if method == "chain_getBlockHash":
                    return ["0x" + self.reported_genesis.hex(), h1, h2][params[0]]
                if method == "chain_getHeader":
                    if params:
                        return {h1: {"number": "0x1", "parentHash": "0x" + genesis.hex()},
                                h2: {"number": "0x2", "parentHash": h1}}[params[0]]
                    self.best_reads += 1
                    return {"number": "0x2" if self.progress and self.best_reads > 1 else "0x1"}
                if method == "chain_getFinalizedHead":
                    return self.final
                if method == "state_getStorage":
                    return "0x" + (account if params[1] == h2 else "00")
                if method == "state_getRuntimeVersion":
                    return {"specVersion": 153, "transactionVersion": 6}
                raise AssertionError(method)

        kwargs = dict(genesis=genesis, issuer=issuer, group=group,
                      target=demo.TARGET, policy=demo.POLICY, keys=self.keys,
                      catalog=[cert["binary"]], progress_wait=0)
        event = [(issuer, "0x" + cert["event_hash"])]
        with patch.object(q, "_remarks", return_value=event):
            view = q.observe(FakeRpc(), Path("ignored"), "ws://127.0.0.1:9945", **kwargs)
            self.assertEqual(view["minimum"], (1, 0, 1))
            for name, rpc, changes in (
                ("stale", FakeRpc(progress=False), {}),
                ("unfinalized", FakeRpc(final=h1), {}),
                ("wrong_genesis", FakeRpc(reported_genesis=bytes(32)), {}),
                ("missing_catalog", FakeRpc(), {"catalog": []}),
            ):
                with self.subTest(name=name), self.assertRaises(q.ChainHold):
                    q.observe(rpc, Path("ignored"), "ws://127.0.0.1:9945",
                              **dict(kwargs, **changes))


if __name__ == "__main__":
    unittest.main(verbosity=2)
