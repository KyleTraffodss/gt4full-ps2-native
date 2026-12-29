"""W3 adversarial synthetic AOT parser / generator, no external binaries."""
import hashlib
import json
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
import build_aot_fixture as build
import aot_translate as aot

def mutate(b,offset,value):
    b=bytearray(b);struct.pack_into("<I",b,offset,value);return bytes(b)

class Adversarial(unittest.TestCase):
    def test_canonical_elf_and_corrupt_variants(self):
        words=[0x03e00008,0]
        b=build.make_elf(words,b"\xff")
        self.assertEqual(aot.parse_elf(b),(words,b"\xff"+bytes(4095)))
        corrupt=[
            b[:115], b[:-1], b+b"\0",
            mutate(b,24,build.DATA), mutate(b,28,0), # entry & ph offset
            mutate(b,56,0), mutate(b,68,0xffffffff), # RX off & filesz
            mutate(b,76,7), mutate(b,88,4096), # RX WX & overlapping RW
            mutate(b,92,build.TEXT), mutate(b,108,5), # RW VA & flags
            b[:116]+b"\x01"+b[117:], # header padding
        ]
        for i,x in enumerate(corrupt):
            with self.subTest(case=i), self.assertRaises(ValueError): aot.parse_elf(x)
        with self.assertRaises(ValueError):build.make_elf([],b"")
        with self.assertRaises(ValueError):build.make_elf(words,bytes(4097))

    def test_reject_delay_reserved_and_invalid_static_target(self):
        regs=[0]*32; regs[31]=build.RETURN; data=bytes(4096)
        bad=[([0x03e00008],"MISSING_DELAY_SLOT",build.TEXT),
             ([0x08040000,0x03e00008,0],"CONTROL_IN_DELAY_SLOT",build.TEXT+4),
             ([0x08080000,0],"STATIC_TARGET_UNMAPPED",build.TEXT),
             ([0x0000000c],"UNSUPPORTED_SPECIAL",build.TEXT),
             ([0x00200000],"RESERVED_ENCODING",build.TEXT)]
        for words,reason,pc in bad:
            with self.subTest(reason=reason):
                cpp,m=aot.emit("test",0,words,regs,data)
                self.assertEqual((m["status"],m["fault"],m["fault_pc"]),("rejected",reason,pc))
                self.assertNotIn("s.tick(",cpp)

    def test_shared_indirect_dispatch_and_pre_delay(self):
        # Three JR sites in one function, a direct backward branch and a delay that changes rs.
        words=[0x03e00008,0x241f0000,0x03e00008,0,0x03e00008,0,0x1000fff9,0]
        cpp,m=aot.emit("test",0,words,[0]*32,bytes(4096))
        self.assertEqual(m["status"],"translated")
        self.assertEqual(cpp.count("switch(indirect)"),1)
        self.assertEqual(cpp.count("goto dispatch_indirect;"),3)
        self.assertLess(cpp.index("indirect=s.get(31);"),cpp.index("s.set(31,"))
        self.assertIn('default:s.fail("INDIRECT_TARGET_UNMAPPED",indirect_pc)',cpp)
        self.assertNotIn("switch(word",cpp)
        # A memory store to text is emitted through checked Store only, never a native code write.
        store_cpp,_=aot.emit("store",0,[0xac480000,0x03e00008,0],[0]*32,bytes(4096))
        self.assertIn("s.store(",store_cpp)
        runtime=(ROOT/"runtime/aot/runtime_preamble.inc").read_text()
        self.assertIn("addr<DATA||addr-DATA>SIZE-n",runtime)
        self.assertIn("if(!valid(addr,n))return",runtime)
        self.assertIn("STEP_LIMIT",runtime)

    def test_strict_json_and_hex_strings(self):
        self.assertEqual(build.number("24080007",32),0x24080007)
        self.assertEqual(build.number("00000010",32),16)
        self.assertEqual(build.number(10,32),10)
        for name in ("CON","aux","Com1","lpt9","../../x","x.json"):
            self.assertFalse(build.valid_ident(name))
        for v in (True,-1,2**32,"-1","_2","0x"):
            with self.subTest(v=v),self.assertRaises(ValueError): build.number(v,32)
        for raw in (b'{"x":1,"x":2}',b'{"x":NaN}',b'{"a":{"x":1,"x":2}}'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):build.strict_json(raw)

    def test_fixture_count_bound_accepts_current_corpus_and_rejects_excess(self):
        self.assertEqual(build.MAX_FIXTURES,192)
        self.assertEqual(aot.MAX_FIXTURES,build.MAX_FIXTURES)
        source=ROOT/"fixtures/aot"
        count=len(list(source.glob("*.json")))
        self.assertGreater(count,128)
        self.assertLessEqual(count,build.MAX_FIXTURES)
        with tempfile.TemporaryDirectory(prefix="w7-aot-bound-") as tmp:
            tmp=Path(tmp); out=tmp/"generated"; excess=tmp/"excess"; excess.mkdir()
            def run(script,*args):
                return subprocess.run([sys.executable,"-B",str(ROOT/"tools"/script),*map(str,args)],
                                      capture_output=True,text=True,timeout=120)
            # Build all real authored synthetic fixtures, no native compiler.
            b=run("build_aot_fixture.py","--fixtures",source,"--out",out)
            self.assertEqual(b.returncode,0,b.stderr)
            self.assertIn(f"generated {count} synthetic ELF fixtures", b.stdout)
            path=out/"fixture_manifest.json"
            manifest=json.loads(path.read_text())
            self.assertEqual(manifest["fixture_count"],count)
            a=run("aot_translate.py","--input-dir",out,"--out",out)
            self.assertEqual(a.returncode,0,a.stderr)
            report=out/"translation_manifest.json"; cpp=out/"aot_suite.cpp"
            self.assertEqual(len(json.loads(report.read_text())["fixtures"]),count)
            self.assertTrue(cpp.is_file())
            # A structurally valid manifest with one entry beyond the bound
            # must reject before trying to read any appended ELF.
            exemplar=manifest["fixtures"][0]
            manifest["fixtures"] += [{**exemplar,"id":f"extra_{i}","elf":f"extra_{i}.elf"}
                                     for i in range(build.MAX_FIXTURES+1-count)]
            manifest["fixture_count"]=len(manifest["fixtures"])
            self.assertEqual(manifest["fixture_count"],build.MAX_FIXTURES+1)
            path.write_text(json.dumps(manifest))
            a=run("aot_translate.py","--input-dir",out,"--out",out)
            self.assertNotEqual(a.returncode,0)
            self.assertIn("ValueError: bad fixture manifest",a.stderr)
            self.assertFalse(report.exists())
            self.assertFalse(cpp.exists())
            # A directory with 193 unique tiny valid fixtures must reject
            # before writing any new ELF, also invalidating the old manifest.
            for i in range(build.MAX_FIXTURES+1):
                ident=f"excess_{i}"
                (excess/f"{ident}.json").write_text(json.dumps({"id":ident,"words":["03e00008","00000000"]}))
            b=run("build_aot_fixture.py","--fixtures",excess,"--out",out)
            self.assertNotEqual(b.returncode,0)
            self.assertIn("ValueError: invalid fixture count",b.stderr)
            self.assertFalse(path.exists())
            self.assertFalse(report.exists())
            self.assertFalse(cpp.exists())
            self.assertEqual(len(list(out.glob("*.elf"))),count)

    def test_generation_determinism_and_stale_lifecycle(self):
        # TempDirectory is an owned test artifact; no project generated/ inputs are changed.
        with tempfile.TemporaryDirectory() as tmp:
            tmp=Path(tmp); src=tmp/"fixtures";out=tmp/"generated";src.mkdir()
            fixture=src/"t.json"
            source={"id":"t","words":["03e00008","00000000"],"initial_regs":{},"data_hex":""}
            fixture.write_text(json.dumps({**source,"expected":{"status":"deliberately wrong"}}))
            def run(script,*args):
                return subprocess.run([sys.executable,str(ROOT/"tools"/script),*map(str,args)],capture_output=True,text=True)
            def generate():
                self.assertEqual(run("build_aot_fixture.py","--fixtures",src,"--out",out).returncode,0)
                result=run("aot_translate.py","--input-dir",out,"--out",out)
                self.assertEqual(result.returncode,0,result.stderr)
                return (out/"aot_suite.cpp").read_bytes()
            self.assertEqual(generate(),generate())
            cpp=generate()
            fixture.write_text(json.dumps({**source,"expected":{"status":"different incorrect answer"}}))
            self.assertEqual(generate(),cpp)
            meta=json.loads((out/"translation_manifest.json").read_text())
            self.assertEqual(meta["cpp_sha256"],hashlib.sha256(cpp).hexdigest())
            # Malformed ELF despite matching manifest hash must fail and invalidate derived outputs.
            elf=out/"t.elf";elf.write_bytes(b"bad")
            mp=out/"fixture_manifest.json";m=json.loads(mp.read_text());m["fixtures"][0]["elf_sha256"]=hashlib.sha256(b"bad").hexdigest();mp.write_text(json.dumps(m))
            self.assertNotEqual(run("aot_translate.py","--input-dir",out,"--out",out).returncode,0)
            self.assertFalse((out/"aot_suite.cpp").exists());self.assertFalse((out/"translation_manifest.json").exists())
            generate()
            fixture.write_text('{"id":"t","id":"t","words":[0]}')
            self.assertNotEqual(run("build_aot_fixture.py","--fixtures",src,"--out",out).returncode,0)
            self.assertFalse((out/"aot_suite.cpp").exists());self.assertFalse((out/"translation_manifest.json").exists());self.assertFalse(mp.exists())
            self.assertTrue(elf.exists()) # old ELF ignored without manifest; no broad cleanup.

if __name__=="__main__":unittest.main()
