import hashlib
import struct
import tempfile
import unittest
from pathlib import Path
from tools.inspect_iso import inspect, SECTOR


def dual(data, offset, value, count):
    data[offset:offset+count]=value.to_bytes(count,"little")
    data[offset+count:offset+2*count]=value.to_bytes(count,"big")


def record(block,length,name,flag=0):
    r=bytearray(33+len(name)+(len(name)%2==0))
    r[0]=len(r)
    dual(r,2,block,4)
    dual(r,10,length,4)
    r[25]=flag
    dual(r,28,1,2)
    r[32]=len(name)
    r[33:33+len(name)]=name
    return r


def elf_fixture():
    # Only synthetic metadata and one 32-bit authored zero word.
    elf=bytearray(88)
    elf[:7]=b"\x7fELF\x01\x01\x01"
    struct.pack_into("<HHIIIIIHHHHHH",elf,16,2,8,1,0x100000,52,0,0,52,32,1,0,0,0)
    struct.pack_into("<IIIIIIII",elf,52,1,84,0x100000,0x100000,4,4,5,4)
    return elf


def fixture(boot=b"cdrom0:\\sub\\test_123.45;1", config_override=None, duplicate=False):
    data=bytearray(28*SECTOR)
    p=16*SECTOR
    data[p:p+7]=b"\x01CD001\x01"
    data[p+40:p+72]=b"SYNTHETIC_TEST".ljust(32,b" ")
    dual(data,p+80,28,4)
    dual(data,p+120,1,2)
    dual(data,p+124,1,2)
    dual(data,p+128,SECTOR,2)
    data[17*SECTOR:17*SECTOR+7]=b"\xffCD001\x01"
    root=record(20,SECTOR,b"\0",2)
    data[p+156:p+156+len(root)]=root
    config=config_override if config_override is not None else b"BOOT2 = "+boot+b"\r\n"
    entries=root+record(20,SECTOR,b"\1",2)+record(21,len(config),b"SYSTEM.CNF;1")+record(22,SECTOR,b"SUB",2)
    data[20*SECTOR:20*SECTOR+len(entries)]=entries
    data[21*SECTOR:21*SECTOR+len(config)]=config
    elf=elf_fixture()
    children=record(22,SECTOR,b"\0",2)+record(20,SECTOR,b"\1",2)+record(23,len(elf),b"TEST_123.45;1")
    if duplicate:
        children+=record(24,len(elf),b"TEST_123.45;2")
    data[22*SECTOR:22*SECTOR+len(children)]=children
    data[23*SECTOR:23*SECTOR+len(elf)]=elf
    return data


class InspectorTests(unittest.TestCase):
    def check(self,raw,**kwargs):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d,"synthetic.iso")
            p.write_bytes(raw)
            try:
                return inspect(p,**kwargs)
            finally:
                self.assertEqual(p.read_bytes(),raw)

    def reject(self,raw,pattern):
        with self.assertRaisesRegex(ValueError,pattern):
            self.check(raw)

    def test_boot_and_hash(self):
        raw=fixture()
        r=self.check(raw,with_hash=True,expected_serial="TEST-12345",expected_region="USA")
        self.assertEqual(r["serial"],"TEST-12345")
        self.assertEqual(r["volume_id"],"SYNTHETIC_TEST")
        self.assertEqual(r["sha256"],hashlib.sha256(raw).hexdigest())
        self.assertTrue(r["serial_match"])
        self.assertFalse(r["region_match"])
        self.assertEqual(r["boot_elf"]["entry"],0x100000)
        self.assertEqual(r["boot_elf"]["load_segments"][0]["file_size"],4)
        self.assertEqual(r["boot_elf"]["machine"],8)

    def test_reject_invalid(self):
        self.reject(b"invalid","2048-byte")

    def test_reject_truncated(self):
        self.reject(fixture()[:21*SECTOR],"Declared ISO size")

    def test_version_ambiguity(self):
        self.reject(fixture(b"cdrom0:\\sub\\test_123.45",duplicate=True),"ambiguously")
        self.assertEqual(self.check(fixture(duplicate=True))["serial"],"TEST-12345")
        self.assertEqual(self.check(fixture(b"cdrom0:\\sub\\test_123.45"))["serial"],"TEST-12345")

    def test_unsafe_and_missing_boot_paths(self):
        self.reject(fixture(b"cdrom0:\\sub\\..\\test_123.45;1"),"Unsafe")
        self.reject(fixture(b"host:\\sub\\test_123.45;1"),"absolute cdrom0")
        self.reject(fixture(b"cdrom0:\\sub\\test_999.99;1"),"path missing")
        self.reject(fixture(config_override=b"BOOT2 = cdrom0:\\a\nBOOT2 = cdrom0:\\b"),"duplicate BOOT2")

    def test_both_endian(self):
        raw=fixture()
        raw[16*SECTOR+85]^=1
        self.reject(raw,"both-endian")
    def test_overlap_and_out_of_image(self):
        raw=fixture()
        dual(raw,22*SECTOR+68+2,22,4)
        self.reject(raw,"overlaps metadata")
        raw=fixture()
        dual(raw,22*SECTOR+68+2,28,4)
        self.reject(raw,"outside declared volume")
    def test_multivolume_and_udf(self):
        raw=fixture()
        dual(raw,16*SECTOR+120,2,2)
        self.reject(raw,"Multi-volume")
        raw=fixture()
        raw[18*SECTOR+1:18*SECTOR+6]=b"NSR02"
        self.reject(raw,"UDF")
    def test_elf_header_and_segment(self):
        raw=fixture()
        raw[23*SECTOR]=0
        self.reject(raw,"not ELF32")
        raw=fixture()
        struct.pack_into("<I",raw,23*SECTOR+52+16,1000)
        self.reject(raw,"segment outside")
        raw=fixture()
        struct.pack_into("<I",raw,23*SECTOR+24,0x101000)
        self.reject(raw,"entry not")

if __name__=="__main__":
    unittest.main()
