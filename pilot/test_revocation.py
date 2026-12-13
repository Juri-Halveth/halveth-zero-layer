"""Local ZL-005 prototype checks using the real Rust signing and verification tools."""
from contextlib import closing, contextmanager
from pathlib import Path
from unittest.mock import patch
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE / "pilot"))
import demo

u = demo.u
REVOKE_FIXTURE = SOURCE / "target/release/examples" / (
    "revoke_fixture.exe" if os.name == "nt" else "revoke_fixture"
)


def decision(body):
    process = subprocess.run([REVOKE_FIXTURE], input=body, capture_output=True,
                             check=True, timeout=30)
    return process.stdout[:u.KEY_BYTES], process.stdout[u.KEY_BYTES:]


def inspect(root):
    s = u.status(root)
    history = u.revocation_status(root)
    with closing(u.connect(root)) as db:
        rows = db.execute("SELECT id, state, image FROM jobs ORDER BY id").fetchall()
        revocations = db.execute("SELECT id, body, proof FROM revocations ORDER BY id").fetchall()
    return dict(active=(s["active"] or {}).get("version"),
                last_installed=(history["last_installed"] or {}).get("version"),
                pending=(s["pending"] or {}).get("version"),
                completed=s["completed"], revoked=history["revoked"],
                jobs=[(int.from_bytes(r[0], "big"), r[1], len(r[2]) if r[2] is not None else None)
                      for r in rows],
                revocation_ids=[int.from_bytes(r[0], "big") for r in revocations],
                files=sorted(p.name for p in (root / "packages").iterdir()))


class RevokeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.keys, cls.a = demo.signed(b"inert A\n", request=1, version=(1, 0, 0))
        key_b, cls.b = demo.signed(b"inert B\n", request=2, version=(1, 0, 1))
        key_c, cls.c = demo.signed(b"inert C\n", request=3, version=(1, 0, 2))
        assert cls.keys == key_b == key_c
        cls.revoke_keys, cls.revoke_b = decision(cls.b[0])
        assert cls.keys == cls.revoke_keys

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="zl005-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "station"
        u.init(self.root, demo.TARGET, demo.POLICY, self.keys, allow_test_keys=True)

    def report(self, name):
        row = dict(test=name, state=inspect(self.root))
        print("ZL005_RECORD " + json.dumps(row, sort_keys=True))

    def test_domain_and_both_signatures(self):
        body, approval_proof, _ = self.b
        u.check_proof(self.keys, body, approval_proof)
        u.check_revocation(self.keys, body, self.revoke_b)
        with self.assertRaisesRegex(u.Rejected, "dual revocation"):
            u.check_revocation(self.keys, body, approval_proof)
        with self.assertRaisesRegex(u.Rejected, "dual signature"):
            u.check_proof(self.keys, body, self.revoke_b)
        for offset in (0, 4627):
            broken = bytearray(self.revoke_b)
            broken[offset] ^= 1
            with self.subTest(offset=offset), self.assertRaisesRegex(u.Rejected, "dual revocation"):
                u.revoke(self.root, body, bytes(broken))
        self.assertEqual(inspect(self.root)["revocation_ids"], [])
        self.report("domain_and_both_signatures")

    def test_accepted_revocation_frees_next_request(self):
        u.apply(self.root, *self.a)
        with closing(u.connect(self.root)) as db:
            request = u.accept(self.root, db, *self.b)
            self.assertEqual(request, (2).to_bytes(16, "big"))
        before = inspect(self.root)
        self.assertEqual(before["pending"], "1.0.1")
        result = u.revoke(self.root, self.b[0], self.revoke_b)
        self.assertEqual(result["historical_state"], "accepted")
        after = inspect(self.root)
        self.assertEqual(after["jobs"], [(1, "installed", None), (2, "revoked", len(self.b[2]))])
        self.assertEqual(after["active"], "1.0.0")
        self.assertIsNone(after["pending"])
        self.assertEqual(after["revocation_ids"], [2])
        self.assertEqual(u.revocation_status(self.root)["revoked"], ["00" * 15 + "02"])
        with self.assertRaisesRegex(u.Rejected, "revoked request"):
            u.apply(self.root, *self.b)
        u.apply(self.root, *self.c)
        final = inspect(self.root)
        self.assertEqual(final["active"], "1.0.2")
        self.assertEqual(final["completed"], 2)
        self.assertEqual(final["revocation_ids"], [2])
        self.report("accepted_revocation_frees_next_request")

    def test_revocation_between_finish_transactions(self):
        u.apply(self.root, *self.a)
        with closing(u.connect(self.root)) as db:
            u.accept(self.root, db, *self.b)
        original_locked = u.locked
        count = [0]

        @contextmanager
        def intervene(db):
            count[0] += 1
            if count[0] == 2:
                # This commits a valid revocation between the two real SQLite
                # write phases. The second phase must see the tombstone.
                with patch.object(u, "locked", original_locked):
                    u.revoke(self.root, self.b[0], self.revoke_b)
            with original_locked(db):
                yield

        with patch.object(u, "locked", intervene), self.assertRaisesRegex(u.Rejected, "revoked request"):
            u.recover(self.root)
        self.assertEqual(count[0], 2)
        s = inspect(self.root)
        self.assertEqual(s["jobs"], [(1, "installed", None), (2, "revoked", len(self.b[2]))])
        self.assertEqual(s["files"], [u.package_id((1).to_bytes(16, "big"))])
        self.report("revocation_between_finish_transactions")

    def test_revocation_after_install_keeps_history_and_blocks_retry(self):
        u.apply(self.root, *self.a)
        u.apply(self.root, *self.b)
        path = self.root / "packages" / u.package_id((2).to_bytes(16, "big"))
        self.assertEqual(path.read_bytes(), self.b[2])
        d = u.revoke(self.root, self.b[0], self.revoke_b)
        self.assertEqual(d["historical_state"], "installed")
        s = inspect(self.root)
        self.assertIsNone(s["active"])
        self.assertEqual(s["last_installed"], "1.0.1")
        self.assertEqual(s["jobs"], [(1, "installed", None), (2, "installed", None)])
        self.assertEqual(s["completed"], 2)
        self.assertEqual(path.read_bytes(), self.b[2])
        with self.assertRaisesRegex(u.Rejected, "revoked request"):
            u.apply(self.root, *self.b)
        u.apply(self.root, *self.c)
        self.assertEqual(inspect(self.root)["active"], "1.0.2")
        self.report("revocation_after_install_keeps_history_and_blocks_retry")

    def test_revocation_before_acceptance_and_idempotence(self):
        first = u.revoke(self.root, self.b[0], self.revoke_b)
        second = u.revoke(self.root, self.b[0], self.revoke_b)
        self.assertEqual(first, second)
        self.assertEqual(inspect(self.root)["revocation_ids"], [2])
        with self.assertRaisesRegex(u.Rejected, "revoked request"):
            u.apply(self.root, *self.b)
        _, different_body = demo.signed(b"different\n", request=2, version=(1, 0, 2))
        with self.assertRaisesRegex(u.Rejected, "reserved by another"):
            u.apply(self.root, *different_body)
        other_keys, other_proof = decision(different_body[0])
        self.assertEqual(other_keys, self.keys)
        with self.assertRaisesRegex(u.Rejected, "already revoked"):
            u.revoke(self.root, different_body[0], other_proof)
        u.apply(self.root, *self.a)
        u.apply(self.root, *self.c)
        self.assertEqual(inspect(self.root)["completed"], 2)
        self.report("revocation_before_acceptance_and_idempotence")

    def test_wrong_policy_and_invalid_lengths_keep_state(self):
        before = inspect(self.root)
        wrong_key, wrong_job = demo.signed(b"other\n", policy=b"X" * 32,
                                           request=2, version=(1, 0, 1))
        self.assertEqual(wrong_key, self.keys)
        _, wrong_proof = decision(wrong_job[0])
        for body, proof in ((self.b[0][:-1], self.revoke_b),
                            (wrong_job[0], wrong_proof),
                            (self.b[0], self.revoke_b[:-1])):
            with self.assertRaises(u.Rejected):
                u.revoke(self.root, body, proof)
        self.assertEqual(inspect(self.root), before)
        self.report("wrong_policy_and_invalid_lengths_keep_state")


if __name__ == "__main__":
    unittest.main(verbosity=2)
