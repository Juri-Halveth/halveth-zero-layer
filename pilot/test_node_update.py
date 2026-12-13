import errno
import json
import os
from pathlib import Path
import sqlite3
import stat
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from unittest.mock import patch

import node_update as u
from demo import FIXTURE, IMAGE, POLICY, TARGET, signed

HERE = Path(__file__).resolve()


def interrupted(root, boundary):
    if boundary == "init":
        connect = sqlite3.connect

        class StopBeforePolicy(sqlite3.Connection):
            def execute(self, sql, *args, **kwargs):
                if sql.startswith("INSERT INTO policy"):
                    os._exit(79)
                return super().execute(sql, *args, **kwargs)

        with patch.object(sqlite3, "connect",
                          lambda *a, **kw: connect(*a, factory=StopBeforePolicy, **kw)):
            u.init(root, TARGET, POLICY, (root.parent / "keys").read_bytes(), allow_test_keys=True)
        raise AssertionError("policy insertion was not reached")
    if boundary == "rename":
        with patch.object(u, "_rename_noreplace", side_effect=lambda *args: os._exit(79)):
            u.recover(root)
        raise AssertionError("package replacement was not reached")
    body, sig, image = [(root.parent / name).read_bytes() for name in ("manifest", "signatures", "image")]
    with closing(u.connect(root)) as db:
        request = u.accept(root, db, body, sig, image)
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
        u.init(self.root, TARGET, POLICY, self.keys, allow_test_keys=True)
        self.paths = [self.root.parent / name for name in ("manifest", "signatures", "image")]
        for path, data in zip(self.paths, self.job):
            path.write_bytes(data)

    def cli(self, *args):
        p = subprocess.run([sys.executable, HERE.with_name("node_update.py"), *args],
                           capture_output=True, text=True, check=True)
        return json.loads(p.stdout)

    def test_installs_exact_bytes_and_returns_same_receipt(self):
        first = self.cli("apply", self.root, *self.paths)
        path = self.root / "packages" / first["package_id"]
        self.assertEqual(path.read_bytes(), IMAGE)
        before = path.stat().st_mtime_ns
        self.assertEqual(first, self.cli("apply", self.root, *self.paths))
        self.assertEqual(before, path.stat().st_mtime_ns)
        self.assertEqual(self.cli("status", self.root), dict(active=first, pending=None, completed=1))

    def test_full_hashes_and_wire_order(self):
        pair = u.artifact_hashes(b"abc")
        self.assertEqual(pair, (
            bytes.fromhex("ddaf35a193617abacc417349ae20413112e6fa4e89a97ea20a9eeee64b55d39a"
                          "2192992a274fc1a836ba3c23a3feebbd454d4423643ce80e2a9ac94fa54ca49f"),
            bytes.fromhex("b751850b1a57168a5693cd924b6b096e08f621827444f70d884f5d0240d2712e"
                          "10e116e9192af3c91a7ec57647e3934057340b4cf408d5a56592f8274eec53f0")))
        body, proof, image = signed(b"abc")[1]
        self.assertEqual(len(body), 220)
        self.assertEqual(body[92:], pair[0] + pair[1])
        receipt = u.apply(self.root, body, proof, image)
        self.assertEqual(receipt["profile"], "v2")
        self.assertEqual(receipt["sha512"], pair[0].hex())
        self.assertEqual(receipt["sha3_512"], pair[1].hex())

    def test_valid_signatures_never_replace_either_hash_comparison(self):
        body, _, image = self.job
        a, b = u.artifact_hashes(image)
        # Changing digest fields does not change the signed request address.
        flip = lambda data: data[:-1] + bytes([data[-1] ^ 1])
        for pair in ((flip(a), b), (a, flip(b)), (b, a), (a, a), (b, b)):
            changed = body[:92] + b"".join(pair)
            result = subprocess.run([FIXTURE], input=changed, capture_output=True,
                                    timeout=30, check=True).stdout
            self.assertEqual(result[:u.KEY_BYTES], self.keys)
            proof = result[u.KEY_BYTES:]
            u.check_proof(self.keys, changed, proof)
            with self.assertRaisesRegex(u.Rejected, "package bytes"):
                u.apply(self.root, changed, proof, image)
        self.assertEqual(u.status(self.root), dict(active=None, pending=None, completed=0))
        self.assertEqual(list((self.root / "packages").iterdir()), [])

    def test_recovery_rechecks_each_full_digest_with_valid_proof(self):
        body, proof, image = self.job
        with closing(u.connect(self.root)) as db:
            u.accept(self.root, db, body, proof, image)
            for offset in (155, 219):
                changed = body[:offset] + bytes([body[offset] ^ 1]) + body[offset+1:]
                result = subprocess.run([FIXTURE], input=changed, capture_output=True,
                                        timeout=30, check=True).stdout
                other = result[u.KEY_BYTES:]
                u.check_proof(self.keys, changed, other)
                db.execute("UPDATE jobs SET body=?, proof=?", (changed, other))
                with self.assertRaisesRegex(u.Rejected, "package bytes"):
                    u.recover(self.root)
                self.assertEqual(db.execute("SELECT image FROM jobs").fetchone()[0], image)
                self.assertEqual(u.status(self.root)["completed"], 0)
                self.assertEqual(list((self.root / "packages").iterdir()), [])
            db.execute("UPDATE jobs SET body=?, proof=?", (body, proof))
        self.assertEqual(u.recover(self.root)["state"], "installed")

    def test_status_checks_both_full_digests_independently_of_address(self):
        u.apply(self.root, *self.job)
        body = self.job[0]
        with closing(u.connect(self.root)) as db:
            for offset in (155, 219):
                changed = body[:offset] + bytes([body[offset] ^ 1]) + body[offset+1:]
                self.assertEqual(u.package_id(u.BODY.unpack(changed)[2]),
                                 u.package_id(u.BODY.unpack(body)[2]))
                db.execute("UPDATE jobs SET body=?", (changed,))
                with self.assertRaisesRegex(u.Rejected, "digest differs"):
                    u.status(self.root)

    def test_unknown_station_profiles_and_legacy_marker_stop_all_operations(self):
        for version in (0, 1, 2, 3, u.STORAGE_VERSION):
            with closing(sqlite3.connect(self.root / u.DATABASE)) as db:
                db.execute(f"PRAGMA user_version={version}")
            if version == u.STORAGE_VERSION:
                (self.root / "state.db").touch()
            for fn, args in ((u.status, ()), (u.recover, ()), (u.apply, self.job)):
                with self.assertRaises(u.Rejected):
                    fn(self.root, *args)
            self.assertEqual(list((self.root / "packages").iterdir()), [])

    def test_init_requires_explicit_consent_for_either_fixture_key(self):
        test_root = self.root.parent / "other"
        for keys in (self.keys, signed(signer="other-ml")[0], signed(signer="other-slh")[0]):
            for mixed in (keys[:2592] + bytes(64), bytes(2592) + keys[2592:]):
                with self.assertRaisesRegex(u.Rejected, "public fixture key"):
                    u.init(test_root, TARGET, POLICY, mixed)
                self.assertFalse(test_root.exists())
        key_file = self.root.parent / "keys"
        key_file.write_bytes(self.keys)
        self.assertEqual(self.cli("init", test_root, TARGET.hex(), POLICY.hex(), key_file,
                                  "--allow-test-keys"), dict(active=None, pending=None, completed=0))
        self.assertEqual(self.cli("apply", test_root, *self.paths)["state"], "installed")

    def test_fixed_width_inputs(self):
        body, proof, image = self.job
        frame = self.keys + body + proof
        for program, data in ((FIXTURE, body), (u.VERIFY, frame)):
            for invalid in (b"", data[:-1], data + b"\0"):
                with self.subTest(program=program.name, length=len(invalid)):
                    p = subprocess.run([program], input=invalid, capture_output=True, timeout=30)
                    self.assertNotEqual(p.returncode, 0)
                    self.assertEqual(p.stdout, b"")
        for field in ("target", "policy"):
            for length in (31, 33):
                with self.subTest(field=field, length=length), self.assertRaises(ValueError):
                    signed(**{field: b"T" * length})
        for case in ((body[:-1], proof, image), (body + b"\0", proof, image),
                     (body, proof[:-1], image), (body, proof + b"\0", image)):
            with self.assertRaises(u.Rejected):
                u.apply(self.root, *case)
        self.assertEqual(u.status(self.root), dict(active=None, pending=None, completed=0))

    def test_update_binds_every_field_and_both_signatures(self):
        body, proof, image = self.job
        u.check_proof(self.keys, body, proof)
        for offset in (0, 32, 64, 80, 84, 88, 92, 155, 156, 219):  # both digest boundaries
            changed = bytearray(body)
            changed[offset] ^= 1
            with self.subTest(field=offset), self.assertRaisesRegex(u.Rejected, "dual signature"):
                u.check_proof(self.keys, bytes(changed), proof)
        for offset in (0, 4627):
            changed = bytearray(proof)
            changed[offset] ^= 1
            with self.subTest(signature=offset), self.assertRaisesRegex(u.Rejected, "dual signature"):
                u.apply(self.root, body, bytes(changed), image)
        self.assertEqual(u.status(self.root), dict(active=None, pending=None, completed=0))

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

    def test_concurrent_distinct_requests_for_one_version(self):
        other = signed(request=2, image=b"alternative")[1]

        def submit(job):
            try:
                return u.apply(self.root, *job)
            except u.Rejected:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(submit, [self.job, other]))
        winner, = [r for r in results if r is not None]
        self.assertEqual(u.status(self.root), dict(active=winner, pending=None, completed=1))
        self.assertEqual([p.name for p in (self.root / "packages").iterdir()], [winner["package_id"]])

    def test_package_size_and_path_contract(self):
        body, proof, image = self.job
        self.assertEqual(u.IMAGE_LIMIT, 64 * 1024 * 1024)
        with patch.object(u, "IMAGE_LIMIT", len(image)):
            for data in (b"", image + b"\0"):
                with self.assertRaises(u.Rejected):
                    u.apply(self.root, body, proof, data)
            with self.assertRaises(OSError):
                u.bounded(self.root, u.IMAGE_LIMIT)
            receipt = u.apply(self.root, *self.job)
            self.assertEqual(u.status(self.root)["active"], receipt)

    def test_missing_write_keeps_previous_version_and_can_resume(self):
        first = u.apply(self.root, *self.job)
        next_job = signed(request=2, image=b"new bytes", version=(1, 0, 1))[1]
        # A storage stub reports success but leaves no file.
        with patch.object(u, "publish", return_value=None), self.assertRaises(OSError):
            u.apply(self.root, *next_job)
        before = u.status(self.root)
        self.assertEqual(before["active"], first)
        self.assertEqual(before["pending"]["state"], "installing")
        self.assertEqual(before["completed"], 1)
        # Existing, different bytes must not be overwritten or marked installed.
        path = self.root / "packages" / before["pending"]["package_id"]
        path.write_bytes(b"partial")
        with self.assertRaisesRegex(u.Rejected, "stored package differs"):
            u.recover(self.root)
        self.assertEqual(u.status(self.root), before)
        self.assertEqual(path.read_bytes(), b"partial")
        path.unlink()  # Remove only the test file inside this temporary station.
        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(u.recover, [self.root] * 3))
        after = u.status(self.root)
        self.assertEqual(after["active"]["version"], "1.0.1")
        self.assertEqual(after["completed"], 2)
        self.assertIsNone(after["pending"])
        self.assertEqual((self.root / "packages" / after["active"]["package_id"]).read_bytes(), next_job[2])

    def test_modified_installed_bytes_are_reported(self):
        row = u.apply(self.root, *self.job)
        (self.root/"packages"/row["package_id"]).write_bytes(b"damaged")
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
        self.assertEqual((self.root/"packages"/after["active"]["package_id"]).read_bytes(), IMAGE)
        self.assertEqual(after, self.cli("recover", self.root))

    def test_process_loss_after_accept(self): self.crash_case("accepted","accepted",False)
    def test_process_loss_before_package_write(self): self.crash_case("installing","installing",False)
    def test_process_loss_after_file_before_db_commit(self): self.crash_case("published","installing",True)
    def test_process_loss_after_db_commit_before_reply(self): self.crash_case("reply","installed",True)

    def test_repeated_loss_before_rename_reuses_a_single_slot(self):
        first = u.apply(self.root, *self.job)
        job = signed(request=2, version=(1, 0, 1), image=b"A" * (1024 * 1024))[1]
        with closing(u.connect(self.root)) as db:
            u.accept(self.root, db, *job)
        folder = self.root / "packages"
        other = folder / "tmp-operator-note"
        other.write_bytes(b"keep")
        known = {other.name, first["package_id"]}
        sizes = []
        for _ in range(3):
            child = subprocess.run([sys.executable, HERE, "interrupt", self.root, "rename"], timeout=30)
            self.assertEqual(child.returncode, 79)
            self.assertEqual(u.status(self.root)["active"], first)
            sizes.append(sum(p.stat().st_size for p in folder.iterdir() if p.name not in known))
        recovered = u.recover(self.root)
        self.assertEqual(recovered["version"], "1.0.1")
        self.assertEqual((folder / recovered["package_id"]).read_bytes(), job[2])
        self.assertEqual(other.read_bytes(), b"keep")
        self.assertEqual(sizes, [len(job[2])] * 3)
        self.assertEqual({p.name for p in folder.iterdir()}, known | {recovered["package_id"]})
        self.assertEqual(u.recover(self.root), dict(active=recovered, pending=None, completed=2))

    @unittest.skipUnless(os.name == "posix", "POSIX directory fsync")
    def test_directory_fsync_failure_must_be_retried_before_commit(self):
        first = u.apply(self.root, *self.job)
        job = signed(request=2, version=(1, 0, 1), image=b"next durable package")[1]
        path = self.root / "packages" / u.package_id(u.BODY.unpack(job[0])[2])
        real_fsync, real_bounded = os.fsync, u.bounded
        events = []

        def fail_directory(fd):
            if stat.S_ISDIR(os.fstat(fd).st_mode):
                events.append("failed-directory-sync")
                raise OSError(errno.EIO, "injected directory fsync failure")
            return real_fsync(fd)

        def assert_pending():
            current = u.status(self.root)
            self.assertEqual(current["active"], first)
            self.assertEqual(current["completed"], 1)
            self.assertEqual(current["pending"]["state"], "installing")
            with closing(u.connect(self.root)) as db:
                row = db.execute("SELECT image FROM jobs WHERE state='installing'").fetchone()
                self.assertEqual(row["image"], job[2])

        with patch.object(os, "fsync", side_effect=fail_directory):
            with self.assertRaisesRegex(OSError, "injected directory fsync failure"):
                u.apply(self.root, *job)
            self.assertEqual(path.read_bytes(), job[2])
            assert_pending()
            before = path.stat()
            with patch.object(u, "_rename_noreplace", wraps=u._rename_noreplace) as replaced:
                with self.assertRaisesRegex(OSError, "injected directory fsync failure"):
                    u.recover(self.root)
                replaced.assert_not_called()
            assert_pending()
        self.assertEqual(events, ["failed-directory-sync"] * 2)

        def observe_readback(file, limit):
            data = real_bounded(file, limit)
            if file == path:
                self.assertEqual(data, job[2])
                events.append("readback")
            return data

        def sync_directory(fd):
            if stat.S_ISDIR(os.fstat(fd).st_mode):
                # A separate SQLite reader must still see the previous active
                # version and retained bytes at the durability boundary.
                assert_pending()
                events.append("directory-sync")
            return real_fsync(fd)

        with patch.object(u, "bounded", side_effect=observe_readback), \
                patch.object(os, "fsync", side_effect=sync_directory), \
                patch.object(u, "_rename_noreplace", wraps=u._rename_noreplace) as replaced:
            final = u.recover(self.root)
            replaced.assert_not_called()
        self.assertEqual(events[-2:], ["readback", "directory-sync"])
        self.assertEqual(final["version"], "1.0.1")
        self.assertEqual(u.status(self.root), dict(active=final, pending=None, completed=2))
        self.assertEqual((path.stat().st_ino, path.stat().st_mtime_ns),
                         (before.st_ino, before.st_mtime_ns))
        with closing(u.connect(self.root)) as db:
            row = db.execute("SELECT image FROM jobs WHERE id=?", (bytes.fromhex(final["request"]),)).fetchone()
            self.assertIsNone(row["image"])
        # Completed requests remain read-only and do not sync again.
        with patch.object(os, "fsync", side_effect=AssertionError("unexpected fsync")):
            self.assertEqual(u.apply(self.root, *job), final)
            self.assertEqual(u.recover(self.root), dict(active=final, pending=None, completed=2))

    @unittest.skipUnless(os.name == "posix", "POSIX directory fsync")
    def test_directory_open_failure_preserves_first_pending_install(self):
        folder = self.root / "packages"
        real_open = os.open
        attempts = []

        def fail_directory_open(path, flags, *args, **kwargs):
            if Path(path) == folder:
                attempts.append(path)
                raise OSError(errno.EIO, "injected directory open failure")
            return real_open(path, flags, *args, **kwargs)

        with patch.object(os, "open", side_effect=fail_directory_open):
            for call in (lambda: u.apply(self.root, *self.job), lambda: u.recover(self.root)):
                with self.assertRaisesRegex(OSError, "injected directory open failure"):
                    call()
                current = u.status(self.root)
                self.assertIsNone(current["active"])
                self.assertEqual(current["completed"], 0)
                self.assertEqual(current["pending"]["state"], "installing")
                self.assertEqual((folder / current["pending"]["package_id"]).read_bytes(), self.job[2])
                with closing(u.connect(self.root)) as db:
                    self.assertEqual(db.execute("SELECT image FROM jobs").fetchone()[0], self.job[2])
        self.assertEqual(len(attempts), 2)
        final = u.recover(self.root)
        self.assertEqual(u.status(self.root), dict(active=final, pending=None, completed=1))

    def test_partial_write_can_resume_but_unrelated_data_is_preserved(self):
        with closing(u.connect(self.root)) as db:
            u.accept(self.root, db, *self.job)
        digest = u.status(self.root)["pending"]["package_id"]
        tmp = self.root / "packages" / f".halveth-{digest}.part"
        tmp.write_bytes(b"unrelated")
        with self.assertRaisesRegex(u.Rejected, "staging"):
            u.recover(self.root)
        self.assertEqual(tmp.read_bytes(), b"unrelated")
        self.assertIsNone(u.status(self.root)["active"])
        tmp.unlink()
        tmp.hardlink_to(self.paths[2])
        with self.assertRaisesRegex(u.Rejected, "staging"):
            u.recover(self.root)
        self.assertTrue(tmp.samefile(self.paths[2]))
        tmp.unlink()
        tmp.write_bytes(IMAGE[:5])
        self.assertEqual(u.recover(self.root)["state"], "installed")
        self.assertFalse(tmp.exists())

    def test_interrupted_init_never_publishes_an_empty_station(self):
        new = self.root.parent / "new"
        (new.parent / "keys").write_bytes(self.keys)
        child = subprocess.run([sys.executable, HERE, "interrupt", new, "init"], timeout=30)
        self.assertEqual(child.returncode, 79)
        self.assertFalse(new.exists())
        with self.assertRaises(u.Rejected):
            u.status(new)
        u.init(new, TARGET, POLICY, self.keys, allow_test_keys=True)
        self.assertEqual(u.status(new), dict(active=None, pending=None, completed=0))

    def test_init_preserves_existing_and_concurrently_created_directories(self):
        new = self.root.parent / "new"
        publish = u._publish_station

        def reserve(stage, root):
            root.mkdir()
            publish(stage, root)

        with patch.object(u, "_publish_station", reserve), self.assertRaises(OSError):
            u.init(new, TARGET, POLICY, self.keys, allow_test_keys=True)
        self.assertEqual(list(new.iterdir()), [])
        self.assertEqual(list(new.parent.glob(".halveth-init-*")), [])
        with self.assertRaises(FileExistsError):
            u.init(new, TARGET, POLICY, self.keys, allow_test_keys=True)
        self.assertEqual(list(new.iterdir()), [])

    def test_incomplete_or_ambiguous_policy_fails_closed(self):
        for i, sql in enumerate((
                "DROP TABLE policy", "DELETE FROM policy", "INSERT INTO policy SELECT * FROM policy",
                "UPDATE policy SET target=x'00'", "UPDATE policy SET policy_id=zeroblob(31)",
                "UPDATE policy SET keys=zeroblob(1)", "UPDATE policy SET target=hex(zeroblob(16))")):
            root = self.root.parent / f"bad{i}"
            u.init(root, TARGET, POLICY, self.keys, allow_test_keys=True)
            with closing(sqlite3.connect(root / u.DATABASE)) as db, db:
                db.execute(sql)
            for operation, args in ((u.status, ()), (u.recover, ()), (u.apply, self.job)):
                with self.subTest(sql=sql, operation=operation.__name__), self.assertRaisesRegex(u.Rejected, "policy"):
                    operation(root, *args)
            with closing(sqlite3.connect(root / u.DATABASE)) as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 0)

    def test_read_checks_the_open_file_and_enforces_the_limit(self):
        image = self.paths[2]
        with patch.object(os, "fstat", wraps=os.fstat) as checked:
            self.assertEqual(u.bounded(image, len(IMAGE)), IMAGE)
        checked.assert_called()
        with self.assertRaisesRegex(u.Rejected, "exceeds"):
            u.bounded(image, len(IMAGE) - 1)
        if os.name == "nt":
            # A synthetic attribute response also exercises the rejection
            # branch when creating an actual Windows link is not permitted.
            import stat
            from unittest.mock import Mock
            kernel = Mock()
            kernel.CreateFileW.return_value = 41

            def reparse(handle, kind, info, size):
                info[0] = stat.FILE_ATTRIBUTE_REPARSE_POINT
                return 1

            kernel.GetFileInformationByHandleEx.side_effect = reparse
            with patch.object(u.ctypes, "WinDLL", return_value=kernel), self.assertRaisesRegex(OSError, "reparse"):
                u.bounded(image, len(IMAGE))
            self.assertTrue(kernel.CreateFileW.call_args.args[5] & 0x00200000)
            kernel.CloseHandle.assert_called_once()

    def test_rejects_link_on_open(self):
        link = self.root.parent / "image-link"
        try:
            link.symlink_to(self.paths[2])
        except OSError as error:
            if getattr(error, "winerror", None) == 1314:
                self.skipTest("Windows symbolic-link privilege unavailable")
            raise
        # A stale pre-check must never authorize the subsequent open.
        with patch.object(Path, "is_symlink", return_value=False), self.assertRaises(OSError):
            u.bounded(link, len(IMAGE))

    @unittest.skipUnless(os.name == "posix", "POSIX special file")
    def test_fifo_rejected_without_waiting_for_a_writer(self):
        fifo = self.root.parent / "fifo"
        os.mkfifo(fifo)
        p = subprocess.run([sys.executable, HERE.with_name("node_update.py"), "apply",
                            self.root, *self.paths[:2], fifo], capture_output=True, timeout=5)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn(b"regular file", p.stderr)

    def test_version_history_is_local_to_each_station(self):
        other = self.root.parent / "second"
        u.init(other, TARGET, POLICY, self.keys, allow_test_keys=True)
        u.apply(self.root, *self.job)
        next_job = signed(request=2, version=(1, 0, 1), image=b"next")[1]
        u.apply(self.root, *next_job)
        self.assertEqual(u.apply(other, *self.job)["version"], "1.0.0")
        self.assertEqual(u.status(self.root)["active"]["version"], "1.0.1")

    def test_request_addresses_are_injective_and_not_hash_projections(self):
        a = b"HALVETH inert locator model 397\n"
        b = b"HALVETH inert locator model 621\n"
        c = b"HALVETH inert unrelated update\n"
        pa, pb = u.artifact_hashes(a), u.artifact_hashes(b)
        self.assertNotEqual(a, b)
        self.assertTrue(all(x != y for x, y in zip(pa, pb)))
        self.assertEqual((pa[0][:1] + pa[1][:1]).hex(), "b970")
        self.assertEqual(pa[0][:1] + pa[1][:1], pb[0][:1] + pb[1][:1])
        # Even if the former full-width locator is occupied, it is not an address
        # in this layout. Preserve that file rather than adopting it.
        old = self.root / "packages" / (pa[0][:16] + pa[1][:16]).hex()
        old.write_bytes(a)
        jobs = [signed(image=x, request=i + 1, version=(1, 0, i))[1]
                for i, x in enumerate((a, b, c))]
        receipts = [u.apply(self.root, *job) for job in jobs]
        self.assertEqual(len({r["package_id"] for r in receipts}), 3)
        for r, job in zip(receipts, jobs):
            self.assertEqual(r["package_id"], "req-" + r["request"])
            self.assertEqual((self.root / "packages" / r["package_id"]).read_bytes(), job[2])
            self.assertEqual(u.apply(self.root, *job), r)
        self.assertEqual(old.read_bytes(), a)
        self.assertEqual(u.status(self.root), dict(active=receipts[-1], pending=None, completed=3))
        self.assertEqual(u.package_id(bytes(16)), "req-" + "00" * 16)
        self.assertEqual(u.package_id(bytes([255]) * 16), "req-" + "ff" * 16)
        for invalid in (bytes(15), bytes(17), "00" * 16):
            with self.assertRaises(u.Rejected):
                u.package_id(invalid)

    def test_same_bytes_under_distinct_requests_have_separate_addresses(self):
        first = u.apply(self.root, *self.job)
        second_job = signed(request=2, version=(1, 0, 1), image=IMAGE)[1]
        second = u.apply(self.root, *second_job)
        self.assertNotEqual(first["package_id"], second["package_id"])
        for field in ("sha512", "sha3_512"):
            self.assertEqual(first[field], second[field])
        self.assertEqual(len(list((self.root / "packages").iterdir())), 2)
        self.assertEqual(u.apply(self.root, *self.job), first)
        self.assertEqual(u.status(self.root), dict(active=second, pending=None, completed=2))

    def test_occupied_paths_reject_before_accept_and_do_not_block_later_jobs(self):
        first = u.apply(self.root, *self.job)
        b = signed(request=2, image=b"second package", version=(1, 0, 1))[1]
        c = signed(request=3, image=b"third package", version=(1, 0, 2))[1]
        final, staging = u._package_paths(self.root, u.BODY.unpack(b[0])[2])
        expected = dict(active=first, pending=None, completed=1)
        for path in (final, staging):
            for contents in (b"unrelated data", b[2]):
                with self.subTest(path=path.name, contents=contents):
                    path.write_bytes(contents)
                    with self.assertRaisesRegex(u.Rejected, "already occupied"):
                        u.apply(self.root, *b)
                    self.assertEqual(path.read_bytes(), contents)
                    self.assertEqual(u.status(self.root), expected)
                    with closing(u.connect(self.root)) as db:
                        self.assertEqual(db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 1)
                    path.unlink()
        final.mkdir()
        with self.assertRaisesRegex(u.Rejected, "already occupied"):
            u.apply(self.root, *b)
        final.rmdir()
        # Leave the conflicting final file in place: C must still be admitted.
        final.write_bytes(b"operator-owned bytes")
        third = u.apply(self.root, *c)
        self.assertEqual(final.read_bytes(), b"operator-owned bytes")
        self.assertEqual(u.apply(self.root, *self.job), first)
        self.assertEqual(u.status(self.root), dict(active=third, pending=None, completed=2))

    @unittest.skipUnless(os.name == "posix", "POSIX link test")
    def test_dangling_link_is_an_occupied_request_path(self):
        path, _ = u._package_paths(self.root, u.BODY.unpack(self.job[0])[2])
        target = self.root.parent / "absent"
        path.symlink_to(target)
        with self.assertRaisesRegex(u.Rejected, "already occupied"):
            u.apply(self.root, *self.job)
        self.assertTrue(path.is_symlink())
        self.assertFalse(target.exists())
        self.assertEqual(u.status(self.root), dict(active=None, pending=None, completed=0))

    def test_late_publication_conflict_never_overwrites_or_discards_pending_job(self):
        first = u.apply(self.root, *self.job)
        b = signed(request=2, image=b"second package", version=(1, 0, 1))[1]
        c = signed(request=3, image=b"third package", version=(1, 0, 2))[1]
        final, staging = u._package_paths(self.root, u.BODY.unpack(b[0])[2])
        rename = u._rename_noreplace

        def occupy_before_rename(src, dst):
            self.assertEqual(dst, final)
            dst.write_bytes(b"late operator file")
            rename(src, dst)

        with patch.object(u, "_rename_noreplace", side_effect=occupy_before_rename):
            with self.assertRaises(OSError):
                u.apply(self.root, *b)
        self.assertEqual(final.read_bytes(), b"late operator file")
        self.assertEqual(staging.read_bytes(), b[2])
        pending = u.status(self.root)
        self.assertEqual(pending["active"], first)
        self.assertEqual(pending["pending"]["state"], "installing")
        with closing(u.connect(self.root)) as db:
            row = db.execute("SELECT body, proof, image FROM jobs WHERE id=?",
                             (u.BODY.unpack(b[0])[2],)).fetchone()
            self.assertEqual(tuple(row), b)
        with self.assertRaisesRegex(u.Rejected, "stored package differs"):
            u.recover(self.root)
        with self.assertRaisesRegex(u.Rejected, "requires recovery"):
            u.apply(self.root, *c)
        self.assertEqual(u.status(self.root), pending)
        # Operator resolution only inside the temporary test directory.
        saved = self.root.parent / "saved-conflict"
        final.rename(saved)
        self.assertEqual(u.recover(self.root)["version"], "1.0.1")
        self.assertEqual(saved.read_bytes(), b"late operator file")
        self.assertEqual(final.read_bytes(), b[2])
        self.assertFalse(staging.exists())
        third = u.apply(self.root, *c)
        self.assertEqual(u.status(self.root), dict(active=third, pending=None, completed=3))

    def test_newer_approval_does_not_cancel_pending_work(self):
        u.apply(self.root, *self.job)
        pending = signed(request=2, version=(1, 0, 1), image=b"pending")[1]
        newer = signed(request=3, version=(1, 0, 2), image=b"newer")[1]
        with closing(u.connect(self.root)) as db:
            u.accept(self.root, db, *pending)
        with self.assertRaisesRegex(u.Rejected, "requires recovery"):
            u.apply(self.root, *newer)
        self.assertEqual(u.recover(self.root)["version"], "1.0.1")
        self.assertEqual(u.apply(self.root, *newer)["version"], "1.0.2")


if __name__ == "__main__":
    if sys.argv[1:2] == ["interrupt"]:
        interrupted(Path(sys.argv[2]), sys.argv[3])
    else:
        unittest.main(verbosity=2)
