"""Independent hand-derived fixture oracle; does not import production translator."""
import argparse
import hashlib
import subprocess
import json
import unittest
from collections import Counter
from pathlib import Path

BASE = Path(__file__).resolve().parents[1] / "fixtures" / "aot"
MASK = (1 << 64) - 1
SENTINEL = 0x00300000
DATA_SIZE = 4096
FIXTURE_COUNT = 203

def integer(v):
    if type(v) is int:
        return v
    if type(v) is str:
        return int(v,16)
    raise ValueError("invalid numeric field")

def assign(regs, pairs):
    for key, value in pairs.items():
        i, v = int(key), integer(value)
        if not 0 <= i < 32 or not 0 <= v <= MASK or (i == 0 and v):
            raise ValueError("invalid register state")
        regs[i] = v

def derive(f):
    regs = [0] * 32
    regs[31] = SENTINEL
    assign(regs,f["initial_regs"])
    assign(regs,f["expected"]["regs"])
    init=bytes.fromhex(f["data_hex"])
    if len(init)>DATA_SIZE:
        raise ValueError("initial mapped data too long")
    memory=bytearray(DATA_SIZE)
    memory[:len(init)]=init
    seen=set()
    for patch in f["expected"]["memory_patches"]:
        o,p=patch["offset"],bytes.fromhex(patch["hex"])
        if type(o) is not int or not 0 <= o <= DATA_SIZE-len(p) or seen.intersection(range(o,o+len(p))):
            raise ValueError("invalid expected memory patch")
        seen.update(range(o,o+len(p)))
        memory[o:o+len(p)]=p
    return regs,bytes(memory)

def load_corpus():
    corpus={}
    for path in sorted(BASE.glob("*.json")):
        f=json.loads(path.read_text(encoding="utf-8"))
        if f["id"]!=path.stem or f["id"] in corpus:
            raise ValueError("duplicate/mismatching fixture ID")
        corpus[f["id"]]=f
    if not corpus:
        raise ValueError("empty corpus")
    return corpus

def verify_result(result):
    corpus=load_corpus()
    actual={}
    for r in result["fixtures"]:
        if r["id"] in actual:
            raise AssertionError("duplicate result")
        actual[r["id"]]=r
    if actual.keys()!=corpus.keys():
        raise AssertionError(f"missing {corpus.keys()-actual.keys()}, extra {actual.keys()-corpus.keys()}")
    if list(actual)!=list(corpus):
        raise AssertionError("reordered fixture IDs")
    for name,f in corpus.items():
        r,e=actual[name],f["expected"]
        for key in ("status","fault","fault_pc"):
            if r[key]!=e[key]:
                raise AssertionError(f"{name}: {key} {r[key]!r} != {e[key]!r}")
        # W4 diagnostic stop/retirement counts are independently specified.
        # Legacy fixtures have no steps oracle; retain their original criteria.
        if "steps" in e and (type(r.get("steps")) is not int or r["steps"]!=e["steps"]):
            raise AssertionError(f"{name}: steps {r.get('steps')!r} != {e['steps']!r}")
        regs,mem=derive(f)
        got=[integer(x) for x in r["regs"]]
        if len(got)!=32 or got!=regs:
            diff=[(i,hex(a),hex(b)) for i,(a,b) in enumerate(zip(got,regs)) if a!=b]
            raise AssertionError(f"{name}: register count {len(got)}; differences {diff}")
        if bytes.fromhex(r["memory_hex"])!=mem:
            raise AssertionError(f"{name}: memory differs")
    return len(actual)

def unique_fields(pairs):
    obj=dict(pairs)
    if len(obj)!=len(pairs):
        raise ValueError("duplicate JSON field")
    return obj


def verify_shards(parts, legacy=None):
    """Check ordered, complete, bounded reports and the full expected state."""
    names=list(load_corpus())
    if not 0<len(names)<=384 or len(parts)!=(len(names)+95)//96:
        raise AssertionError("wrong partition count")
    rows=[]
    for i,raw in enumerate(parts):
        if not 0<len(raw)<=2097152:
            raise AssertionError("partition byte budget")
        parsed=json.loads(raw.decode("ascii"),object_pairs_hook=unique_fields)
        if set(parsed)!={"fixtures"} or not isinstance(parsed["fixtures"],list):
            raise AssertionError("partition schema")
        group=parsed["fixtures"]
        if [r["id"] for r in group]!=names[96*i:96*i+96]:
            raise AssertionError("wrong partition IDs or order")
        rows.extend(group)
    if legacy is not None:
        if len(names)>192 or not 0<len(legacy)<=2097152:
            raise AssertionError("legacy report outside bounds")
        prefix=b'{"fixtures":['
        if any(not r.startswith(prefix) or not r.endswith(b"]}") for r in parts):
            raise AssertionError("noncanonical envelope")
        if prefix+b",".join(r[len(prefix):-2] for r in parts)+b"]}"!=legacy:
            raise AssertionError("partition bytes differ from legacy")
    return verify_result({"fixtures":rows})


def pixel_oracle(axis):
    # Independent scanlines for the 8x8 flat triangle, baseline and point.
    pixels=bytearray([16,24,40,255]*640)
    def set_pixel(x,y,color):
        at=4*(32*y+x)
        pixels[at:at+4]=bytes(color)
    for y,width in enumerate((7,6,5,4,3,2,1),6):
        for x in range(axis,axis+width):
            set_pixel(x,y,(255,186,64,255))
    for x in range(32):
        set_pixel(x,17,(54,155,176,255))
    set_pixel(axis+4,3,(255,246,242,255))
    return bytes(pixels)


