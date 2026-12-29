"""Synthetic PSU fixture tests; manually built using reference directory offsets."""
import errno
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import psu_format as psu
import save_manager as sm


def reference_record(mode, size, name):
    # Independent test layout writes integer bytes directly, no codec writer.
    rec = bytearray(512)
    rec[0:2] = mode.to_bytes(2, "little")
    rec[4:8] = size.to_bytes(4, "little")
    rec[8:16] = b"\0\x05\x04\x03\x02\x01\xd0\x07"
    rec[24:32] = b"\0\x05\x04\x03\x02\x01\xd0\x07"
    raw_name = name.encode("ascii")
    rec[64:64 + len(raw_name)] = raw_name
    return bytes(rec)


def reference_fixture(root, entries):
    arr = bytearray(reference_record(0x8427, len(entries) + 2, root))
    arr.extend(reference_record(0x8427, 0, "."))
    arr.extend(reference_record(0x8427, 0, ".."))
    for name, payload in entries:
        arr.extend(reference_record(0x8417, len(payload), name))
        arr.extend(payload)
        arr.extend(bytes(((len(payload) + 1023) // 1024) * 1024 - len(payload)))
    return bytes(arr)


class PsuTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.store = sm.Store(self.base / "private")
        self.entries = [("ZERO", b""), ("ONE", b"a"), ("B1023", bytes(range(255)) * 4 + b"xyz"),
                        ("B1024", b"\xff" * 1024), ("B1025", b"w" * 1025)]
        self.raw = reference_fixture("TEST-00001", self.entries)
        self.source = self.base / "fixture.bin"
        self.source.write_bytes(self.raw)

    def assertCode(self, code, method, *args):
        with self.assertRaises((psu.PsuError, sm.SaveError)) as ctx:
            method(*args)
        self.assertEqual(code, ctx.exception.code)

    def test_independent_fixture_boundaries(self):
        obj = psu.parse(self.raw, "TEST-00001")
        self.assertEqual(obj.payload, dict(self.entries))
        self.assertEqual(sorted(map(len, obj.payload.values())), [0, 1, 1023, 1024, 1025])
        self.assertEqual(sm.detect(self.source), psu.FORMAT)
        self.assertEqual(sm.inspect_source(self.source).identity_basis, "psu_root_name_only")
        self.assertEqual(sm.inspect_source(self.source).source_hash, hashlib.sha256(self.raw).hexdigest())

    def test_export_layout_independent_read(self):
        blob = psu.encode("TEST-00001", dict(self.entries), "TEST-00001")
        self.assertEqual(blob, psu.encode("TEST-00001", dict(reversed(self.entries)), "TEST-00001"))
        self.assertNotEqual(blob, self.raw)  # timestamps/order normalized, not byte identity.
        self.assertEqual(int.from_bytes(blob[4:8], "little"), len(self.entries) + 2)
        self.assertEqual(blob[512 + 64:512 + 66], b".\0")
        self.assertEqual(blob[1024 + 64:1024 + 67], b"..\0")
        off = 1536
        values = {}
        for _ in self.entries:
            self.assertEqual(int.from_bytes(blob[off:off + 2], "little"), 0x8417)
            n = int.from_bytes(blob[off + 4:off + 8], "little")
            name = blob[off + 64:off + 96].split(b"\0", 1)[0].decode("ascii")
            off += 512
            values[name] = blob[off:off + n]
            pad = (n + 1023) // 1024 * 1024
            self.assertEqual(blob[off + n:off + pad], bytes(pad - n))
            off += pad
        self.assertEqual(off, len(blob))
        self.assertEqual(values, dict(self.entries))

    def test_end_to_end_slots_and_input_unchanged(self):
        source_mtime = self.source.stat().st_mtime_ns
        first = self.store.import_source(self.source, "A", "TEST-00001")
        backup = self.store.backup("A")
        out = self.base / "save.psu"
        info = self.store.export_psu("A", out, "TEST-00001")
        self.assertTrue(info["normalized_metadata"])
        self.assertEqual(info["container_sha256"], hashlib.sha256(out.read_bytes()).hexdigest())
        second = self.store.import_source(out, "B", "TEST-00001")
        self.assertEqual(first["pointer"]["digest"], second["pointer"]["digest"])
        folder = self.base / "exported"
        self.store.export("B", folder)
        self.assertEqual(sm.inspect_folder(folder).payload, dict(self.entries))
        changed = self.base / "changed.psu"
        changed.write_bytes(reference_fixture("TEST-00001", [("NEW", b"new")]))
        self.store.import_source(changed, "A", "TEST-00001")
        self.store.restore("A", backup)
        self.assertEqual(self.store.current("A"), first["pointer"])
        self.assertEqual(self.store.current("B"), second["pointer"])
        self.assertEqual(self.source.read_bytes(), self.raw)
        self.assertEqual(self.source.stat().st_mtime_ns, source_mtime)
        self.assertCode("DEST_EXISTS", self.store.export_psu, "A", out, "TEST-00001")

    def test_target_name_only_region(self):
        raw = reference_fixture("BASCUS-97328GAMEDATA", [("DUMMY", b"not game data")])
        obj = psu.parse(raw, "SCUS-97328")
        self.assertEqual(obj.game_id, "SCUS-97328")
        self.assertCode("REGION_MISMATCH", psu.parse, raw, "SCUS-97329")
        self.assertCode("REGION_UNKNOWN", psu.parse, reference_fixture("XSCUS-97328", []))
        self.assertCode("REGION_UNKNOWN", psu.parse, reference_fixture("BESCES-51719GAMEDATA", []))
        self.assertCode("REGION_MISMATCH", psu.encode, "BASCUS-97328GAMEDATA", {}, "TEST-00001")

    def test_malformed_records_and_count(self):
        self.assertCode("UNSUPPORTED", psu.parse, b"short")
        self.assertCode("CORRUPT", psu.parse, self.raw[:800])
        self.assertCode("CORRUPT", psu.parse, self.raw[:-1])
        self.assertCode("CORRUPT", psu.parse, self.raw + b"\0")
        d = bytearray(self.raw)
        d[512 + 64:512 + 65] = b"x"
        self.assertCode("CORRUPT", psu.parse, bytes(d))
        d = bytearray(self.raw)
        struct.pack_into("<I", d, 4, psu.MAX_ENTRIES + 3)
        self.assertCode("OVERSIZE", psu.parse, bytes(d))
        d = bytearray(self.raw)
        struct.pack_into("<H", d, 1536, 0x8427)
        self.assertCode("CORRUPT", psu.parse, bytes(d))  # nested dir not supported
        d = bytearray(self.raw)
        struct.pack_into("<H", d, 1536, 0x841F) # copy-protected metadata not normalized
        self.assertCode("UNSUPPORTED", psu.parse, bytes(d))
        d = bytearray(self.raw)
        struct.pack_into("<H", d, 1536, 0xA417) # hidden metadata not normalized
        self.assertCode("UNSUPPORTED", psu.parse, bytes(d))
        d = bytearray(self.raw)
        struct.pack_into("<H", d, 1536, 0xC417)
        self.assertCode("UNSUPPORTED", psu.parse, bytes(d))
        d = bytearray(self.raw)
        struct.pack_into("<I", d, 1536 + 4, 0xFFFFFFFF)
        self.assertCode("OVERSIZE", psu.parse, bytes(d))

    def test_strict_padding_and_unsafe_names(self):
        raw = bytearray(reference_fixture("TEST-00001", [("ONE", b"a")]))
        raw[-1] = 0x55
        self.assertCode("UNSUPPORTED", psu.parse, bytes(raw))
        raw = bytearray(reference_fixture("TEST-00001", [("ONE", b"a")]))
        raw[1536 + 68] = 0x55
        self.assertCode("CORRUPT", psu.parse, bytes(raw))
        for name in ("../a", "C:secret", "NUL", "a/b", "A.", "save-manifest.json"):
            with self.subTest(name=name):
                self.assertCode("UNSAFE_NAME", psu.parse, reference_fixture("TEST-00001", [(name, b"x")]))
        self.assertCode("DUPLICATE_NAME", psu.parse, reference_fixture("TEST-00001", [("Data", b"x"), ("DATA", b"y")]))

    def test_invalid_import_keeps_slot_and_export_fault(self):
        ptr = self.store.import_source(self.source, "a", "TEST-00001")["pointer"]
        bad = self.base / "truncated.psu"
        bad.write_bytes(self.raw[:-1])
        self.assertCode("CORRUPT", self.store.import_source, bad, "a", "TEST-00001")
        self.assertEqual(self.store.current("a"), ptr)
        out = self.base / "fault.psu"
        def fault(phase):
            if phase == "payload_write":
                raise OSError(errno.ENOSPC, "injected")
        self.store.fault = fault
        with self.assertRaises(OSError):
            self.store.export_psu("a", out, "TEST-00001")
        self.assertFalse(out.exists())
        self.assertEqual(self.store.current("a"), ptr)

    def test_cli_adapter_explicit_root(self):
        script = str(Path(sm.__file__))
        def run(*args):
            return subprocess.run([sys.executable, "-B", script, *map(str, args)],
                                  capture_output=True, text=True, check=False)
        inspect = run("inspect", self.source, "--expected-id", "TEST-00001")
        self.assertEqual(inspect.returncode, 0, inspect.stderr)
        result = json.loads(inspect.stdout)
        self.assertEqual(result["format"], "psu-flat-v1")
        self.assertFalse(result["in_game_verified"])
        imp = run("--store", self.store.root, "import", self.source, "--slot", "a", "--expected-id", "TEST-00001")
        self.assertEqual(imp.returncode, 0, imp.stderr)
        out = self.base / "new.psu"
        miss = run("--store", self.store.root, "export", "--slot", "a", "--out", out, "--format", "psu")
        self.assertEqual(miss.returncode, 2, miss.stderr)
        self.assertFalse(out.exists())
        exp = run("--store", self.store.root, "export", "--slot", "a", "--out", out, "--format", "psu", "--root-name", "TEST-00001")
        self.assertEqual(exp.returncode, 0, exp.stderr)
        self.assertEqual(psu.parse(out.read_bytes()).payload, dict(self.entries))


if __name__ == "__main__":
    unittest.main()
