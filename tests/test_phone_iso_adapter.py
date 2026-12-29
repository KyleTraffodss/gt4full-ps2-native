"""Synthetic transport tests only; no real ADB subprocess/device."""
import re
import shlex
import unittest
from unittest.mock import patch
from test_inspect_iso import fixture
from tools import inspect_phone_iso as phone
from tools.inspect_iso import SECTOR


class FakeADB:
    def __init__(self, raw, path, *, devices=None, change=False, truncate=False):
        self.raw=bytes(raw)
        self.path=path
        self.devices=(devices if devices is not None else
                      b"List of devices attached\nFAKE01\tdevice\n\n")
        self.change,self.truncate=change,truncate
        self.events=[]
        self.stats=0

    def __call__(self, argv):
        self.events.append(argv)
        if argv==["fake-adb","devices"]:
            return self.devices
        if argv[:4]!=["fake-adb","-s","FAKE01","exec-out"] or len(argv)!=5:
            raise AssertionError("Unexpected ADB call")
        cmd=argv[4]
        quoted=shlex.quote(self.path)
        if cmd=="test -f {p} && test ! -L {p} && stat -c '%s %i %Y %y' {p}".format(p=quoted):
            self.stats+=1
            inode=2 if self.change and self.stats>1 else 1
            return f"{len(self.raw)} {inode} 1000 2000-01-01 00:00:00.000000000 +0000\n".encode()
        match=re.fullmatch(r"dd if=(.*?) bs=2048 skip=([0-9]+) count=([0-9]+) 2>/dev/null",cmd)
        if not match or shlex.split(match[1])!=[self.path]:
            raise AssertionError("Nonmetadata command or incorrect file quote")
        skip,count=map(int,match.groups()[1:])
        if not 1<=count<=phone.MAX_SECTORS_PER_REQUEST:
            raise AssertionError("Unbounded sector count")
        data=self.raw[skip*SECTOR:(skip+count)*SECTOR]
        return data[:-1] if self.truncate else data


class PhoneAdapterTests(unittest.TestCase):
    path=phone.ROOT+"Synthetic owner's file; literal.iso"

    def check(self, raw=None, **kwargs):
        mock=FakeADB(fixture() if raw is None else raw,self.path)
        result=phone.inspect_phone(self.path,adb="fake-adb",device="FAKE01",
                                   runner=mock,**kwargs)
        self.assertEqual(mock.stats,2)
        return result,mock

    def test_metadata_only_command_allowlist_and_quotes(self):
        r,mock=self.check(expected_serial="TEST-12345")
        self.assertTrue(r["serial_match"])
        self.assertEqual(r["metadata_scope"],"single_iso9660")
        self.assertEqual(r["udf"]["recognition"],"none")
        self.assertGreater(r["transport"]["sector_requests"],0)
        self.assertLess(r["transport"]["sector_bytes"],2*len(mock.raw))
        self.assertNotIn(self.path,str(r))
        self.assertNotIn("FAKE01",str(r))
        self.assertNotIn("sha256",r)

    def test_primary_limited_is_explicit(self):
        raw=fixture()+bytearray(4*SECTOR)
        raw[18*SECTOR:18*SECTOR+7]=b"\0BEA01\x01"
        r,_=self.check(raw,primary_only=True)
        self.assertEqual(r["metadata_scope"],"primary_iso9660_only")
        self.assertEqual(r["udf"]["recognition"],"incomplete")
        self.assertEqual(r["udf"]["filesystem_support"],"unresolved")
        self.assertEqual(r["primary_volume_size_bytes"],28*SECTOR)
        self.assertEqual(r["image_size_bytes"],32*SECTOR)
        with self.assertRaisesRegex(ValueError,"Hybrid UDF"):
            self.check(raw)

    def test_path_guards_before_device_contact(self):
        for path in (phone.ROOT+"../bad.iso",phone.ROOT+"*.iso",phone.ROOT+"bad\n.iso",
                     phone.ROOT+"nested/file.iso",phone.ROOT+"abc.bin","/storage/emulated/0/else.iso"):
            with self.subTest(path=path):
                with self.assertRaises(ValueError):
                    phone.inspect_phone(path,runner=lambda _: self.fail("Unexpected device command"))

    def test_exactly_one_authorized_device(self):
        for devices in (b"List of devices attached\n",
                        b"List of devices attached\nFAKE01\tunauthorized\n",
                        b"List of devices attached\nFAKE01\tdevice\nFAKE02\tdevice\n",
                        b"garbled"):
            with self.subTest(devices=devices):
                mock=FakeADB(fixture(),self.path,devices=devices)
                with self.assertRaises(ValueError):
                    phone.inspect_phone(self.path,adb="fake-adb",runner=mock)
                self.assertEqual(len(mock.events),1)
        mock=FakeADB(fixture(),self.path)
        with self.assertRaisesRegex(ValueError,"does not match"):
            phone.inspect_phone(self.path,adb="fake-adb",device="FAKE02",runner=mock)
        self.assertEqual(len(mock.events),1)

    def test_short_read_and_snapshot_change(self):
        mock=FakeADB(fixture(),self.path,truncate=True)
        with self.assertRaisesRegex(ValueError,"unexpected byte count"):
            phone.inspect_phone(self.path,adb="fake-adb",runner=mock)
        mock=FakeADB(fixture(),self.path,change=True)
        with self.assertRaisesRegex(ValueError,"changed during inspection"):
            phone.inspect_phone(self.path,adb="fake-adb",runner=mock)

    def test_aligned_split_requests_and_hard_budgets(self):
        raw=bytes(258*SECTOR)
        mock=FakeADB(raw,self.path)
        reader=phone.AdbMetadataStream("fake-adb","FAKE01",self.path,runner=mock)
        reader.seek(13)
        count=256*SECTOR
        self.assertEqual(reader.read(count),raw[13:13+count])
        self.assertEqual(reader.requests,3)
        self.assertEqual(reader.transport_bytes,257*SECTOR)
        with patch.object(phone,"MAX_TRANSPORT_BYTES",reader.transport_bytes):
            events=len(mock.events)
            with self.assertRaisesRegex(ValueError,"budget"):
                reader.read(1)
            self.assertEqual(len(mock.events),events)
        with patch.object(phone,"MAX_REQUESTS",reader.requests):
            events=len(mock.events)
            with self.assertRaisesRegex(ValueError,"budget"):
                reader.read(1)
            self.assertEqual(len(mock.events),events)
        with self.assertRaises(ValueError):
            reader.seek(-1)
        reader.seek(len(raw))
        with self.assertRaises(ValueError):
            reader.read(1)


if __name__=="__main__":
    unittest.main()
