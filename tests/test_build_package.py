"""Adversarial, lightweight tests of deterministic local synthetic APK packaging."""
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
import os
import struct
import tempfile
import warnings
import zipfile
from scripts import package_apk as ap

class BuildPackagerTest(TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.base=self.root/"base.apk"
        self.dex=self.root/"dex"
        self.dex.mkdir()
        self.lib=self.root/"libps2kit.so"
        self.out=self.root/"out.apk"
        self.lib.write_bytes(b"\x7fELF\x02\x01"+b"\x00"*10+struct.pack("<HH",3,183)+b"\x00"*44)
        (self.dex/"classes.dex").write_bytes(b"dex\n035\x00"+b"\x00"*104)
        self.make_base([("AndroidManifest.xml",b"synthetic manifest")])

    def make_base(self,entries,stamp=(2000,1,1,0,0,0)):
        with zipfile.ZipFile(self.base,"w") as z:
            for name,data in entries:
                i=zipfile.ZipInfo(name,stamp)
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore",UserWarning)
                    z.writestr(i,data)

    def run_pack(self):
        ap.package(self.base,self.dex,self.lib,self.out)

    def assert_rejected(self):
        with self.assertRaises(ValueError):
            self.run_pack()
        self.assertFalse(self.out.exists())

    def test_reproducible_zip_order_timestamp(self):
        items=[("AndroidManifest.xml",b"fake manifest"),("res/layout/main.xml",b"synthetic")]
        self.make_base(items)
        self.run_pack()
        before=self.out.read_bytes()
        # Different producer times and order must normalize.
        self.out.unlink()
        self.make_base(list(reversed(items)),stamp=(2020,4,5,6,7,8))
        os.utime(self.lib,(1234567890,1234567890))
        self.run_pack()
        self.assertEqual(before,self.out.read_bytes())
        ap.verify(self.out)

    def test_duplicate_exact(self):
        self.make_base([("AndroidManifest.xml",b"x"),("AndroidManifest.xml",b"y")])
        self.assert_rejected()

    def test_duplicate_casefold(self):
        self.make_base([("AndroidManifest.xml",b"x"),("androidmanifest.xml",b"y")])
        self.assert_rejected()

    def test_traversal_paths(self):
        for name in ("res/../evil","/res/evil","res\\evil","res//evil","C:/res/evil","res/./evil"):
            with self.subTest(name=name):
                self.make_base([("AndroidManifest.xml",b"x"),(name.replace("\\","/"),b"y")])
                if "\\" in name:
                    raw=self.base.read_bytes()
                    self.base.write_bytes(raw.replace(b"res/evil",b"res\\evil"))
                self.assert_rejected()

    def test_symlink_zip_entry(self):
        with zipfile.ZipFile(self.base,"w") as z:
            z.writestr("AndroidManifest.xml",b"x")
            i=zipfile.ZipInfo("res/link")
            i.create_system=3
            i.external_attr=0o120777 << 16
            z.writestr(i,b"target")
        self.assert_rejected()

    def test_preexisting_dex_or_lib_rejected(self):
        for name in ("classes.dex",ap.LIB,"assets/unknown.bin"):
            with self.subTest(name=name):
                self.make_base([("AndroidManifest.xml",b"x"),(name,b"y")])
                self.assert_rejected()

    def test_missing_manifest(self):
        self.make_base([("resources.arsc",b"x")])
        self.assert_rejected()

    def test_missing_dex(self):
        (self.dex/"classes.dex").unlink()
        self.assert_rejected()

    def test_noncontiguous_dex(self):
        (self.dex/"classes3.dex").write_bytes((self.dex/"classes.dex").read_bytes())
        self.assert_rejected()

    def test_invalid_dex_magic(self):
        (self.dex/"classes.dex").write_bytes(b"x"*112)
        self.assert_rejected()

    def test_missing_library(self):
        self.lib.unlink()
        self.assert_rejected()

    def test_wrong_machine(self):
        b=bytearray(self.lib.read_bytes())
        struct.pack_into("<H",b,18,62)
        self.lib.write_bytes(b)
        self.assert_rejected()

    def test_output_already_exists(self):
        self.out.write_bytes(b"preserve")
        with self.assertRaises(ValueError):
            self.run_pack()
        self.assertEqual(self.out.read_bytes(),b"preserve")

    def test_size_cap(self):
        with patch.object(ap,"MAX_ENTRY",100):
            self.assert_rejected()
        with patch.object(ap,"MAX_TOTAL",150):
            self.assert_rejected()

    def test_verify_rejects_missing_payload(self):
        with self.assertRaises(ValueError):
            ap.verify(self.base)
