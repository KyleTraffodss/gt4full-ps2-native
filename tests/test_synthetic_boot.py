"""Independent metadata and negative tests of the disc build contract."""
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
import synthetic_boot as boot
import inspect_iso


class SyntheticBoot(unittest.TestCase):
    def setUp(self):
        self.file=ROOT/"fixtures/aot/A67_disc_startup.json"
        self.obj=json.loads(self.file.read_text())
        self.words=[int(w,16) for w in self.obj["words"]]
        self.data=bytes.fromhex(self.obj["data_hex"])
        self.elf=boot.executable(self.words,self.data)

    def test_primary_elf_metadata(self):
        image=boot.image(self.elf)
        r=inspect_iso.inspect_stream(io.BytesIO(image),len(image))
        self.assertEqual(r["boot2"],r"cdrom0:\DEMO.ELF;1")
        self.assertEqual(r["boot_elf"]["entry"],0x120008)
        rx,rw=r["boot_elf"]["load_segments"]
        self.assertEqual((rx["virtual_address"],rx["flags"],rx["file_size"]),(0x120000,5,72))
        self.assertEqual((rw["virtual_address"],rw["flags"],rw["file_size"],rw["memory_size"]),
                         (0x200000,6,8,4096))
        self.assertEqual(boot.decode(self.elf),(self.words,self.data))
        self.assertEqual(image[24*2048:24*2048+8200],self.elf)

    def test_invalid_profile_and_layout(self):
        for patch in (dict(boot_profile=None),dict(boot_profile=True),dict(boot_profile=""),
                      dict(bridge_mode="synthetic-host-services-v1")):
            with self.assertRaises(ValueError):
                boot.enabled({**self.obj,**patch})
        for words,data in [([0]*2,b"x"),([0]*257,b"x"),(self.words,b""),(self.words,bytes(1025))]:
            with self.assertRaises(ValueError):
                boot.executable(words,data)
        for offset in (4,5,16,18,24,28,44,52,68,76,84,100,104,108,112,4095,8191):
            raw=bytearray(self.elf)
            raw[offset]^=1
            with self.subTest(offset=offset),self.assertRaises(ValueError):
                boot.decode(bytes(raw))

    def test_manifest_integrity(self):
        with tempfile.TemporaryDirectory() as temp:
            fixtures=Path(temp)/"fixtures"
            fixtures.mkdir()
            out=Path(temp)/"out"
            src=fixtures/self.file.name
            src.write_bytes(self.file.read_bytes())
            def invoke(script,*args):
                return subprocess.run([sys.executable,"-B",str(ROOT/"tools"/script),*args,"--out",out],
                                      timeout=60,capture_output=True)
            def translate():
                return invoke("aot_translate.py","--input-dir",out)
            self.assertEqual(invoke("build_aot_fixture.py","--fixtures",fixtures).returncode,0)
            self.assertEqual(translate().returncode,0)
            disc=out/"A67_disc_startup.disc-fixture"
            initial=disc.read_bytes()
            manifest=out/"fixture_manifest.json"
            obj=json.loads(manifest.read_text())
            altered=bytearray(initial)
            altered[24*2048+8192]^=1
            disc.write_bytes(altered)
            for update in (False,True):
                if update:
                    obj["fixtures"][0]["disc_sha256"]=hashlib.sha256(altered).hexdigest()
                    manifest.write_text(json.dumps(obj))
                result=translate()
                self.assertNotEqual(result.returncode,0)
                self.assertIn(b"disc binding mismatch",result.stderr)
                self.assertFalse((out/"translation_manifest.json").exists())
                self.assertFalse((out/"aot_suite.cpp").exists())
            src.write_text(json.dumps({**self.obj,"initial_regs":{"28":1}}))
            self.assertNotEqual(invoke("build_aot_fixture.py","--fixtures",fixtures).returncode,0)
            self.assertFalse(manifest.exists())
