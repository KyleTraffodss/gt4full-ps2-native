"""Original synthetic fixtures only; no proprietary save payload."""
import errno
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import save_manager as sm


def make_fixture(root, game_id="TEST-00001", files=None):
    files = files if files is not None else {"DATA.BIN": b"\x00\xff\r\nA", "META.DAT": b"fixture\0"}
    root.mkdir()
    entries = []
    for name, data in files.items():
        (root / name).write_bytes(data)
        entries.append({"name": name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()})
    manifest = {"format": "folder-v1", "game_id": game_id, "entries": entries}
    (root / sm.MANIFEST).write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


class SaveManagerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.store = sm.Store(self.base / "private")
        self.src = self.base / "fixture"
        self.manifest = make_fixture(self.src)

    def assertError(self, code, func, *args):
        with self.assertRaises(sm.SaveError) as ctx:
            func(*args)
        self.assertEqual(code, ctx.exception.code)

    def source_snapshot(self):
        return {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.src.iterdir()}

    def install(self):
        return self.store.import_folder(self.src, "A", "TEST-00001")["pointer"]

    def change(self):
        p = self.base / "changed"
        make_fixture(p, files={"DATA.BIN": b"new", "META.DAT": b""})
        return p

    def modify_manifest(self, function):
        p = self.src / sm.MANIFEST
        obj = json.loads(p.read_text(encoding="utf-8"))
        function(obj)
        p.write_text(json.dumps(obj), encoding="utf-8")

    def test_inspect_and_region(self):
        obj = sm.inspect_folder(self.src, "TEST-00001")
        self.assertEqual(obj.manifest["game_id"], "TEST-00001")
        self.assertEqual(obj.payload["DATA.BIN"], b"\0\xff\r\nA")
        self.assertError("REGION_MISMATCH", sm.inspect_folder, self.src, "SCUS-97328")
        self.assertError("INVALID_ID", sm.inspect_folder, self.src, "../bad")

    def test_roundtrip_byte_exact_input_unchanged(self):
        before = self.source_snapshot()
        one = self.install()
        out = self.base / "export"
        self.store.export("a", out)
        two = self.store.import_folder(out, "B", "TEST-00001")["pointer"]
        self.assertEqual(one["digest"], two["digest"])
        self.assertEqual(sm.inspect_folder(self.src).payload, sm.inspect_folder(out).payload)
        self.assertEqual(self.source_snapshot(), before)
        self.assertError("DEST_EXISTS", self.store.export, "a", out)
        self.assertEqual(sm.inspect_folder(out).digest, one["digest"])

    def test_backup_restore_multi_slot(self):
        a = self.install()
        b = self.store.import_folder(self.src, "B", "TEST-00001")["pointer"]
        backup = self.store.backup("a")
        changed = self.store.import_folder(self.change(), "a", "TEST-00001")["pointer"]
        self.assertNotEqual(a, changed)
        self.assertEqual(b, self.store.current("B"))
        self.assertError("MISSING_INPUT", self.store.restore, "B", backup)
        self.store.restore("a", backup)
        self.assertEqual(a, self.store.current("A"))
        self.assertEqual(b, self.store.current("B"))

    def test_corrupt_payload(self):
        (self.src / "DATA.BIN").write_bytes(b"WRONG")
        self.assertError("HASH_MISMATCH", sm.inspect_folder, self.src)
        self.assertError("HASH_MISMATCH", self.store.import_folder, self.src, "a", "TEST-00001")
        self.assertIsNone(self.store.current("a"))

    def test_truncated_payload(self):
        (self.src / "DATA.BIN").write_bytes(b"\0")
        self.assertError("HASH_MISMATCH", sm.inspect_folder, self.src)

    def test_duplicate_json_and_malformed(self):
        p = self.src / sm.MANIFEST
        p.write_text('{"format":"folder-v1","format":"folder-v1"}', encoding="utf-8")
        self.assertError("CORRUPT", sm.inspect_folder, self.src)
        p.write_text('{"format":', encoding="utf-8")
        self.assertError("CORRUPT", sm.inspect_folder, self.src)

    def test_malformed_schema_boolean_size(self):
        self.modify_manifest(lambda x: x["entries"][0].update(size=True))
        self.assertError("CORRUPT", sm.inspect_folder, self.src)

    def test_oversize_declared_and_actual(self):
        self.modify_manifest(lambda x: x["entries"][0].update(size=sm.MAX_TOTAL + 1))
        self.assertError("OVERSIZE", sm.inspect_folder, self.src)
        self.modify_manifest(lambda x: x["entries"][0].update(size=1))
        self.assertError("OVERSIZE", sm.inspect_folder, self.src)

    def test_oversize_count(self):
        self.modify_manifest(lambda x: x.update(entries=[x["entries"][0]] * (sm.MAX_ENTRIES + 1)))
        self.assertError("OVERSIZE", sm.inspect_folder, self.src)

    def test_unsupported_formats(self):
        for ext in (".ps2", ".psu", ".max", ".psv", ".cbs", ".state"):
            p = self.base / ("fake" + ext)
            p.write_bytes(b"synthetic")
            self.assertError("UNSUPPORTED", sm.detect, p)
        os_folder = self.base / "bare"
        os_folder.mkdir()
        self.assertError("UNSUPPORTED", sm.inspect_folder, os_folder)
        self.modify_manifest(lambda x: x.update(format="folder-v99"))
        self.assertError("UNSUPPORTED", sm.inspect_folder, self.src)

    def test_duplicate_and_unsafe_names(self):
        template = self.manifest
        for name in ["../outside", "a/b", "C:foo", "CON", "NUL.bin", "foo.", "foo ", "a\u0000b", "\\\\host\\share", "save-manifest.json"]:
            with self.subTest(name=name):
                x = json.loads(json.dumps(template))
                x["entries"][0]["name"] = name
                (self.src / sm.MANIFEST).write_text(json.dumps(x), encoding="utf-8")
                self.assertError("UNSAFE_NAME", sm.inspect_folder, self.src)
        x = json.loads(json.dumps(template))
        x["entries"].append({**x["entries"][0], "name": "data.bin"})
        (self.src / sm.MANIFEST).write_text(json.dumps(x), encoding="utf-8")
        self.assertError("DUPLICATE_NAME", sm.inspect_folder, self.src)

    def test_unlisted_files(self):
        (self.src / "unlisted").mkdir()
        self.assertError("CORRUPT", sm.inspect_folder, self.src)

    def test_hardlink_rejected(self):
        import os
        p = self.src / "DATA.BIN"
        try:
            os.link(p, self.base / "outside")
        except OSError as exc:
            self.skipTest(f"hardlink unavailable errno={exc.errno}")
        self.assertError("UNSAFE_PATH", sm.inspect_folder, self.src)

    def test_symlink_rejected_when_available(self):
        p = self.src / "DATA.BIN"
        outside = self.base / "outside"
        outside.write_bytes(p.read_bytes())
        p.unlink()
        try:
            p.symlink_to(outside)
        except OSError as exc:
            self.skipTest(f"symlink privilege unavailable errno={exc.errno}")
        self.assertError("UNSAFE_PATH", sm.inspect_folder, self.src)

    def test_slot_and_export_escape(self):
        self.assertError("INVALID_SLOT", self.store.current, "../bad")
        self.assertError("INVALID_SLOT", self.store.current, "CON")
        self.install()
        self.assertError("UNSAFE_PATH", self.store.export, "a", self.store.root / "out")
        self.assertError("CORRUPT", self.store.restore, "a", "../outside")

    def test_lock_blocks_same_slot_not_independent(self):
        self.install()
        with self.store._locked("a"):
            self.assertError("SLOT_BUSY", self.store.current, "a")
            self.assertIsNone(self.store.current("b"))
        self.assertIsNotNone(self.store.current("a"))

    def test_simulated_full_disk_all_transaction_phases(self):
        before = self.install()
        second = self.store.import_folder(self.src, "B", "TEST-00001")["pointer"]
        changed = self.change()
        snap = self.source_snapshot()
        for failed_phase in ("payload_write", "before_recheck", "backup_write", "pointer_write", "before_publish", "after_publish"):
            def fault(phase):
                if phase == failed_phase:
                    raise OSError(errno.ENOSPC, "injected, no disk filled")
            with self.subTest(phase=failed_phase):
                self.store.fault = fault
                with self.assertRaises(OSError) as ctx:
                    self.store.import_folder(changed, "a", "TEST-00001")
                self.assertEqual(ctx.exception.errno, errno.ENOSPC)
                self.store.fault = lambda _: None
                self.assertEqual(self.store.current("a"), before)
                self.assertEqual(self.store.current("b"), second)
                self.assertEqual(self.source_snapshot(), snap)
                self.assertEqual(sm.Store(self.store.root).current("a"), before)

    def test_initial_publish_failure_has_no_pointer(self):
        def fault(phase):
            if phase == "after_publish":
                raise OSError(errno.ENOSPC, "injected")
        self.store.fault = fault
        with self.assertRaises(OSError):
            self.install()
        self.assertIsNone(sm.Store(self.store.root).current("a"))

    def test_restore_transaction_failure(self):
        self.install()
        backup = self.store.backup("a")
        newer = self.store.import_folder(self.change(), "a", "TEST-00001")["pointer"]
        def fault(phase):
            if phase == "after_publish":
                raise OSError(errno.ENOSPC, "injected")
        self.store.fault = fault
        with self.assertRaises(OSError):
            self.store.restore("a", backup)
        self.assertEqual(sm.Store(self.store.root).current("a"), newer)

    def test_export_failure_cleanup(self):
        prior = self.install()
        def fault(phase):
            if phase == "payload_write":
                raise OSError(errno.ENOSPC, "injected")
        self.store.fault = fault
        out = self.base / "export"
        with self.assertRaises(OSError):
            self.store.export("a", out)
        self.assertFalse(out.exists())
        self.assertEqual(sm.Store(self.store.root).current("a"), prior)

    def test_backup_digest_corruption_rejected(self):
        prior = self.install()
        backup = self.store.backup("a")
        p = self.store.root / "a" / "backups" / (backup + ".json")
        value = json.loads(p.read_text(encoding="utf-8"))
        value["digest"] = "0" * 64
        p.write_text(json.dumps(value), encoding="utf-8")
        self.assertError("HASH_MISMATCH", self.store.restore, "a", backup)
        self.assertEqual(prior, self.store.current("a"))

    def test_guest_generation_corruption_rejected(self):
        prior = self.install()
        p = self.store.root / "a" / "generations" / prior["generation"] / "DATA.BIN"
        p.write_bytes(b"WRONG")
        self.assertError("HASH_MISMATCH", self.store.current, "a")

    def test_slot_region_stays_consistent(self):
        prior = self.install()
        p = self.base / "other"
        make_fixture(p, "SCUS-97328")
        self.assertError("REGION_MISMATCH", self.store.import_folder, p, "a", "SCUS-97328")
        self.assertEqual(prior, self.store.current("a"))

    def test_real_process_exit_before_and_after_publish(self):
        before = self.install()
        changed = self.change()
        script = """import sys, os
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import save_manager as sm
def fault(phase):
    if phase == sys.argv[4]:
        os._exit(71)
sm.Store(Path(sys.argv[2]), fault=fault).import_folder(Path(sys.argv[3]), "a", "TEST-00001")
"""
        for phase in ("before_publish", "after_publish"):
            result = subprocess.run([sys.executable, "-B", "-c", script, str(Path(sm.__file__).parent),
                                     str(self.store.root), str(changed), phase], capture_output=True, text=True)
            self.assertEqual(71, result.returncode, result.stderr)
            observed = sm.Store(self.store.root).current("a")
            if phase == "before_publish":
                self.assertEqual(before, observed)
            else:
                self.assertNotEqual(before, observed)
                self.assertEqual(sm.inspect_folder(changed).digest, observed["digest"])
            # Reopen verifies pointer and complete payload, not an interrupted stage.

    def test_cli_actual_exit_and_claim(self):
        script = str(Path(sm.__file__))
        result = subprocess.run([sys.executable, script, "inspect", str(self.src), "--expected-id", "TEST-00001"],
                                capture_output=True, text=True, check=False)
        self.assertEqual(0, result.returncode, result.stderr)
        obj = json.loads(result.stdout)
        self.assertEqual("PASS", obj["status"])
        self.assertEqual("declared_folder_manifest_only", obj["identity_basis"])
        self.assertFalse(obj["in_game_verified"])
        result = subprocess.run([sys.executable, script, "inspect", str(self.src), "--expected-id", "SCUS-97328"],
                                capture_output=True, text=True, check=False)
        self.assertEqual(2, result.returncode)
        self.assertEqual("REGION_MISMATCH", json.loads(result.stdout)["code"])


if __name__ == "__main__":
    unittest.main()