def native_shards(exe, out):
    def run(*args, code=0):
        r=subprocess.run([str(exe), *args], capture_output=True, timeout=60)
        if r.returncode!=code or (code and (r.stdout or not r.stderr)) or (not code and r.stderr):
            raise AssertionError(f"unexpected native result for {args}: {r.returncode}")
        return r.stdout
    count=(FIXTURE_COUNT+95)//96
    if run("--shard-count")!=f"{count}\n".encode():
        raise AssertionError("incorrect shard count")
    for index in ("", "00", " 1", "-1", "+1", "0x0", "1z", str(count), "4294967295", "4294967296"):
        run("--shard", index, code=2)
    run("--shard",code=2)
    run("--shard-count","1",code=2)
    parts=[run("--shard",str(i)) for i in range(count)]
    legacy=run(code=0 if FIXTURE_COUNT<=192 else 2) or None
    total=verify_shards(parts,legacy)
    rows={r["id"]:r for r in json.loads(parts[-1])["fixtures"]}
    for option,name,ident in (("--boot","boot","A67_disc_startup"),
                              ("--boot-mapped","mapped","A68_segmented_startup")):
        boot=run(option)
        if (json.loads(boot,object_pairs_hook=unique_fields)!={"fixtures":[rows[ident]]}
                or run(option)!=boot):
            raise AssertionError("standalone boot differs from oracle-verified AOT report")
        digest=hashlib.sha256(boot).hexdigest()
        if name=="boot" and digest!="ccf4838ab5a143be8aa51217ce82e157fb78e96845cdc7ae0c21b78ae5276eea":
            raise AssertionError("W13 boot bytes changed")
        (out/(name+"-results.json")).write_bytes(boot)
        print("PASS synthetic disc",option,len(boot),digest)
        run(option,"extra",code=2)
    w10=b'{"fixtures":['+b",".join(r[13:-2] for r in parts[:2])+b"]}"
    if hashlib.sha256(w10).hexdigest()!="f99c8e30ae49be7fbb431892c04978b63c9aa877a4a798679fd3147f2a53834e":
        raise AssertionError("legacy W10 bytes changed")
    for axis in ("-1","25","4294967295"):
        run("--frame",axis,code=2)
    hashes={}
    for axis in range(25):
        frame=run("--frame",str(axis))
        if frame!=pixel_oracle(axis):
            raise AssertionError(f"frame mismatch at axis {axis}")
        (out/f"frame-{axis}.rgba").write_bytes(frame)
        hashes[axis]=hashlib.sha256(frame).hexdigest()
    (out/"frames.json").write_text(json.dumps(hashes,indent=2))
    print("PASS 25 frames, 16000 RGBA pixels",hashes[12])
    if legacy is not None:
        (out/"native-report.json").write_bytes(legacy)
    manifest=[]
    for i,raw in enumerate(parts):
        digest=hashlib.sha256(raw).hexdigest()
        target=out/f"fixture-results-shard-{i}.json"
        target.write_bytes(raw)
        if target.read_bytes()!=raw or hashlib.sha256(run("--shard",str(i))).hexdigest()!=digest:
            raise AssertionError("nonrepeatable shard")
        manifest.append(dict(index=i,bytes=len(raw),sha256=digest))
    (out/"shards.json").write_text(json.dumps(manifest,indent=2))
    print(manifest)
    return total


