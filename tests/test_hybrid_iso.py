"""Independent synthetic oracle for bounded primary ISO / UDF anchor metadata."""

import io
import json
import hashlib
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools.inspect_iso import inspect, inspect_stream

BLOCK = 2048  # byte-layout oracle, not imported from the parser
PRIMARY = 64
PHYSICAL = 640
ANCHOR_LBAS = (256, PHYSICAL - 1 - 256, PHYSICAL - 1)
ROOT, CONFIG, SUB, BOOT = 40, 41, 42, 43
MAIN, RESERVE, EXTENT_BLOCKS = 280, 300, 16


def dual(data, off, value, width):
    """ISO9660 both-byte-order numerical format."""
    data[off:off + width] = value.to_bytes(width, "little")
    data[off + width:off + 2 * width] = value.to_bytes(width, "big")


def record(block, length, identifier, directory=False):
    # ECMA-119 directory record minimum and even-byte boundary.
    r = bytearray(33 + len(identifier) + (len(identifier) % 2 == 0))
    r[0] = len(r)
    dual(r, 2, block, 4)
    dual(r, 10, length, 4)
    r[18:25] = bytes((126, 12, 29, 0, 0, 0, 0))
    r[25] = 2 if directory else 0
    dual(r, 28, 1, 2)
    r[32] = len(identifier)
    r[33:33 + len(identifier)] = identifier
    return r


def crc_oracle(body):
    """Direct polynomial long-division recurrence (CRC-ITU-T, initial 0)."""
    value = 0
    for octet in body:
        value ^= octet << 8
        for _ in range(8):
            value = ((value << 1) ^ (0x1021 if value & 0x8000 else 0)) & 0xffff
    return value


def tag_sum(tag):
    return (sum(tag[:4]) + sum(tag[5:16])) & 0xff


def recognition_sector(identifier, typ=0, ver=1):
    sector = bytearray(BLOCK)
    sector[0:7] = bytes((typ,)) + identifier + bytes((ver,))
    return sector


def anchor(lba, *, main=(EXTENT_BLOCKS * BLOCK, MAIN),
           reserve=(EXTENT_BLOCKS * BLOCK, RESERVE), version=2,
           tag_lba=None, crc_len=496, reserved_tag=0, reserved_body=0):
    """A synthetically authored 512-byte AVDP plus zero sector padding.

    Extent tuples are (byte_length, logical_sector_location). CRC is
    independently calculated, even when adversarial fields are supplied.
    No VDS is authored: a valid envelope does not prove a UDF filesystem.
    """
    descriptor = bytearray(BLOCK)
    struct.pack_into("<HHBBHHHI", descriptor, 0, 2, version, 0, reserved_tag,
                     1, 0, crc_len, lba if tag_lba is None else tag_lba)
    struct.pack_into("<IIII", descriptor, 16, *main, *reserve)
    descriptor[32] = reserved_body
    struct.pack_into("<H", descriptor, 8, crc_oracle(descriptor[16:16 + crc_len]))
    descriptor[4] = tag_sum(descriptor[:16])
    return descriptor


def place(raw, block, data):
    raw[block * BLOCK:block * BLOCK + len(data)] = data


def fixture(*, physical=PHYSICAL, primary=PRIMARY, vrs=(), anchors=False):
    """Natively constructed fixture; no source ISO, disc executable or asset."""
    raw = bytearray(physical * BLOCK)
    pvd = bytearray(BLOCK)
    pvd[:7] = b"\x01CD001\x01"
    pvd[8:40] = b"ORACLE".ljust(32, b" ")
    pvd[40:72] = b"ORACLE_SYNTHETIC".ljust(32, b" ")
    dual(pvd, 80, primary, 4)
    dual(pvd, 120, 1, 2)
    dual(pvd, 124, 1, 2)
    dual(pvd, 128, BLOCK, 2)
    pvd[881] = 1
    root = record(ROOT, BLOCK, b"\0", True)
    pvd[156:156 + len(root)] = root
    place(raw, 16, pvd)
    place(raw, 17, b"\xffCD001\x01")
    for lba, descriptor in enumerate(vrs, 18):
        place(raw, lba, recognition_sector(descriptor))
    cfg = b"BOOT2 = cdrom0:\\APP\\TEST_321.09;1\r\n"
    entries = root + record(ROOT, BLOCK, b"\1", True)
    entries += record(CONFIG, len(cfg), b"SYSTEM.CNF;1")
    entries += record(SUB, BLOCK, b"APP", True)
    place(raw, ROOT, entries)
    place(raw, CONFIG, cfg)
    elf = bytearray(88)
    elf[:7] = b"\x7fELF\x01\x01\x01"
    struct.pack_into("<HHIIIIIHHHHHH", elf, 16, 2, 8, 1, 0x100000,
                     52, 0, 0, 52, 32, 1, 0, 0, 0)
    struct.pack_into("<IIIIIIII", elf, 52, 1, 84, 0x100000, 0x100000,
                     4, 4, 5, 4)
    # The authored executable word is just zero, not game code.
    entries = record(SUB, BLOCK, b"\0", True)
    entries += record(ROOT, BLOCK, b"\1", True)
    entries += record(BOOT, len(elf), b"TEST_321.09;1")
    place(raw, SUB, entries)
    place(raw, BOOT, elf)
    if anchors:
        for lba in ANCHOR_LBAS:
            place(raw, lba, anchor(lba))
    return raw


