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

    @staticmethod
    def branch_word(op,rs,rt,offset):
        return (op<<26)|(rs<<21)|(rt<<16)|(offset&0xffff)

    def test_branch_likely_canonical_decode_and_predicate(self):
        cases=[("BEQL",0x14,None),("BNEL",0x15,None),
               ("BLEZL",0x16,0),("BGTZL",0x17,0),
               ("BLTZL",1,2),("BGEZL",1,3)]
        for name,op,fixed_rt in cases:
            self.assertIn(name,aot.CONTROL)
            self.assertIn(name,aot.LIKELY_BRANCH)
            for rs in range(32):
                for rt in (range(32) if fixed_rt is None else [fixed_rt]):
                    for offset in (-32768,-1,0,1,32767):
                        word=self.branch_word(op,rs,rt,offset)
                        self.assertEqual(aot.dec(word,build.TEXT),
                                         (name,(rs,rt,build.TEXT+4+4*offset)))
            a,b="s.get(8)","s.get(9)"
            expected={"BEQL":f"{a}=={b}","BNEL":f"{a}!={b}",
                      "BLEZL":f"!slt(0ULL,{a})","BGTZL":f"slt(0ULL,{a})",
                      "BLTZL":f"slt({a},0ULL)","BGEZL":f"!slt({a},0ULL)"}
            self.assertEqual(aot.predicate(name,8,9),expected[name])
            self.assertEqual(aot.predicate(name,8,9),aot.predicate(name[:-1],8,9))
        for op in (0x16,0x17):
            for rs in range(32):
                for rt in range(1,32):
                    word=self.branch_word(op,rs,rt,1)
                    with self.assertRaises(aot.Reject) as caught:
                        aot.dec(word,build.TEXT)
                    self.assertEqual((caught.exception.reason,caught.exception.pc,caught.exception.word),
                                     ("RESERVED_ENCODING",build.TEXT,word))
        for rt in (16,17,18,19):
            word=self.branch_word(1,8,rt,1)
            with self.assertRaises(aot.Reject) as caught:aot.dec(word,build.TEXT)
            self.assertEqual(caught.exception.reason,"UNSUPPORTED_OPCODE")

    def test_branch_likely_annuls_tick_and_side_effect_before_slot(self):
        regs=[0]*32;data=bytes(4096)
        # Offset 2 targets pc+12; false guard skips pc+4 and enters pc+8.
        # The slot changes rs, so comparison order is observable.
        slot=0x25080001 # ADDIU r8,r8,1
        cases=[(0x14,9),(0x15,9),(0x16,0),(0x17,0),(1,2),(1,3)]
        for op,rt in cases:
            with self.subTest(op=op,rt=rt):
                word=self.branch_word(op,8,rt,2)
                sequence=[word,slot,0,0x03e00008,0]
                cpp,m=aot.emit("likely",0,sequence,regs,data)
                self.assertEqual(m["status"],"translated")
                self.assertIn(m["instructions"][0]["op"],aot.LIKELY_BRANCH)
                body=cpp.split("L_00100000:")[1].split("L_00100004:")[0]
                predicate=aot.predicate(m["instructions"][0]["op"],8,rt)
                slot_code=aot.dec(slot,build.TEXT+4)[1]
                self.assertEqual(body.count(slot_code),1)
                self.assertLess(body.index("taken="+predicate),
                                body.index("if(!taken){goto L_00100008;}"))
                self.assertLess(body.index("if(!taken){goto L_00100008;}"),
                                body.index("s.tick(1048580u)"))
                self.assertLess(body.index("s.tick(1048580u)"),body.index(slot_code))
                self.assertLess(body.index(slot_code),body.index("if(taken){goto L_0010000c;}"))
                # A potentially faulting store is also entirely past the annul guard.
                store=0xad090001 # SW r9,1(r8), unaligned for aligned r8
                c,_=aot.emit("store",0,[word,store,0,0x03e00008,0],regs,data)
                b=c.split("L_00100000:")[1].split("L_00100004:")[0]
                self.assertLess(b.index("if(!taken)"),b.index("s.store("))
                self.assertLess(b.index("s.store("),b.index("if(s.faulted)"))
        # The slot is still available for a direct/indirect entry. A
        # branch whose target equals its own slot executes the slot twice
        # dynamically: delay context first, ordinary target context second.
        c,m=aot.emit("same_slot",0,[self.branch_word(0x14,0,0,0),slot,0x03e00008,0],regs,data)
        self.assertEqual(m["status"],"translated")
        self.assertIn("if(taken){goto L_00100004;}",c)
        self.assertIn("L_00100004: if(!s.tick(1048580u))goto fault;",c)
        # A backward likely branch with an annulled final slot falls off the
        # synthetic mapping at pc+8, before the slot tick.
        c,m=aot.emit("last",0,[0,self.branch_word(0x15,0,0,-2),slot],regs,data)
        self.assertEqual(m["status"],"translated")
        b=c.split("L_00100004:")[1].split("L_00100008:")[0]
        self.assertLess(b.index('if(!taken){s.fail("FALLTHROUGH_UNMAPPED",1048588u);goto fault;}'),
                        b.index("s.tick(1048584u)"))
        # Ordinary branch still unconditionally executes its slot.
        c,m=aot.emit("ordinary",0,[self.branch_word(4,8,9,2),slot,0,0x03e00008,0],regs,data)
        self.assertEqual(m["status"],"translated")
        self.assertNotIn("if(!taken)",c)

    def test_branch_likely_static_fail_closed(self):
        regs=[0]*32;data=bytes(4096)
        cases=[(0x14,9),(0x15,9),(0x16,0),(0x17,0),(1,2),(1,3)]
        for op,rt in cases:
            with self.subTest(op=op,rt=rt):
                word=self.branch_word(op,8,rt,1)
                unmapped=self.branch_word(op,8,rt,32767)
                bad=[([word],"MISSING_DELAY_SLOT",build.TEXT),
                     ([word,0x03e00008,0],"CONTROL_IN_DELAY_SLOT",build.TEXT+4),
                     ([self.branch_word(4,0,0,1),word,0],"CONTROL_IN_DELAY_SLOT",build.TEXT+4),
                     ([unmapped,0,0],"STATIC_TARGET_UNMAPPED",build.TEXT),
                     ([word,0x0000000c,0],"UNSUPPORTED_SPECIAL",build.TEXT+4)]
                for words,reason,pc in bad:
                    cpp,m=aot.emit("bad",0,words,regs,data)
                    self.assertEqual((m["status"],m["fault"],m["fault_pc"]),("rejected",reason,pc))
                    self.assertNotIn("s.tick(",cpp)
        # A branch-in-delay-slot stays rejected even if the controlling
        # likely branch could never take with r0 != r0.
        word=self.branch_word(0x15,0,0,1)
        c,m=aot.emit("bad",0,[word,word,0],regs,data)
        self.assertEqual((m["fault"],m["fault_pc"]),("CONTROL_IN_DELAY_SLOT",build.TEXT+4))

    def test_bridge_exact_words_opt_in_and_ticks(self):
        mode=build.BRIDGE_MODE
        self.assertEqual(mode,"synthetic-host-services-v1")
        regs=[0]*32;regs[31]=build.RETURN;data=bytes(4096)
        words=(0x03fffe0d,0x03fffe4d,0x03fffecd)
        names=("HARNESS_HLE","HARNESS_GIF","HARNESS_FRAME")
        calls=("s.harness_hle();","s.harness_gif();","s.harness_frame();")
        for word,name,call in zip(words,names,calls):
            with self.subTest(word=word):
                # The unmodified MIPS BREAK semantics are NOT modeled.
                with self.assertRaises(aot.Reject) as caught:
                    aot.dec(word,build.TEXT)
                self.assertEqual(caught.exception.reason,"UNSUPPORTED_SPECIAL")
                self.assertEqual(aot.dec(word,build.TEXT,mode),
                                 (name,call+"if(s.faulted)goto fault;"))
                code,report=aot.emit("disabled",0,[word,0x03e00008,0],regs,data)
                self.assertEqual((report["status"],report["fault"],report["fault_pc"]),
                                 ("rejected","UNSUPPORTED_SPECIAL",build.TEXT))
                self.assertNotIn("s.enable_bridge()",code)
                self.assertNotIn(call,code)
                code,report=aot.emit("enabled",0,[word,word,0x03e00008,0],regs,data,mode)
                self.assertEqual(report["status"],"translated")
                self.assertEqual(code.count("s.enable_bridge()"),1)
                self.assertEqual(code.count(call),2)
                for pc in (build.TEXT,build.TEXT+4):
                    self.assertIn(f"L_{pc:08x}: if(!s.tick({pc}u))goto fault; // {name}\n"
                                  +call+"if(s.faulted)goto fault;",code)
                self.assertLess(code.index("s.enable_bridge()"),code.index("s.tick("))
        for word in (0x0000000d,0x0000000c,0x03fffdcd,0x03fffe8d):
            with self.assertRaises(aot.Reject) as caught:
                aot.dec(word,build.TEXT,mode)
            self.assertEqual(caught.exception.reason,"UNSUPPORTED_SPECIAL")
        for malformed in ("",True,{},["synthetic-host-services-v1"],"synthetic-host-services-v1 "):
            with self.subTest(mode=malformed),self.assertRaises(ValueError):
                aot.dec(words[0],build.TEXT,malformed)
        # Enabled mode without a harness opcode still uses explicit mode,
        # whereas a completely legacy fixture never constructs the runtime.
        code,_=aot.emit("plain",0,[0x03e00008,0],regs,data)
        self.assertNotIn("s.enable_bridge()",code)

    def test_bridge_forbids_delay_context_even_annulled(self):
        mode=build.BRIDGE_MODE
        regs=[0]*32;data=bytes(4096)
        # J, JAL, JR, JALR, BEQ, and a guaranteed untaken BNEL r0,r0.
        controls=(0x08040002,0x0c040002,0x03e00008,0x0100f809,
                  self.branch_word(4,0,0,1),self.branch_word(0x15,0,0,1))
        for control in controls:
            for word in (0x03fffe0d,0x03fffe4d,0x03fffecd):
                with self.subTest(control=control,word=word):
                    code,report=aot.emit("delay",0,[control,word,0],regs,data,mode)
                    self.assertEqual((report["status"],report["fault"],report["fault_pc"]),
                                     ("rejected","HARNESS_IN_DELAY_SLOT",build.TEXT+4))
                    self.assertNotIn("s.enable_bridge()",code)
                    self.assertNotIn("s.tick(",code)
                    code,report=aot.emit("legacy",0,[control,word,0],regs,data)
                    self.assertEqual((report["status"],report["fault"],report["fault_pc"]),
                                     ("rejected","UNSUPPORTED_SPECIAL",build.TEXT+4))
        # Non-harness static branch checks keep their existing reason.
        code,report=aot.emit("bad",0,[0x08040002,0x03e00008,0],regs,data,mode)
        self.assertEqual((report["status"],report["fault"]),("rejected","CONTROL_IN_DELAY_SLOT"))

    def test_bridge_strict_fixture_manifest_and_stale_outputs(self):
        with tempfile.TemporaryDirectory(prefix="w9-bridge-") as tmp:
            tmp=Path(tmp);src=tmp/"fixtures";src.mkdir();out=tmp/"generated"
            fixture=src/"t.json"
            source={"id":"t","words":["03fffe0d","03e00008","00000000"]}
            def run(script,*args):
                return subprocess.run([sys.executable,"-B",str(ROOT/"tools"/script),*map(str,args)],
                                      capture_output=True,text=True,timeout=120)
            def build_fixture(f):
                fixture.write_text(json.dumps(f),encoding="utf-8")
                return run("build_aot_fixture.py","--fixtures",src,"--out",out)
            mp=out/"fixture_manifest.json";rp=out/"translation_manifest.json";cpp=out/"aot_suite.cpp"
            def translate():
                return run("aot_translate.py","--input-dir",out,"--out",out)
            built=build_fixture(source)
            self.assertEqual(built.returncode,0,built.stderr)
            self.assertNotIn("bridge_mode",json.loads(mp.read_text())["fixtures"][0])
            translated=translate()
            self.assertEqual(translated.returncode,0,translated.stderr)
            legacy=json.loads(rp.read_text())["fixtures"][0]
            self.assertEqual((legacy["status"],legacy["fault"]),("rejected","UNSUPPORTED_SPECIAL"))
            self.assertNotIn("bridge_mode",legacy)
            self.assertEqual(build_fixture({**source,"bridge_mode":build.BRIDGE_MODE}).returncode,0)
            valid_manifest=json.loads(mp.read_text())
            self.assertEqual(valid_manifest["fixtures"][0]["bridge_mode"],build.BRIDGE_MODE)
            translated=translate()
            self.assertEqual(translated.returncode,0,translated.stderr)
            report=json.loads(rp.read_text())["fixtures"][0]
            self.assertEqual((report["status"],report["bridge_mode"]),("translated",build.BRIDGE_MODE))
            self.assertEqual(report["instructions"][0]["op"],"HARNESS_HLE")
            # Tampered manifests must not leave previous generated outputs.
            for entry_patch,top_patch in [
                ({"bridge_mode":None},{}),({"bridge_mode":True},{}),
                ({"bridge_mode":"wrong"},{}),({"bridge_mode":[build.BRIDGE_MODE]},{}),
                ({"bridge_modes":build.BRIDGE_MODE},{}),({"source_sha256":"bad"},{}),
                ({},{"bridge_mode":build.BRIDGE_MODE})]:
                mp.write_text(json.dumps(valid_manifest),encoding="utf-8")
                self.assertEqual(translate().returncode,0)
                mutated={**valid_manifest,**top_patch,"fixtures":[{**valid_manifest["fixtures"][0],**entry_patch}]}
                mp.write_text(json.dumps(mutated),encoding="utf-8")
                failed=translate()
                self.assertNotEqual(failed.returncode,0)
                self.assertFalse(rp.exists())
                self.assertFalse(cpp.exists())
            # Invalid authored modes are rejected *before* publishing a
            # manifest (including explicit null and misspelled keys).
            for patch in ({"bridge_mode":None},{"bridge_mode":False},{"bridge_mode":""},
                          {"bridge_mode":"wrong"},{"bridge_mode":[build.BRIDGE_MODE]},
                          {"bridge_modes":build.BRIDGE_MODE}):
                self.assertEqual(build_fixture({**source,"bridge_mode":build.BRIDGE_MODE}).returncode,0)
                self.assertEqual(translate().returncode,0)
                bad=build_fixture({**source,**patch})
                self.assertNotEqual(bad.returncode,0)
                self.assertFalse(mp.exists())
                self.assertFalse(rp.exists())
                self.assertFalse(cpp.exists())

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
        self.assertEqual(build.MAX_FIXTURES,384)
        self.assertEqual(aot.MAX_FIXTURES,build.MAX_FIXTURES)
        self.assertEqual((build.SHARD_FIXTURES,build.LEGACY_FIXTURES,build.MAX_REPORT_BYTES),
                         (96,192,2*1024*1024))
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
            # A directory with 385 unique tiny valid fixtures must reject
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

    def test_shard_limits_and_emitted_order(self):
        # Values published by the authored fixture format are all ASCII. This
        # upper bound intentionally grants longer fault labels (128 vs actual
        # fixed diagnostic vocabulary) and maximal u32 PC/steps.
        approx_row={"id":"x"*64,"status":"rejected","regs":["f"*16]*32,
                    "memory_hex":"ff"*4096,"fault_pc":2**32-1,
                    "fault":"X"*128,"steps":2**32-1}
        row_bytes=len(json.dumps(approx_row,separators=(",",":")).encode("ascii"))
        def report_bound(count):
            return len('{"fixtures":[]}')+count*row_bytes+(count-1)
        self.assertLess(report_bound(build.SHARD_FIXTURES),build.MAX_REPORT_BYTES)
        self.assertLess(report_bound(build.LEGACY_FIXTURES),build.MAX_REPORT_BYTES)
        self.assertGreater(report_bound(build.MAX_FIXTURES),build.MAX_REPORT_BYTES)
        # Every permitted manifest entry, including optional mode, maximal ID
        # and fixed-width hexadecimal registers/digests, fits MAX_JSON.
        entries=[]
        for i in range(build.MAX_FIXTURES):
            ident=f"F{i:03d}"+"x"*60
            entries.append({"id":ident,"elf":ident+".elf","elf_sha256":"f"*64,
                            "source_sha256":"f"*64,"initial_regs":["f"*16]*32,
                            "bridge_mode":build.BRIDGE_MODE})
        manifest={"schema":build.SCHEMA,"fixture_count":len(entries),"fixtures":entries}
        self.assertLessEqual(len(build.json_bytes(manifest)),build.MAX_JSON)
        self.assertEqual(build.MAX_TOTAL_WORDS,65536)
        self.assertEqual(build.MAX_WORDS,16384)
        for count in (1,95,96,97,191,192,193,288,289,384):
            with self.subTest(count=count):
                lines=aot.emit_report_api(count)
                self.assertEqual([line for line in lines if line.startswith("&run_")],
                                 [f"&run_{i}," for i in range(count)])
                self.assertIn(f"constexpr unsigned fixture_total={count}u;",lines)
                self.assertIn("constexpr unsigned shard_size=96u;",lines)
                self.assertIn("constexpr unsigned legacy_count_limit=192u;",lines)
                self.assertIn("constexpr std::string::size_type report_byte_limit=2097152u;",lines)
                self.assertIn("return (fixture_total+shard_size-1u)/shard_size;",lines)
                self.assertLess(lines.index("if(index>=ps2_aot_shard_count())return nullptr;"),
                                lines.index("const unsigned begin=index*shard_size;"))
                self.assertIn("const unsigned end=begin+shard_size<fixture_total?begin+shard_size:fixture_total;",lines)
                self.assertIn("if(fixture_total>legacy_count_limit)return nullptr;",lines)
                self.assertIn("const auto row=fixture_runs[i]();",lines)
                self.assertIn("row.size()>report_byte_limit-trailing-report_buffer.size()){", "\n".join(lines))
                self.assertEqual(lines.count("thread_local std::string report_buffer;"),1)
                self.assertNotIn("static const std::string","\n".join(lines))
        for count in (0,-1,True,1.5,385):
            with self.subTest(count=count),self.assertRaises(ValueError):
                aot.emit_report_api(count)

    def test_shard_expanded_synthetic_manifest_and_word_budget(self):
        with tempfile.TemporaryDirectory(prefix="w10-shards-") as tmp:
            tmp=Path(tmp);src=tmp/"fixtures";src.mkdir();out=tmp/"generated"
            def run(script,*args):
                return subprocess.run([sys.executable,"-B",str(ROOT/"tools"/script),*map(str,args)],
                                      capture_output=True,text=True,timeout=120)
            def translate(target):
                return run("aot_translate.py","--input-dir",target,"--out",target)
            for i in range(build.MAX_FIXTURES):
                ident=f"private_test_{i:03d}"
                (src/f"{ident}.json").write_text(json.dumps({"id":ident,
                    "words":["03e00008","00000000"]}),encoding="utf-8")
            built=run("build_aot_fixture.py","--fixtures",src,"--out",out)
            self.assertEqual(built.returncode,0,built.stderr)
            mp=out/"fixture_manifest.json";raw=mp.read_bytes();manifest=json.loads(raw)
            self.assertEqual(manifest["fixture_count"],384)
            self.assertLessEqual(len(raw),build.MAX_JSON)
            # Both over-legacy count and four-shard bound accepted by real tools.
            for count in (193,384):
                partial={**manifest,"fixture_count":count,"fixtures":manifest["fixtures"][:count]}
                mp.write_bytes(build.json_bytes(partial))
                translated=translate(out)
                self.assertEqual(translated.returncode,0,translated.stderr)
                report=json.loads((out/"translation_manifest.json").read_text())["fixtures"]
                self.assertEqual([row["id"] for row in report],
                                 [row["id"] for row in partial["fixtures"]])
                cpp=(out/"aot_suite.cpp").read_text()
                self.assertIn(f"constexpr unsigned fixture_total={count}u;",cpp)
                self.assertEqual(cpp.count("&run_"),count)
                self.assertIn("if(fixture_total>legacy_count_limit)return nullptr;",cpp)
            # The total instruction cap is independent of row count.
            # Use rejected opcode words to exercise actual parser counts with
            # small emitted source, without any native compiler or input file.
            words=[0x0000000c]*build.MAX_WORDS
            over=tmp/"over";over.mkdir();entries=[]
            for i in range(5):
                ident=f"over_{i}";elf=build.make_elf(words,b"")
                (over/f"{ident}.elf").write_bytes(elf)
                entries.append({"id":ident,"elf":ident+".elf","elf_sha256":build.sha(elf),
                                "source_sha256":"a"*64,"initial_regs":["0"*16]*32})
            (over/"fixture_manifest.json").write_bytes(build.json_bytes(
                {"schema":build.SCHEMA,"fixture_count":5,"fixtures":entries}))
            rejected=translate(over)
            self.assertNotEqual(rejected.returncode,0)
            self.assertIn("total instruction budget exceeded",rejected.stderr)
            self.assertFalse((over/"translation_manifest.json").exists())
            self.assertFalse((over/"aot_suite.cpp").exists())
            authored=tmp/"over_authored";authored.mkdir()
            for row in entries:
                (authored/(row["id"]+".json")).write_text(json.dumps({"id":row["id"],"words":words}))
            failed=run("build_aot_fixture.py","--fixtures",authored,"--out",tmp/"over_output")
            self.assertNotEqual(failed.returncode,0)
            self.assertIn("total instruction budget exceeded",failed.stderr)
            self.assertFalse((tmp/"over_output"/"fixture_manifest.json").exists())
            self.assertEqual(list((tmp/"over_output").glob("*.elf")),[])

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
