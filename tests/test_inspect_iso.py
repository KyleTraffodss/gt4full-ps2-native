import hashlib
import struct
import tempfile
import unittest
from pathlib import Path
from tools.inspect_iso import inspect, SECTOR


def record(block, length, name, flag=0):
    r = bytearray(33 + len(name) + (len(name) % 2 == 0))
    r[0] = len(r)
    struct.pack_into("<I", r, 2, block)
    struct.pack_into(">I", r, 6, block)
    struct.pack_into("<I", r, 10, length)
    struct.pack_into(">I", r, 14, length)
    r[25] = flag
    struct.pack_into("<H", r, 28, 1)
    struct.pack_into(">H", r, 30, 1)
    r[32] = len(name)
    r[33:33 + len(name)] = name
    return r


def fixture():
    data = bytearray(24 * SECTOR)
    p = 16 * SECTOR
    data[p:p + 7] = b"\x01CD001\x01"
    data[p + 40:p + 72] = b"SYNTHETIC_TEST".ljust(32, b" ")
    struct.pack_into("<H", data, p + 128, SECTOR)
    root = record(20, SECTOR, b"\0", 2)
    data[p + 156:p + 156 + len(root)] = root
    config = b"BOOT2 = cdrom0:\\TEST_123.45;1\r\n"
    entries = root + record(20, SECTOR, b"\1", 2) + record(21, len(config), b"SYSTEM.CNF;1")
    data[20 * SECTOR:20 * SECTOR + len(entries)] = entries
    data[21 * SECTOR:21 * SECTOR + len(config)] = config
    return data


class InspectorTests(unittest.TestCase):
    def test_boot_and_hash(self):
        raw = fixture()
        with tempfile.TemporaryDirectory() as d:
            path = Path(d, "synthetic.iso")
            path.write_bytes(raw)
            result = inspect(path, True)
            self.assertEqual(result["serial"], "TEST-12345")
            self.assertEqual(result["volume_id"], "SYNTHETIC_TEST")
            self.assertEqual(result["sha256"], hashlib.sha256(raw).hexdigest())
            self.assertEqual(path.read_bytes(), raw)

    def test_reject_invalid(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d, "invalid.iso")
            path.write_bytes(b"invalid")
            with self.assertRaises(ValueError):
                inspect(path)

    def test_reject_truncated(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d, "truncated.iso")
            path.write_bytes(fixture()[:21 * SECTOR])
            with self.assertRaises(ValueError):
                inspect(path)


if __name__ == "__main__":
    unittest.main()