VRS = (b"BEA01", b"NSR02", b"TEA01")


class CountedReader(io.BytesIO):
    def __init__(self, raw):
        super().__init__(raw)
        self.reads = []

    def read(self, count=-1):
        start = self.tell()
        data = super().read(count)
        self.reads.append((start, len(data)))
        return data


class HybridPrimaryOracleTests(unittest.TestCase):
    def inspect_bytes(self, raw, **kwargs):
        stream = CountedReader(raw)
        result = inspect_stream(stream, len(raw), **kwargs)
        self.assertEqual(stream.getvalue(), bytes(raw), "input must not be modified")
        self.assertTrue(all(0 <= p <= p + n <= len(raw) for p, n in stream.reads))
        return result, stream.reads

    def limited(self, raw):
        result, _ = self.inspect_bytes(raw, primary_only=True,
                                       expected_serial="TEST-32109")
        self.assertEqual(result["metadata_scope"], "primary_iso9660_only")
        self.assertEqual(result["size_bytes"], len(raw))
        self.assertEqual(result["image_size_bytes"], len(raw))
        self.assertEqual(result["primary_volume_size_bytes"], PRIMARY * BLOCK)
        self.assertEqual(result["volume_id"], "ORACLE_SYNTHETIC")
        self.assertEqual(result["serial"], "TEST-32109")
        self.assertTrue(result["serial_match"])
        self.assertIsNone(result["region_inferred_from_serial"])
        self.assertEqual(result["boot_elf"]["machine"], 8)
        self.assertEqual(result["boot_elf"]["class"], "ELF32")
        self.assertEqual(result["boot_elf"]["entry"], 0x100000)
        return result["udf"]

    def rejects(self, raw, *, primary_only=False, pattern=None):
        with self.assertRaisesRegex(ValueError, pattern or r".+"):
            self.inspect_bytes(raw, primary_only=primary_only)

    def test_crc_reference_vector(self):
        # ECMA-167 Part 3 7.2.6: independent published three-octet vector.
        self.assertEqual(crc_oracle(bytes.fromhex("70 6a 77")), 0x3299)
        # Standard CRC-16/XMODEM check vector, initial zero.
        self.assertEqual(crc_oracle(b"123456789"), 0x31c3)

    def test_equal_volume_strict(self):
        raw = fixture(physical=PRIMARY)
        result, _ = self.inspect_bytes(raw)
        self.assertEqual(result["metadata_scope"], "single_iso9660")
        self.assertEqual(result["image_size_bytes"], PRIMARY * BLOCK)
        self.assertEqual(result["primary_volume_size_bytes"], PRIMARY * BLOCK)
        self.assertEqual(result["udf"]["recognition"], "none")
        self.assertEqual(result["udf"]["filesystem_support"], "not_detected")
        self.assertEqual(self.limited(raw)["recognition"], "none")

    def test_declared_smaller_explicit_only(self):
        raw = fixture()
        self.rejects(raw, pattern="Declared ISO size")
        udf = self.limited(raw)
        self.assertEqual(udf["recognition"], "none")
        self.assertEqual(udf["filesystem_support"], "not_detected")

    def test_declared_larger_rejected_even_explicit(self):
        raw = fixture(physical=PRIMARY, primary=PRIMARY + 1)
        self.rejects(raw)
        self.rejects(raw, primary_only=True)

    def test_recognition_but_absent_anchors(self):
        for nsr in (b"NSR02", b"NSR03"):
            with self.subTest(nsr=nsr):
                raw = fixture(vrs=(b"BEA01", nsr, b"TEA01"))
                self.rejects(raw, pattern="UDF")
                udf = self.limited(raw)
                self.assertEqual(udf["recognition"], "recognized")
                self.assertEqual(udf["recognition_ids"], ["BEA01", nsr.decode(), "TEA01"])
                self.assertEqual(udf["filesystem_support"], "unresolved")
                self.assertTrue(udf["anchors"])
                self.assertTrue(all(a["status"] == "absent" for a in udf["anchors"]))

    def test_unknown_or_incomplete_recognition(self):
        for ids in ((b"BEA01", b"NSR04", b"TEA01"), (b"BEA01",),
                    (b"NSR02",), (b"TEA01", b"BEA01", b"NSR03"),
                    (b"BEA01", b"NSR02", b"NSR03", b"TEA01")):
            with self.subTest(ids=ids):
                raw = fixture(vrs=ids)
                self.rejects(raw, pattern="UDF")
                udf = self.limited(raw)
                self.assertEqual(udf["recognition"], "incomplete")
                self.assertEqual(udf["filesystem_support"], "unresolved")

    def test_recognition_wrong_structure_fields(self):
        for field in (0, 6):
            with self.subTest(field=field):
                raw = fixture(vrs=VRS)
                raw[19 * BLOCK + field] = 7
                self.rejects(raw, pattern="UDF")
                self.assertEqual(self.limited(raw)["recognition"], "incomplete")

    def test_valid_anchor_envelopes_preserve_unresolved_scope(self):
        raw = fixture(vrs=VRS, anchors=True)
        self.rejects(raw, pattern="UDF")
        udf = self.limited(raw)
        self.assertEqual(udf["recognition"], "recognized")
        self.assertEqual(udf["filesystem_support"], "unresolved")
        by_lba = {a["lba"]: a for a in udf["anchors"]}
        self.assertEqual(set(by_lba), set(ANCHOR_LBAS))
        for lba in ANCHOR_LBAS:
            self.assertEqual(by_lba[lba]["status"], "valid")
            self.assertEqual(by_lba[lba]["main_extent"],
                             {"lba": MAIN, "length_bytes": EXTENT_BLOCKS * BLOCK})
            self.assertEqual(by_lba[lba]["reserve_extent"],
                             {"lba": RESERVE, "length_bytes": EXTENT_BLOCKS * BLOCK})
        # Extents contain only zero bytes, not any actual UDF directory or VDS.
        self.assertFalse(any(raw[MAIN * BLOCK:(MAIN + EXTENT_BLOCKS) * BLOCK]))

    def test_anchor_alone_strict_rejects(self):
        raw = fixture(physical=PHYSICAL, primary=PHYSICAL, anchors=True)
        self.rejects(raw, pattern="UDF")
        result, _ = self.inspect_bytes(raw, primary_only=True)
        self.assertEqual(result["metadata_scope"], "primary_iso9660_only")
        self.assertEqual(result["udf"]["recognition"], "none")
        self.assertEqual(result["udf"]["filesystem_support"], "unresolved")

    def test_anchor_version_3_is_valid_metadata(self):
        raw = fixture(vrs=(b"BEA01", b"NSR03", b"TEA01"))
        place(raw, 256, anchor(256, version=3))
        a = next(a for a in self.limited(raw)["anchors"] if a["lba"] == 256)
        self.assertEqual(a["status"], "valid")

    def test_anchor_checksum_and_body_crc_corruption(self):
        for offset in (4, 16):
            with self.subTest(offset=offset):
                raw = fixture(vrs=VRS)
                descriptor = anchor(256)
                descriptor[offset] ^= 1  # checksum or CRC payload, independently
                place(raw, 256, descriptor)
                udf = self.limited(raw)
                a = next(a for a in udf["anchors"] if a["lba"] == 256)
                self.assertEqual(a["status"], "invalid")
                self.assertTrue(a["error"])
                self.assertEqual(udf["filesystem_support"], "unresolved")

    def test_anchor_semantically_invalid_with_recomputed_integrity(self):
        cases = [
            {"version": 1}, {"tag_lba": 255}, {"crc_len": 15}, {"crc_len": 4096},
            {"reserved_tag": 1}, {"reserved_body": 1},
            {"main": (EXTENT_BLOCKS * BLOCK, PHYSICAL)},
            {"reserve": (EXTENT_BLOCKS * BLOCK, PHYSICAL - 8)},
            {"main": (EXTENT_BLOCKS * BLOCK + 1, MAIN)},
            {"main": (15 * BLOCK, MAIN)},
            {"main": (EXTENT_BLOCKS * BLOCK, 0)},
            {"reserve": (EXTENT_BLOCKS * BLOCK, MAIN + 1)},
            {"main": (EXTENT_BLOCKS * BLOCK, 250)},
        ]
        for kwargs in cases:
            with self.subTest(kwargs=kwargs):
                raw = fixture(vrs=VRS)
                place(raw, 256, anchor(256, **kwargs))
                udf = self.limited(raw)
                a = next(a for a in udf["anchors"] if a["lba"] == 256)
                self.assertEqual(a["status"], "invalid", kwargs)
                self.assertTrue(a["error"])
                self.assertEqual(udf["filesystem_support"], "unresolved")

    def test_primary_root_config_file_bounds(self):
        # Physical bytes exist after declared primary volume; do not permit
        # directory, config, or ELF reads into that physical tail.
        for record_offset in (16 * BLOCK + 156, ROOT * BLOCK + 68,
                              SUB * BLOCK + 68):
            with self.subTest(record_offset=record_offset):
                raw = fixture(vrs=VRS)
                dual(raw, record_offset + 2, PRIMARY, 4)
                self.rejects(raw, primary_only=True)

    def test_multivolume_and_malformed_primary_stay_rejected(self):
        for off in (120, 124, 128):
            with self.subTest(field=off):
                raw = fixture(vrs=VRS)
                dual(raw, 16 * BLOCK + off, 2, 2)
                self.rejects(raw, primary_only=True)
        raw = fixture(vrs=VRS)
        raw[16 * BLOCK + 85] ^= 1
        self.rejects(raw, primary_only=True, pattern="both-endian")
        raw = fixture()
        place(raw, 17, raw[16 * BLOCK:17 * BLOCK])
        place(raw, 18, b"\xffCD001\x01")
        self.rejects(raw, primary_only=True, pattern="Multiple primary")

    def test_short_and_nonblock_images(self):
        for raw in (b"", b"not an ISO", bytes(BLOCK * 16),
                    fixture(physical=PRIMARY)[:-1]):
            with self.subTest(length=len(raw)):
                self.rejects(raw)
                self.rejects(raw, primary_only=True)

    def test_metadata_reads_are_bounded(self):
        raw = fixture(vrs=VRS, anchors=True)
        result, reads = self.inspect_bytes(raw, primary_only=True)
        self.assertEqual(result["udf"]["filesystem_support"], "unresolved")
        self.assertLess(sum(n for _, n in reads), 64 * 1024)
        for start, length in reads:
            if start + length > PRIMARY * BLOCK:
                self.assertTrue(any(lb * BLOCK <= start <= start + length <=
                                    (lb + 1) * BLOCK for lb in ANCHOR_LBAS),
                                (start, length))
        # No VDS or file-system traversal from the detected anchor extents.
        for start, length in reads:
            for lb in (MAIN, RESERVE):
                self.assertTrue(start + length <= lb * BLOCK or
                                start >= (lb + EXTENT_BLOCKS) * BLOCK)

    def test_path_hash_and_explicit_cli_preserve_image(self):
        raw = fixture(vrs=VRS, anchors=True)
        script = Path(__file__).resolve().parents[1] / "tools" / "inspect_iso.py"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "synthetic-hybrid.iso"
            path.write_bytes(raw)
            result = inspect(path, with_hash=True, primary_only=True)
            self.assertEqual(result["sha256"], hashlib.sha256(raw).hexdigest())
            command = [sys.executable, "-B", str(script), "--iso", str(path)]
            strict = subprocess.run(command, capture_output=True, text=True,
                                    timeout=30, check=False)
            self.assertEqual(strict.returncode, 2, strict.stderr)
            self.assertIn("UDF", strict.stderr)
            limited = subprocess.run(command + ["--primary-metadata-only"],
                                     capture_output=True, text=True, timeout=30,
                                     check=False)
            self.assertEqual(limited.returncode, 0, limited.stderr)
            value = json.loads(limited.stdout)
            self.assertEqual(value["metadata_scope"], "primary_iso9660_only")
            self.assertEqual(value["udf"]["filesystem_support"], "unresolved")
            self.assertEqual(path.read_bytes(), raw)


if __name__ == "__main__":
    unittest.main()