class FixtureTests(unittest.TestCase):
    def test_corpus(self):
        corpus=load_corpus()
        self.assertEqual(len(corpus),FIXTURE_COUNT)
        self.assertEqual({n.split("_")[0] for n in corpus},{f"A{i:02}" for i in range(1,70)})
        earlier={name for name in corpus if int(name.split("_")[0][1:])<=28}
        self.assertEqual(len(earlier),43)
        w5={name for name in corpus if 29<=int(name.split("_")[0][1:])<=44}
        self.assertEqual(len(w5),41)
        self.assertEqual(Counter(corpus[n]["expected"]["status"] for n in w5),
                         {"ok":19,"fault":14,"rejected":8})
        original=earlier|w5
        self.assertEqual(len(original),84)
        self.assertEqual(Counter(corpus[n]["expected"]["status"] for n in original),
                         {"ok":33,"fault":36,"rejected":15})
        w7={name for name in corpus if 45<=int(name.split("_")[0][1:])<=52}
        self.assertEqual(len(w7),55)
        self.assertEqual(Counter(corpus[n]["expected"]["status"] for n in w7),
                         {"ok":34,"fault":1,"rejected":20})
        w8={name for name in corpus if 53<=int(name.split("_")[0][1:])<=59}
        self.assertEqual(len(w8),40)
        self.assertEqual(Counter(corpus[n]["expected"]["status"] for n in w8),
                         {"ok":26,"fault":6,"rejected":8})
        w14={"A68_segmented_startup","A69_reverse_entry","A69_ro_store","A69_rx_store",
             "A69_short_ro","A69_gap","A69_nx"}
        self.assertEqual({n for n,f in corpus.items() if f.get("boot_profile")=="synthetic-disc-v2"},w14)
        extra={"A65_input_frame","A66_sllv_mask","A66_sllv_reserved"}
        self.assertEqual(Counter(f["expected"]["status"] for n,f in corpus.items()
                                 if n!="A67_disc_startup" and n not in w14),{"ok":104,"fault":43,"rejected":48})
        extra.add("A67_disc_startup")
        self.assertEqual(Counter(corpus[n]["expected"]["status"] for n in set(corpus)-w14),
                         {"ok":105,"fault":43,"rejected":48})
        extra.update(w14)
        self.assertTrue(extra<=corpus.keys())
        w9=set(corpus)-(original|w7|w8|extra)
        self.assertEqual(len(w9),13)
        self.assertTrue(all(60<=int(n.split("_")[0][1:])<=64 for n in w9))
        self.assertEqual(Counter(corpus[n]["expected"]["status"] for n in w9),
                         {"ok":9,"rejected":4})
        opt_in={n for n,f in corpus.items() if "bridge_mode" in f}
        self.assertEqual(opt_in,{"A65_input_frame"}|w9-{"A60_hle_opt_in_required","A60_gif_opt_in_required"})
        self.assertTrue(all(corpus[n]["bridge_mode"]=="synthetic-host-services-v1" for n in opt_in))
        self.assertEqual(Counter(corpus[n]["expected"]["status"] for n in set(corpus)-extra),
                         {"ok":102,"fault":43,"rejected":47})
        self.assertEqual(Counter(f["expected"]["status"] for f in corpus.values()),
                         {"ok":107,"fault":48,"rejected":48})
        legacy={name for name in corpus if int(name.split("_")[0][1:])<=13}
        self.assertEqual(legacy,{
            "A01_wrap_zero","A02_shift_compare","A03_load_store",
            "A04_branch_taken","A05_branch_not_taken","A06_jal_link","A07_jr_target",
            "A08_alignment_load","A08_alignment_store","A09_mapping_load","A09_mapping_store",
            "A10_cop1","A10_syscall","A11_control_delay","A11_invalid_target","A12_abi","A13_loop"})
        for n,f in corpus.items():
            with self.subTest(name=n):
                self.assertTrue(f["words"])
                self.assertTrue(all(0<=integer(x)<=0xffffffff for x in f["words"]))
                self.assertEqual(f["provenance"],"Authored synthetic fixture; no game content")
                self.assertIn(f["expected"]["status"],{"ok","fault","rejected"})
                self.assertEqual(f["expected"]["fault_pc"] is None,f["expected"]["status"]=="ok")
                if n not in legacy:
                    steps=f["expected"]["steps"]
                    self.assertIs(type(steps),int)
                    # W5 includes an intentionally exercised backward branch.
                    # W8 has a finite backward-likely loop and two precise
                    # step-budget exhaustion cases. Other paths cannot exceed
                    # their static word count.
                    bound=100001 if n in w5 or n.startswith("A57_") else len(f["words"])
                    self.assertTrue(0<=steps<=bound)
                    self.assertEqual(steps==0,f["expected"]["status"]=="rejected")
                derive(f)
    def test_anchors(self):
        c=load_corpus()
        self.assertEqual(integer(c["A01_wrap_zero"]["words"][0]),0x2408ffff)
        self.assertEqual(integer(c["A04_branch_taken"]["words"][-2]),0x03e00008)
        self.assertEqual(derive(c["A12_abi"])[1][248:256].hex(),"4433221100003000")
        self.assertEqual(derive(c["A03_load_store"])[1][:12].hex(),"80ff341280ff800080ff3412")
    def test_w4_anchors(self):
        c=load_corpus()
        wrap=c["A14_dadd_wrap"]
        self.assertEqual(integer(wrap["words"][0]),0x65100001)  # daddiu r16,r8,1
        self.assertEqual(integer(c["A15_shift64_immediate"]["words"][9]),0x00089ffc)  # dsll32 r19,r8,31
        self.assertEqual(integer(c["A16_shift64_variable"]["words"][10]),0x0188c016) # dsrlv r24,r8,r12
        self.assertEqual(integer(c["A26_jal_delay_overflow"]["words"][2]),0x0c040006)
        self.assertEqual(derive(wrap)[0][20],0x0000000100000000)
        self.assertEqual(derive(c["A15_shift64_immediate"])[0][18],0xffffffff80000000)
        self.assertEqual(derive(c["A16_shift64_variable"])[0][28],0xc000000000000000)
        trap=c["A21_sub_pos_overflow"]
        r,mem=derive(trap)
        self.assertEqual(r[9],0xffffffffffffffff)
        self.assertEqual(r[2],7)
        self.assertEqual(r[3],0)
        self.assertEqual(mem[:4].hex(),"10a53040")
        self.assertEqual(trap["expected"]["fault_pc"],0x00100008)
        delay=c["A26_jal_delay_overflow"]
        self.assertEqual(derive(delay)[0][31],0x00100010)
        self.assertEqual(delay["expected"]["fault_pc"],0x0010000c)

    def test_w5_anchors(self):
        c=load_corpus()
        f=c["A29_ld_sd_aligned"]
        self.assertEqual(integer(f["words"][0]),0xde0afff8) # LD r10,-8(r16)
        self.assertEqual(integer(f["words"][2]),0xfe080008) # SD r8,8(r16)
        r,mem=derive(f)
        self.assertEqual(r[11],0x923456781234ff80)
        self.assertEqual(mem[:24].hex(),"1100ffeeddccbbaa00000000000000001122334455667788")
        f=c["A30_ld_sd_page_edges"]
        r,mem=derive(f)
        self.assertEqual(r[9],0xfedcba9876543210)
        self.assertEqual(mem[:8].hex(),"1032547698badcfe")
        self.assertEqual(mem[-8:].hex(),"8877665544332211")
        f=c["A31_sd_alignment_page_cross"]
        self.assertEqual(f["expected"]["fault"],"ALIGNMENT")
        self.assertEqual(derive(f)[1][-8:].hex(),"0000000000000000")
        f=c["A32_ld_alignment_before_mapping"]
        self.assertEqual(derive(f)[0][8],0x123456789abcdef0)
        self.assertEqual(f["expected"]["fault_pc"],0x00100008)
        self.assertEqual(derive(f)[1][:4].hex(),"10a53040")
        self.assertEqual(integer(c["A33_blez_positive"]["words"][0]),0x19000003)
        self.assertEqual(integer(c["A34_bgtz_positive"]["words"][0]),0x1d000003)
        self.assertEqual(derive(c["A33_blez_positive"])[0][2],0x22)
        self.assertEqual(derive(c["A34_bgtz_positive"])[0][2],0)
        f=c["A36_bgez_backward"]
        self.assertEqual(integer(f["words"][3]),0x0501fffe)
        self.assertEqual(f["expected"]["steps"],13)
        self.assertEqual(derive(f)[0][8:10],[0xffffffffffffffff,3])
        f=c["A37_jalr_link_visible"]
        self.assertEqual(integer(f["words"][0]),0x01008009)
        self.assertEqual(derive(f)[0][16],0x00100008)
        self.assertEqual(derive(f)[0][9],0x00100008)
        self.assertEqual(derive(f)[0][31],SENTINEL)
        self.assertEqual(derive(c["A38_jalr_capture_target"])[0][8],0)
        self.assertEqual(integer(c["A39_jalr_zero_dest"]["words"][0]),0x01000009)
        self.assertEqual(derive(c["A39_jalr_zero_dest"])[0][0],0)
        f=c["A40_jalr_sentinel_is_unmapped"]
        self.assertEqual(f["expected"]["fault"],"INDIRECT_TARGET_UNMAPPED")
        self.assertEqual(derive(f)[0][16],0x00100008)
        f=c["A41_jalr_delay_fault"]
        self.assertEqual(f["expected"]["fault_pc"],0x00100004)
        self.assertEqual(derive(f)[0][16],0x00100008)
        self.assertEqual(derive(f)[0][10],0x1122334455667788)
        self.assertEqual(c["A42_jalr_undefined_alias"]["expected"]["fault"],"UNDEFINED_JALR_ALIAS")

    def test_w7_anchors(self):
        c=load_corpus()
        f=c["A45_move_full_width"]
        self.assertEqual([integer(x) for x in f["words"][:4]],
                         [0x01000011,0x01200013,0x00005010,0x00005812])
        self.assertEqual(derive(f)[0][10:16],[
            0xcb12345689abcdef,0x0123456787654321,
            0x0123456787654321,0x0123456787654321,
            0x0123456787654321,0xcb12345689abcdef])
        f=c["A45_move_zero_writes"]
        self.assertEqual(derive(f)[0][10:16],[
            0xcb12345689abcdef,0x0123456787654321,0,
            0x0123456787654321,0,0])
        f=c["A46_mult_positive_lo_sign"]
        self.assertEqual(integer(f["words"][2]),0x01095018)
        self.assertEqual(derive(f)[0][10],0xffffffffa3d70a38)
        f=c["A46_mult_negative_hi_lo_sign"]
        self.assertEqual(derive(f)[0][12:14],[0xfffffffffffffffe,0xffffffff80000000])
        f=c["A46_mult_alias_rs_low32"]
        self.assertEqual(integer(f["words"][2]),0x01094018)
        self.assertEqual(derive(f)[0][8],0xffffffffffffffb3)
        f=c["A46_mult_zero_dest"]
        self.assertEqual(integer(f["words"][2]),0x01090018)
        self.assertEqual(derive(f)[0][0],0)
        self.assertEqual(derive(f)[0][12:14],[MASK,0xffffffffffffffb3])
        f=c["A47_multu_max_squared"]
        self.assertEqual(integer(f["words"][2]),0x01095019)
        self.assertEqual(derive(f)[0][12:14],[0xfffffffffffffffe,1])
        self.assertEqual(derive(c["A47_multu_alias_rt_low32"])[0][9],0xfffffffffffffff1)
        f=c["A48_div_np"]
        self.assertEqual(integer(f["words"][2]),0x0109001a)
        self.assertEqual(derive(f)[0][12:14],[0xfffffffffffffffc,0xfffffffffffffffd])
        self.assertEqual(derive(c["A48_div_nn"])[0][12:14],[0xfffffffffffffffc,3])
        self.assertEqual(derive(c["A48_div_min_overflow"])[0][12:14],[0,0xffffffff80000000])
        self.assertEqual(derive(c["A48_div_zero_negative"])[0][12:14],[0xffffffffffffffed,1])
        self.assertEqual(derive(c["A48_div_zero_positive"])[0][12:14],[19,MASK])
        f=c["A49_divu_high_remainder"]
        self.assertEqual(integer(f["words"][2]),0x0109001b)
        self.assertEqual(derive(f)[0][12:14],[0xfffffffffffffffe,0])
        self.assertEqual(derive(c["A49_divu_high_quotient"])[0][12:14],[0,MASK])
        self.assertEqual(derive(c["A49_divu_zero_upper_nonzero"])[0][12:14],[35,MASK])
        f=c["A50_mult_taken_delay"]
        self.assertEqual(integer(f["words"][0]),0x10000002)
        self.assertEqual(derive(f)[0][2],0)
        self.assertEqual(f["expected"]["steps"],6)
        f=c["A50_div_untaken_delay"]
        self.assertEqual(derive(f)[0][2],0x77)
        self.assertEqual(derive(f)[0][12:14],[0xfffffffffffffffc,0xfffffffffffffffd])
        f=c["A50_hilo_before_alignment_fault"]
        self.assertEqual(derive(f)[0][12:14],[1,0xfffffffffffffffe])
        self.assertEqual(derive(f)[0][16],0xdecafbad12345678)
        self.assertEqual(f["expected"]["fault_pc"],0x0010000c)
        self.assertEqual(f["expected"]["steps"],4)
        res=[f for n,f in c.items() if n.startswith("A51_")]
        self.assertEqual(len(res),18)
        self.assertEqual(len({integer(f["words"][1]) for f in res}),18)
        for f in res:
            self.assertEqual(f["expected"]["fault"],"RESERVED_ENCODING")
            self.assertEqual(f["expected"]["fault_pc"],0x00100004)
            self.assertEqual(f["expected"]["steps"],0)
            self.assertEqual(derive(f)[0][2],0)
        self.assertEqual(c["A52_unsupported_dmult"]["expected"]["fault"],"UNSUPPORTED_SPECIAL")
        self.assertEqual(c["A52_unsupported_mult1"]["expected"]["fault"],"UNSUPPORTED_OPCODE")

    def test_w7_arithmetic_literal_math(self):
        # Independent Python integer arithmetic checks every simple W7
        # multiply/divide literal. No translator, generated code, or native
        # report is consulted. Explicit exceptional DIV cases use the cited
        # public hardware-test behavior; normal signed division truncates
        # toward zero, with dividend-signed remainder.
        def word(v):
            return v & 0xffffffff

        def signed_word(v):
            v=word(v)
            return v-(1<<32) if v&(1<<31) else v

        def extend(v):
            return signed_word(v) & MASK

        count=0
        for ident,f in load_corpus().items():
            if not ident.startswith(("A46_","A47_","A48_","A49_")):
                continue
            with self.subTest(ident=ident):
                count+=1
                code=integer(f["words"][2])
                fn=code&63
                rs,rt,rd=(code>>21)&31,(code>>16)&31,(code>>11)&31
                initial=[0]*32
                assign(initial,f["initial_regs"])
                a,b=word(initial[rs]),word(initial[rt])
                self.assertIn(fn,(0x18,0x19,0x1a,0x1b))
                if fn in (0x18,0x1a):
                    a,b=signed_word(a),signed_word(b)
                if fn in (0x18,0x19):
                    product=a*b
                    hi,lo=product>>32,product
                elif b==0:
                    hi,lo=a,(1 if fn==0x1a and a<0 else -1)
                elif fn==0x1a and a==-(1<<31) and b==-1:
                    hi,lo=0,-(1<<31)
                else:
                    q=abs(a)//abs(b)
                    if (a<0)!=(b<0):
                        q=-q
                    hi,lo=a-q*b,q
                regs,_=derive(f)
                self.assertEqual(regs[12:14],[extend(hi),extend(lo)])
                if fn in (0x18,0x19) and rd:
                    self.assertEqual(regs[rd],extend(lo))
                self.assertEqual(regs[0],0)
        self.assertEqual(count,28)

    def test_w8_branch_likely_predicates(self):
        # Independently recompute full-width branch predicates from encoded
        # source registers and verify the hand-authored path markers. This is
        # not an execution of production code or a runtime trace.
        def signed64(v):
            return v-(1<<64) if v&(1<<63) else v
        count=0
        for ident,f in load_corpus().items():
            if not ident.startswith(("A53_","A54_")):
                continue
            with self.subTest(ident=ident):
                count+=1
                code=integer(f["words"][0])
                op,rs,rt,imm=code>>26,(code>>21)&31,(code>>16)&31,code&65535
                self.assertEqual(imm,3)  # target is instruction 4, not 3
                initial=[0]*32
                assign(initial,f["initial_regs"])
                a,b=initial[rs],initial[rt]
                if op==0x14:
                    taken=a==b
                elif op==0x15:
                    taken=a!=b
                elif op==0x16:
                    self.assertEqual(rt,0)
                    taken=signed64(a)<=0
                elif op==0x17:
                    self.assertEqual(rt,0)
                    taken=signed64(a)>0
                elif op==1 and rt==2:
                    taken=signed64(a)<0
                elif op==1 and rt==3:
                    taken=signed64(a)>=0
                else:
                    self.fail(f"unexpected likely opcode {code:08x}")
                regs,mem=derive(f)
                self.assertEqual(regs[12],initial[12]+(1 if taken else 0))
                self.assertEqual(regs[2:5],[0,0x33,0] if taken else [0x22,0x33,0x44])
                self.assertEqual(regs[31],SENTINEL)
                self.assertEqual(regs[0],0)
                self.assertEqual(mem,bytes(DATA_SIZE))
                self.assertEqual(f["expected"]["steps"],5 if taken else 6)
        self.assertEqual(count,18)

    def test_w8_anchors(self):
        c=load_corpus()
        # A43 was deliberately migrated as a newly supported feature.
        self.assertNotIn("A43_regimm_unsupported_likely",c)
        f=c["A43_bltzl_positive_annul"]
        self.assertEqual([integer(x) for x in f["words"]],
                         [0x24020007,0x05020001,0,0x03e00008,0])
        self.assertEqual(derive(f)[0][2],7)
        self.assertEqual(f["expected"]["steps"],4)
        self.assertEqual(integer(c["A53_beql_equal_high"]["words"][0]),0x51090003)
        self.assertEqual(integer(c["A53_bnel_high_diff"]["words"][0]),0x55090003)
        self.assertEqual(integer(c["A54_blezl_negative"]["words"][0]),0x59000003)
        self.assertEqual(integer(c["A54_bgtzl_positive"]["words"][0]),0x5d000003)
        self.assertEqual(integer(c["A54_bltzl_negative"]["words"][0]),0x05020003)
        self.assertEqual(integer(c["A54_bgezl_positive"]["words"][0]),0x05030003)
        self.assertEqual(integer(c["A54_bgezl_zero"]["words"][0]),0x04030003)
        f=c["A55_store_taken"]
        self.assertEqual(integer(f["words"][2]),0xfe0a0008)
        self.assertEqual(derive(f)[1][:16].hex(),"10a53040506070801032547698badcfe")
        self.assertEqual(f["expected"]["steps"],6)
        f=c["A55_store_annulled"]
        self.assertEqual(derive(f)[1][:16].hex(),"10a530405060708090a0b0c0d0e0f000")
        self.assertEqual(f["expected"]["steps"],7)
        for family,kind,encoding in (("alignment","ALIGNMENT",0xde0a0001),
                                     ("mapping","MAPPING",0xde2a0000),
                                     ("overflow","OVERFLOW",0x61aa0001)):
            yes,no=(c["A55_"+family+"_taken"], c["A55_"+family+"_annulled"])
            self.assertEqual(integer(yes["words"][2]),encoding)
            self.assertEqual(yes["words"],no["words"])
            self.assertEqual(yes["expected"]["fault"],kind)
            self.assertEqual(yes["expected"]["fault_pc"],0x100008)
            self.assertEqual(yes["expected"]["steps"],3)
            self.assertEqual(no["expected"]["status"],"ok")
            self.assertEqual(no["expected"]["steps"],7)
            for f in yes,no:
                self.assertEqual(derive(f)[0][10],0xfedcba9876543210)
                self.assertEqual(derive(f)[1][:16].hex(),"10a530405060708090a0b0c0d0e0f000")
            self.assertEqual(derive(yes)[0][2:5],[0,0,0])
            self.assertEqual(derive(no)[0][2:5],[0x33,0x22,0x44])
        self.assertEqual(derive(c["A56_equal_predicate_captured"])[0][8],0)
        self.assertEqual(derive(c["A56_sign_predicate_captured"])[0][8],MASK)
        self.assertEqual(derive(c["A56_sign_predicate_captured"])[0][2:5],[0,0x33,0])
        f=c["A57_backward_finite"]
        self.assertEqual(integer(f["words"][1]),0x5d00fffe)
        self.assertEqual(derive(f)[0][8:10],[0,2])
        self.assertEqual(f["expected"]["steps"],10)
        for ident,n,where in (("A57_limit_branch",50000,0x100000),
                               ("A57_limit_delay",49999,0x100008)):
            f=c[ident]
            self.assertEqual(derive(f)[0][12],n)
            self.assertEqual(f["expected"]["steps"],100001)
            self.assertEqual(f["expected"]["fault"],"STEP_LIMIT")
            self.assertEqual(f["expected"]["fault_pc"],where)
        f=c["A58_annulled_fallthrough"]
        self.assertEqual(f["expected"]["fault"],"FALLTHROUGH_UNMAPPED")
        self.assertEqual(f["expected"]["fault_pc"],0x100008)
        self.assertEqual(f["expected"]["steps"],1)
        self.assertEqual(derive(f)[0][12],0x12345678000000ff)
        for ident,kind,where in (
                ("A59_blezl_reserved_rt","RESERVED_ENCODING",0x100004),
                ("A59_bgtzl_reserved_rt","RESERVED_ENCODING",0x100004),
                ("A59_bltzall_unsupported","UNSUPPORTED_OPCODE",0x100004),
                ("A59_bgezall_unsupported","UNSUPPORTED_OPCODE",0x100004),
                ("A59_control_in_annulled_slot","CONTROL_IN_DELAY_SLOT",0x100008),
                ("A59_likely_in_regular_slot","CONTROL_IN_DELAY_SLOT",0x100008),
                ("A59_target_unmapped_untaken","STATIC_TARGET_UNMAPPED",0x100004),
                ("A59_missing_delay","MISSING_DELAY_SLOT",0x100004)):
            f=c[ident]
            self.assertEqual(f["expected"]["status"],"rejected")
            self.assertEqual(f["expected"]["fault"],kind)
            self.assertEqual(f["expected"]["fault_pc"],where)
            self.assertEqual(f["expected"]["steps"],0)
            self.assertEqual(derive(f)[0][2],0)

    def test_w8_checker_rejects_likely_mutations(self):
        # Hostile mocked report modifications. These confirm that a false
        # branch may not silently retire its slot and that failed reports
        # cannot be accepted as correct through a permissive checker.
        for ident,reg,value in (
                ("A43_bltzl_positive_annul",2,"0000000000000000"),
                ("A53_beql_high_diff",12,"1234567800000100"),
                ("A53_bnel_high_diff",12,"12345678000000ff"),
                ("A54_blezl_positive",2,"0000000000000000"),
                ("A54_bgtzl_zero",12,"1234567800000100"),
                ("A54_bltzl_negative",12,"12345678000000ff"),
                ("A54_bgezl_zero",12,"12345678000000ff"),
                ("A56_equal_predicate_captured",8,"123456789abcdef0"),
                ("A56_sign_predicate_captured",2,"0000000000000022"),
                ("A55_alignment_taken",10,"0000000000000000"),
                ("A55_overflow_annulled",10,"8000000000000000"),
                ("A57_limit_delay",12,"000000000000c350"),
                ("A58_annulled_fallthrough",12,"1234567800000100"),
                ("A59_control_in_annulled_slot",2,"0000000000000007")):
            with self.subTest(ident=ident,reg=reg):
                rows=self.oracle_rows()
                row=next(r for r in rows if r["id"]==ident)
                row["regs"][reg]=value
                with self.assertRaises(AssertionError):
                    verify_result({"fixtures":rows})
        for ident,field,value in (
                ("A55_alignment_annulled","status","fault"),
                ("A55_alignment_taken","fault","MAPPING"),
                ("A55_mapping_taken","fault_pc",0x100004),
                ("A55_overflow_taken","steps",2),
                ("A53_beql_high_diff","steps",7),
                ("A57_limit_branch","steps",100000),
                ("A57_limit_delay","fault_pc",0x100004),
                ("A58_annulled_fallthrough","steps",2),
                ("A59_target_unmapped_untaken","steps",2),
                ("A59_bgtzl_reserved_rt","fault","UNSUPPORTED_OPCODE"),
                ("A59_bltzall_unsupported","status","ok")):
            with self.subTest(ident=ident,field=field):
                rows=self.oracle_rows()
                row=next(r for r in rows if r["id"]==ident)
                row[field]=value
                with self.assertRaises(AssertionError):
                    verify_result({"fixtures":rows})
        for ident in ("A55_store_taken","A55_store_annulled","A55_mapping_taken"):
            with self.subTest(ident=ident):
                rows=self.oracle_rows()
                row=next(r for r in rows if r["id"]==ident)
                row["memory_hex"]=row["memory_hex"][:2]+"20"+row["memory_hex"][4:]
                with self.assertRaises(AssertionError):
                    verify_result({"fixtures":rows})
        rows=self.oracle_rows()
        row=next(r for r in rows if r["id"]=="A55_store_annulled")
        row["memory_hex"]=row["memory_hex"][:16]+"1032547698badcfe"+row["memory_hex"][32:]
        with self.assertRaises(AssertionError):
            verify_result({"fixtures":rows})

    def test_w9_bridge_literal_packets(self):
        # Wire-level contract checks, from the documented synthetic ABI rather
        # than the translator or generated runtime. The expected report must
        # contain full 32-register and 4096-byte state, not only return codes.
        c=load_corpus()
        base=0x00200000
        hle,gif=0x03fffe0d,0x03fffe4d
        sentinel2,sentinel3=0x1122334455667788,0x8877665544332211
        def unpack_le(buf,widths):
            fields=[]
            off=0
            for width in widths:
                self.assertLessEqual(off+width,len(buf))
                fields.append(int.from_bytes(buf[off:off+width],"little"))
                off+=width
            self.assertEqual(off,len(buf))
            return fields

        for n,marker in (("A60_hle_opt_in_required",hle),("A60_gif_opt_in_required",gif)):
            f=c[n]
            self.assertNotIn("bridge_mode",f)
            self.assertEqual([integer(x) for x in f["words"]],
                             [0x64020007,marker,0x03e00008,0])
            self.assertEqual(f["expected"]["fault"],"UNSUPPORTED_SPECIAL")
            self.assertEqual(f["expected"]["fault_pc"],0x100004)
            self.assertEqual(f["expected"]["steps"],0)
            self.assertEqual(derive(f)[0][2:4],[sentinel2,sentinel3])

        f=c["A61_hle_clock_alias"]
        regs,mem=derive(f)
        initial=bytes.fromhex(f["data_hex"])
        self.assertEqual(regs[2:6],[0,0,base+13,base+13])
        self.assertEqual(unpack_le(initial[13:53],[4,4,8,8,8,8]),[0xf110,0,0,0,0,0])
        self.assertEqual(mem[:13],bytes([0xcc])*13)
        self.assertEqual(mem[13:77],bytes(64)) # 64-byte aliased reply
        self.assertEqual(mem[77:100],bytes([0xcc])*23)

        f=c["A61_hle_open_read_roundtrip"]
        regs,mem=derive(f)
        ini=bytes.fromhex(f["data_hex"])
        opwords=[integer(x) for x in f["words"]]
        self.assertEqual(opwords,[hle,0xde080080,0xfe080108,
                                  0x66040100,0x66050140,hle,0xde0a0190,0x03e00008,0])
        # LD r8,128(r16) and SD r8,264(r16) transport the actual handle rather
        # than assuming it was pre-populated in the second request.
        self.assertEqual((opwords[1]>>26,(opwords[1]>>21)&31,(opwords[1]>>16)&31,opwords[1]&65535),
                         (0x37,16,8,128))
        self.assertEqual((opwords[2]>>26,(opwords[2]>>21)&31,(opwords[2]>>16)&31,opwords[2]&65535),
                         (0x3f,16,8,264))
        self.assertEqual(unpack_le(ini[:40],[4,4,8,8,8,8]),[0xf101,0,0,0,base+64,11])
        self.assertEqual(ini[64:75],b"fixture.bin")
        self.assertEqual(unpack_le(ini[256:296],[4,4,8,8,8,8]),[0xf102,0,0,0,base+400,8])
        self.assertEqual(unpack_le(mem[256:296],[4,4,8,8,8,8]),[0xf102,0,1,0,base+400,8])
        self.assertEqual(mem[128:192],bytes.fromhex("01000000000000000400000000000000"+"00"*48))
        self.assertEqual(mem[320:384],bytes.fromhex("000000000000000004000000000000000400000000000000"+"00"*40))
        self.assertEqual(mem[400:408],bytes.fromhex("414f5409cccccccc"))
        self.assertEqual(regs[2:6],[0,0,base+256,base+320])
        self.assertEqual(regs[8],1)
        self.assertEqual(regs[10],0xcccccccc09544f41)
        self.assertEqual(f["expected"]["steps"],9)

        for n,status,service_status in (
                ("A61_hle_missing_blob",9,7),("A61_hle_host_only_clock",6,0),
                ("A62_hle_request_oob",2,0),("A62_hle_reply_oob",3,0),
                ("A63_gif_truncated_later_tag",13,0)):
            f=c[n]
            regs,mem=derive(f)
            self.assertEqual(regs[2:4],[status,service_status])
            self.assertEqual(mem,bytes.fromhex(f["data_hex"]).ljust(DATA_SIZE,b"\0"))
            self.assertEqual(f["expected"]["status"],"ok")
            self.assertEqual(f["expected"]["steps"],3)
        self.assertEqual(derive(c["A62_hle_request_oob"])[0][4:6],
                         [base+4096-39,MASK])
        self.assertEqual(derive(c["A62_hle_reply_oob"])[0][4:6],
                         [base,base+4096-63])

        f=c["A63_gif_mixed_packet"]
        regs,mem=derive(f)
        self.assertEqual(regs[2:6],[0,3,base+3,80])
        # First tag (NREG=2, PACKED, NLOOP=1), second (NREG=1, REGLIST,
        # NLOOP=1, EOP), the third tag is not needed. Count is 2+1, not 4
        # (unused REGLIST padding is never a register).
        t0,desc0=unpack_le(mem[3:19],[8,8])
        t1,desc1=unpack_le(mem[51:67],[8,8])
        self.assertEqual((t0&0x7fff,(t0>>15)&1,(t0>>58)&3,t0>>60,desc0),(1,0,0,2,0x1e))
        self.assertEqual((t1&0x7fff,(t1>>15)&1,(t1>>58)&3,t1>>60,desc1),(1,1,1,1,5))
        self.assertEqual(mem[83],0x55)
        self.assertEqual(mem,bytes.fromhex(f["data_hex"]).ljust(DATA_SIZE,b"\0"))

        f=c["A63_gif_truncated_later_tag"]
        mem=bytes.fromhex(f["data_hex"])
        self.assertEqual(int.from_bytes(mem[:8],"little")&0x7fff,1)
        self.assertEqual(int.from_bytes(mem[32:40],"little")&0x7fff,2)
        self.assertEqual(len(mem)-48,16) # only one of two claimed qwords available

        f=c["A63_gif_span_bounds"]
        regs,mem=derive(f)
        self.assertEqual([integer(x) for x in f["words"]],
                         [gif,0x0040402d,0x0060482d,0x66041000,0x64050000,gif,0x03e00008,0])
        self.assertEqual(integer(f["initial_regs"]["5"]),MASK)
        self.assertEqual(regs[8:10],[0x100,0]) # first result preserved through ordinary guest code
        self.assertEqual(regs[2:6],[3,0,base+4096,0]) # second result reaches parser as empty_input
        self.assertEqual(mem[:4],bytes.fromhex("10a53040"))
        self.assertEqual(f["expected"]["steps"],8)

        for n,branch,marker in (("A64_hle_in_delay_slot",0x10000002,hle),
                                ("A64_gif_in_annulled_slot",0x51000002,gif)):
            f=c[n]
            self.assertEqual([integer(x) for x in f["words"]],
                             [0x64020007,branch,marker,0,0x03e00008,0])
            self.assertEqual(f["expected"]["fault"],"HARNESS_IN_DELAY_SLOT")
            self.assertEqual(f["expected"]["fault_pc"],0x100008)
            self.assertEqual(f["expected"]["steps"],0)
            self.assertEqual(derive(f)[0][2:4],[sentinel2,sentinel3])
            self.assertEqual(derive(f)[0][8],1) # BEQL r8,r0 false, still static rejection

    def test_w9_checker_rejects_bridge_mutations(self):
        # Deliberate mocked report perturbations, not native execution.
        rows=self.oracle_rows()
        lookup={r["id"]:r for r in rows}
        self.assertEqual(verify_result({"fixtures":rows}),FIXTURE_COUNT)
        for ident,reg,value in (
                ("A60_hle_opt_in_required",2,7),
                ("A60_gif_opt_in_required",3,0),
                ("A61_hle_clock_alias",2,2),
                ("A61_hle_open_read_roundtrip",8,0),
                ("A61_hle_open_read_roundtrip",10,0x09544f41),
                ("A61_hle_missing_blob",3,0),
                ("A61_hle_host_only_clock",2,0),
                ("A62_hle_request_oob",2,3),
                ("A62_hle_reply_oob",2,0),
                ("A63_gif_mixed_packet",3,4),
                ("A63_gif_truncated_later_tag",3,1),
                ("A63_gif_span_bounds",8,0),
                ("A63_gif_span_bounds",2,0x100),
                ("A64_hle_in_delay_slot",2,7),
                ("A64_gif_in_annulled_slot",3,0)):
            with self.subTest(ident=ident,reg=reg):
                row=lookup[ident]
                orig=row["regs"][reg]
                row["regs"][reg]=f"{value:016x}"
                self.assertNotEqual(row["regs"][reg],orig)
                try:
                    with self.assertRaises(AssertionError):
                        verify_result({"fixtures":rows})
                finally:
                    row["regs"][reg]=orig
        for ident,field,value in (
                ("A60_hle_opt_in_required","fault","HARNESS_IN_DELAY_SLOT"),
                ("A61_hle_open_read_roundtrip","steps",8),
                ("A61_hle_host_only_clock","status","fault"),
                ("A64_hle_in_delay_slot","fault_pc",0x100004),
                ("A64_gif_in_annulled_slot","steps",4),
                ("A64_gif_in_annulled_slot","status","ok")):
            with self.subTest(ident=ident,field=field):
                row=lookup[ident]
                orig=row[field]
                row[field]=value
                try:
                    with self.assertRaises(AssertionError):
                        verify_result({"fixtures":rows})
                finally:
                    row[field]=orig
        # Touch bytes in expected replies, transferred payload, intact tails,
        # failed calls, GIF packet input, and rejected/annulled fixture state.
        for ident,offset in (
                ("A61_hle_clock_alias",13),("A61_hle_clock_alias",12),
                ("A61_hle_open_read_roundtrip",128),("A61_hle_open_read_roundtrip",264),
                ("A61_hle_open_read_roundtrip",336),("A61_hle_open_read_roundtrip",400),
                ("A61_hle_open_read_roundtrip",404),("A61_hle_missing_blob",96),
                ("A61_hle_host_only_clock",96),("A62_hle_reply_oob",4095),
                ("A63_gif_mixed_packet",19),("A63_gif_truncated_later_tag",48),
                ("A63_gif_span_bounds",4095),("A64_gif_in_annulled_slot",96)):
            with self.subTest(ident=ident,offset=offset):
                row=lookup[ident]
                orig=row["memory_hex"]
                corrupted=bytearray.fromhex(orig)
                corrupted[offset]^=0xff
                row["memory_hex"]=corrupted.hex()
                try:
                    with self.assertRaises(AssertionError):
                        verify_result({"fixtures":rows})
                finally:
                    row["memory_hex"]=orig
        self.assertEqual(verify_result({"fixtures":rows}),FIXTURE_COUNT)

    @staticmethod
    def oracle_rows():
        rows=[]
        for name,f in load_corpus().items():
            regs,mem=derive(f)
            e=f["expected"]
            row={"id":name,"status":e["status"],"fault":e["fault"],"fault_pc":e["fault_pc"],
                 "regs":[f"{x:016x}" for x in regs],"memory_hex":mem.hex()}
            if "steps" in e:
                row["steps"]=e["steps"]
            rows.append(row)
        return rows

    def test_boot_startup_contract(self):
        f=load_corpus()["A67_disc_startup"]
        self.assertEqual(f["initial_regs"],{})
        self.assertNotIn("bridge_mode",f)
        self.assertEqual(f["expected"]["steps"],16)
        self.assertEqual(integer(f["words"][5]) & 0x03ffffff,0x120038//4)
        regs,mem=derive(f)
        self.assertEqual(regs[28:32],[0x200000,0x201000,0,0x300000])
        self.assertEqual(regs[2],24+17+1)
        self.assertEqual(mem[:24],bytes.fromhex("18000000110000002a000000000000001100000000000000"))
        self.assertEqual(mem[24:4088],bytes(4064))
        self.assertEqual(mem[4088:],(0x300000).to_bytes(8,"little"))

    def test_mapped_startup_contract(self):
        c=load_corpus()
        f=c["A68_segmented_startup"]
        self.assertEqual(integer(f["words"][5])&0x3ffffff,0x180000//4)
        self.assertEqual(f["expected"]["steps"],17)
        regs,mem=derive(f)
        self.assertEqual((regs[2],regs[4],regs[8],regs[10]),(42,24,17,0x1a0000))
        self.assertEqual(regs[28:32],[0x240000,0x241000,0,0x300000])
        self.assertEqual(mem[:20],bytes.fromhex("18000000000000002a0000000000000011000000"))
        self.assertEqual(mem[20:4088],bytes(4068))
        self.assertEqual(mem[4088:],(0x300000).to_bytes(8,"little"))
        self.assertEqual(derive(c["A69_reverse_entry"])[0][2],0x24020008)
        for suffix,reason in (("gap","MAPPING"),("short_ro","MAPPING"),("ro_store","WRITE_PROTECTED"),
                              ("rx_store","WRITE_PROTECTED"),("nx","INDIRECT_TARGET_UNMAPPED")):
            row=c["A69_"+suffix]
            self.assertEqual(row["expected"]["fault"],reason)
            self.assertEqual(row["expected"]["fault_pc"],0x140004)
            self.assertEqual(derive(row)[1],bytes([24])+bytes(4095))

    def test_input_frame_abi(self):
        c=load_corpus()
        f=c["A65_input_frame"]
        regs,mem=derive(f)
        self.assertEqual(regs[2:6],[0,61,0x200080,208])
        self.assertEqual(regs[8:13],[12,192,4,320,256])
        self.assertEqual(mem[:4],bytes.fromhex("20f10000"))
        self.assertEqual((mem[88],mem[96],mem[116]),(1,1,12))
        self.assertEqual([int.from_bytes(mem[i:i+2],"little") for i in (176,192,208,320)],
                         [12*16,20*16,12*16,16*16])
        self.assertEqual(derive(c["A66_sllv_mask"])[0][9],0xffffffff80000000)
        self.assertEqual(c["A66_sllv_reserved"]["expected"]["fault"],"RESERVED_ENCODING")
        self.assertEqual(len(set(pixel_oracle(x) for x in range(25))),25)

    def test_partition_integrity(self):
        rows=self.oracle_rows()
        def pack(group):
            return json.dumps({"fixtures":group},separators=(",",":")).encode()
        parts=[pack(rows[i:i+96]) for i in range(0,len(rows),96)]
        legacy=pack(rows) if len(rows)<=192 else None
        self.assertEqual(verify_shards(parts,legacy),len(rows))
        for bad in (parts[:-1],parts[::-1],parts+[parts[0]],
                    [parts[0]]*len(parts),[pack(rows[:95])]+parts[1:],
                    [pack(rows[:97])]+parts[1:],[pack(rows[:96][::-1])]+parts[1:],
                    [b" " * 2097153]+parts[1:]):
            with self.assertRaises(AssertionError):
                verify_shards(bad)
        with self.assertRaises(ValueError):
            verify_shards([b'{"fixtures":[],'+parts[0][1:]]+parts[1:])
        rows[96]["memory_hex"]="ff"*4096
        with self.assertRaises(AssertionError):
            verify_shards([parts[0],pack(rows[96:192])]+parts[2:])
        if legacy:
            with self.assertRaises(AssertionError):
                verify_shards(parts,legacy+b"\n")

    def test_checker_rejects_mutations(self):
        rows=self.oracle_rows()
        self.assertEqual(verify_result({"fixtures":rows}),FIXTURE_COUNT)
        rows[0]["regs"][0]="0000000000000001"
        with self.assertRaises(AssertionError):
            verify_result({"fixtures":rows})

    def test_w4_checker_rejects_fault_mutations(self):
        # Simulated adversarial report perturbations; these test the checker,
        # not execution. Every genuine output is still supplied separately.
        for field,value in (("status","ok"),("fault","ALIGNMENT"),
                            ("fault_pc",0x00100008),("steps",3),("steps",False)):
            with self.subTest(field=field,value=value):
                rows=self.oracle_rows()
                row=next(r for r in rows if r["id"]=="A26_jal_delay_overflow")
                row[field]=value
                with self.assertRaises(AssertionError):
                    verify_result({"fixtures":rows})
        for reg,value in ((10,"8000000000000000"),(31,"0000000000300000"),(3,"0000000000000063")):
            with self.subTest(reg=reg):
                rows=self.oracle_rows()
                row=next(r for r in rows if r["id"]=="A26_jal_delay_overflow")
                row["regs"][reg]=value
                with self.assertRaises(AssertionError):
                    verify_result({"fixtures":rows})
        rows=self.oracle_rows()
        row=next(r for r in rows if r["id"]=="A26_jal_delay_overflow")
        row["memory_hex"]="1020"+row["memory_hex"][4:]
        with self.assertRaises(AssertionError):
            verify_result({"fixtures":rows})

    def test_w5_checker_rejects_semantic_mutations(self):
        # Deliberate fake-report corruptions exercise the independent
        # checker before it consumes the actual native output.
        for ident,field,value in (
                ("A40_jalr_unmapped","status","ok"),
                ("A41_jalr_delay_fault","fault_pc",0x00100000),
                ("A32_ld_alignment_before_mapping","fault","MAPPING"),
                ("A36_bgez_backward","steps",12),
                ("A42_jalr_undefined_alias","fault","RESERVED_ENCODING")):
            with self.subTest(ident=ident,field=field):
                rows=self.oracle_rows()
                row=next(r for r in rows if r["id"]==ident)
                row[field]=value
                with self.assertRaises(AssertionError):
                    verify_result({"fixtures":rows})
        for ident,reg,value in (
                ("A37_jalr_link_visible",9,"0000000000300000"),
                ("A38_jalr_capture_target",8,"0000000000100010"),
                ("A39_jalr_zero_dest",0,"0000000000100008"),
                ("A41_jalr_delay_fault",16,"123456789abcdef0"),
                ("A31_ld_alignment",8,"0000000000000000"),
                ("A33_blez_positive",2,"0000000000000000")):
            with self.subTest(ident=ident,reg=reg):
                rows=self.oracle_rows()
                row=next(r for r in rows if r["id"]==ident)
                row["regs"][reg]=value
                with self.assertRaises(AssertionError):
                    verify_result({"fixtures":rows})
        for ident in ("A30_ld_sd_page_edges","A31_sd_alignment_page_cross"):
            with self.subTest(ident=ident):
                rows=self.oracle_rows()
                row=next(r for r in rows if r["id"]==ident)
                row["memory_hex"]=row["memory_hex"][:-2]+"ff"
                with self.assertRaises(AssertionError):
                    verify_result({"fixtures":rows})

    def test_w7_checker_rejects_hilo_mutations(self):
        # Deliberately corrupted mocked reports, never native execution.
        for ident,reg,value in (
                ("A45_move_full_width",10,"0000000089abcdef"),
                ("A45_move_zero_writes",13,"0000000000000000"),
                ("A46_mult_negative_hi_lo_sign",12,"00000000fffffffe"),
                ("A46_mult_positive_lo_sign",10,"00000000a3d70a38"),
                ("A46_mult_alias_rs_low32",8,"12345678fffffff9"),
                ("A46_mult_zero_dest",0,"ffffffffffffffb3"),
                ("A46_mult_zero_dest",13,"1029384756abcdef"),
                ("A47_multu_max_squared",12,"00000000fffffffe"),
                ("A47_multu_alias_rt_low32",9,"deadbeeffffffffd"),
                ("A48_div_np",12,"0000000000000001"),
                ("A48_div_min_overflow",13,"0000000000000000"),
                ("A48_div_zero_negative",13,"ffffffffffffffff"),
                ("A49_divu_high_quotient",13,"00000000ffffffff"),
                ("A49_divu_high_remainder",12,"00000000fffffffe"),
                ("A49_divu_zero_upper_nonzero",13,"0000000000000000"),
                ("A50_mult_taken_delay",2,"0000000000000066"),
                ("A50_hilo_before_alignment_fault",13,"0000000000000000"),
                ("A50_hilo_before_alignment_fault",16,"0000000000000000"),
                ("A51_reserved_div_rd",2,"0000000000000007")):
            with self.subTest(ident=ident,reg=reg):
                rows=self.oracle_rows()
                row=next(r for r in rows if r["id"]==ident)
                row["regs"][reg]=value
                with self.assertRaises(AssertionError):
                    verify_result({"fixtures":rows})
        for ident,field,value in (
                ("A50_mult_taken_delay","steps",7),
                ("A50_hilo_before_alignment_fault","fault","MAPPING"),
                ("A50_hilo_before_alignment_fault","fault_pc",0x00100010),
                ("A50_hilo_before_alignment_fault","steps",3),
                ("A51_reserved_div_rd","fault","UNSUPPORTED_OPCODE"),
                ("A51_reserved_mfhi_rs","steps",1),
                ("A52_unsupported_mult1","status","ok")):
            with self.subTest(ident=ident,field=field):
                rows=self.oracle_rows()
                row=next(r for r in rows if r["id"]==ident)
                row[field]=value
                with self.assertRaises(AssertionError):
                    verify_result({"fixtures":rows})

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--result",type=Path)
    group.add_argument("--native",type=Path)
    args=parser.parse_args()
    try:
        count=native_shards(args.native,args.native.parent) if args.native else verify_result(json.loads(args.result.read_text(encoding="utf-8-sig"),object_pairs_hook=unique_fields))
    except (AssertionError,ValueError,KeyError,OSError,TypeError) as e:
        parser.exit(1,f"FAIL: {e}\n")
    print(f"PASS: {count} actual fixture states matched independent expected outcomes")
