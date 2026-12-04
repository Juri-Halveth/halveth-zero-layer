import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import node_update as u
from demo import IMAGE, POLICY, TARGET, signed

HERE = Path(__file__).resolve()


def interrupted(root, boundary):
    body, sig, image = [(root.parent / name).read_bytes() for name in ("manifest", "signatures", "image")]
    with closing(u.connect(root)) as db:
        request = u.accept(db, body, sig, image)
        if boundary == "accepted":
            os._exit(79)
        original = u.publish
        def publish(*args):
            if boundary == "installing":
                os._exit(79)
            original(*args)
            if boundary == "published":
                os._exit(79)
        u.publish = publish
        u.finish(root, db, request)
        os._exit(79)  # Simulate lost success reply.


class UpdateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.keys, cls.job = signed()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "station"
        u.init(self.root, TARGET, POLICY, self.keys)
        self.paths = [self.root.parent / name for name in ("manifest", "signatures", "image")]
        for path, data in zip(self.paths, self.job):
            path.write_bytes(data)

    def cli(self, *args):
        p = subprocess.run([sys.executable, HERE.with_name("node_update.py"), *args],
                           capture_output=True, text=True, check=True)
        return json.loads(p.stdout)

    def test_installs_exact_bytes_and_returns_same_receipt(self):
        first = self.cli("apply", self.root, *self.paths)
        path = self.root / "packages" / first["sha256"]
        self.assertEqual(path.read_bytes(), IMAGE)
        before = path.stat().st_mtime_ns
        self.assertEqual(first, self.cli("apply", self.root, *self.paths))
        self.assertEqual(before, path.stat().st_mtime_ns)
        self.assertEqual(self.cli("status", self.root), dict(active=first, pending=None, completed=1))

    def test_rejects_bad_signer_or_single_signature(self):
        body, sig, image = self.job
        cases = [signed(signer=s)[1] for s in ("other-ml", "other-slh")]
        cases.extend([(body, sig[:4627], image), (body, sig[4627:], image)])
        for case in cases:
            with self.assertRaises(u.Rejected):
                u.apply(self.root, *case)
        self.assertEqual(u.status(self.root)["completed"], 0)
        self.assertEqual(list((self.root / "packages").iterdir()), [])

    def test_rejects_target_policy_and_modified_package(self):
        body, sig, _ = self.job
        for case in (signed(target=b"x"*32)[1], signed(policy=b"x"*32)[1], (body, sig, b"changed")):
            with self.assertRaises(u.Rejected):
                u.apply(self.root, *case)
        self.assertIsNone(u.status(self.root)["pending"])
        self.assertEqual(list((self.root / "packages").iterdir()), [])

    def test_version_floor_and_old_receipts(self):
        old = u.apply(self.root, *self.job)
        same_id = signed(image=b"v2", version=(1,1,0))[1]
        with self.assertRaisesRegex(u.Rejected, "already bound"):
            u.apply(self.root, *same_id)
        for version in ((1,0,0), (0,99,0)):
            with self.assertRaisesRegex(u.Rejected, "must increase"):
                u.apply(self.root, *signed(request=2, version=version)[1])
        latest = u.apply(self.root, *signed(image=b"v2", request=2, version=(1,1,0))[1])
        self.assertEqual(old, u.apply(self.root,*self.job))
        self.assertEqual(u.status(self.root), dict(active=latest,pending=None,completed=2))

    def test_parallel_retries(self):
        with ThreadPoolExecutor(max_workers=5) as pool:
            results = list(pool.map(lambda _: self.cli("apply", self.root, *self.paths), range(5)))
        self.assertTrue(all(result == results[0] for result in results))
        self.assertEqual(u.status(self.root)["completed"], 1)

    def test_modified_installed_bytes_are_reported(self):
        row = u.apply(self.root, *self.job)
        (self.root/"packages"/row["sha256"]).write_bytes(b"damaged")
        for read in (lambda: u.status(self.root), lambda: u.apply(self.root,*self.job)):
            with self.assertRaisesRegex(u.Rejected, "digest differs"):
                read()

    def test_interrupted_upgrade_preserves_previous_active_version(self):
        first = u.apply(self.root, *self.job)
        higher = signed(image=b"next test package", request=2, version=(1, 0, 1))[1]
        for path, data in zip(self.paths, higher):
            path.write_bytes(data)
        child = subprocess.run([sys.executable, HERE, "interrupt", self.root, "published"], timeout=30)
        self.assertEqual(child.returncode, 79)
        before = self.cli("status", self.root)
        self.assertEqual(before["active"], first)
        self.assertEqual(before["pending"]["version"], "1.0.1")
        self.assertEqual(before["completed"], 1)
        self.cli("recover", self.root)
        after = self.cli("status", self.root)
        self.assertEqual(after["active"]["version"], "1.0.1")
        self.assertEqual(after["completed"], 2)

    def crash_case(self, boundary, expected_state, published):
        child = subprocess.run([sys.executable, HERE, "interrupt", self.root, boundary], timeout=30)
        self.assertEqual(child.returncode, 79)
        before = self.cli("status", self.root)
        active = expected_state == "installed"
        self.assertEqual(before["completed"], int(active))
        self.assertEqual(before["active" if active else "pending"]["state"], expected_state)
        self.assertEqual(len(list((self.root / "packages").iterdir())), int(published))
        if not active:
            self.assertIsNone(before["active"])
            with self.assertRaisesRegex(u.Rejected, "requires recovery"):
                u.apply(self.root, *signed(request=2,version=(2,0,0))[1])
        self.paths[2].write_bytes(b"changed input after acceptance")
        self.cli("recover", self.root)
        after = self.cli("status", self.root)
        self.assertEqual(after["completed"], 1)
        self.assertIsNone(after["pending"])
        self.assertEqual((self.root/"packages"/after["active"]["sha256"]).read_bytes(), IMAGE)
        self.assertEqual(after, self.cli("recover", self.root))

    def test_process_loss_after_accept(self): self.crash_case("accepted","accepted",False)
    def test_process_loss_before_package_write(self): self.crash_case("installing","installing",False)
    def test_process_loss_after_file_before_db_commit(self): self.crash_case("published","installing",True)
    def test_process_loss_after_db_commit_before_reply(self): self.crash_case("reply","installed",True)


if __name__ == "__main__":
    if sys.argv[1:2] == ["interrupt"]:
        interrupted(Path(sys.argv[2]), sys.argv[3])
    else:
        unittest.main(verbosity=2)
