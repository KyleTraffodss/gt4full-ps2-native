"""Independent hand-derived fixture oracle; does not import production translator."""
import argparse
import json
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parents[1] / "fixtures" / "aot"
MASK = (1 << 64) - 1
SENTINEL = 0x00300000
DATA_SIZE = 4096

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
    for name,f in corpus.items():
        r,e=actual[name],f["expected"]
        for key in ("status","fault","fault_pc"):
            if r[key]!=e[key]:
                raise AssertionError(f"{name}: {key} {r[key]!r} != {e[key]!r}")
        regs,mem=derive(f)
        got=[integer(x) for x in r["regs"]]
        if len(got)!=32 or got!=regs:
            diff=[(i,hex(a),hex(b)) for i,(a,b) in enumerate(zip(got,regs)) if a!=b]
            raise AssertionError(f"{name}: register count {len(got)}; differences {diff}")
        if bytes.fromhex(r["memory_hex"])!=mem:
            raise AssertionError(f"{name}: memory differs")
    return len(actual)

class FixtureTests(unittest.TestCase):
    def test_corpus(self):
        corpus=load_corpus()
        self.assertEqual(len(corpus),17)
        self.assertEqual({n.split("_")[0] for n in corpus},{f"A{i:02}" for i in range(1,14)})
        for n,f in corpus.items():
            with self.subTest(name=n):
                self.assertTrue(f["words"])
                self.assertTrue(all(0<=integer(x)<=0xffffffff for x in f["words"]))
                self.assertEqual(f["provenance"],"Authored synthetic fixture; no game content")
                self.assertIn(f["expected"]["status"],{"ok","fault","rejected"})
                self.assertEqual(f["expected"]["fault_pc"] is None,f["expected"]["status"]=="ok")
                derive(f)
    def test_anchors(self):
        c=load_corpus()
        self.assertEqual(integer(c["A01_wrap_zero"]["words"][0]),0x2408ffff)
        self.assertEqual(integer(c["A04_branch_taken"]["words"][-2]),0x03e00008)
        self.assertEqual(derive(c["A12_abi"])[1][248:256].hex(),"4433221100003000")
        self.assertEqual(derive(c["A03_load_store"])[1][:12].hex(),"80ff341280ff800080ff3412")
    def test_checker_rejects_mutations(self):
        rows=[]
        for name,f in load_corpus().items():
            regs,mem=derive(f)
            e=f["expected"]
            rows.append({"id":name,"status":e["status"],"fault":e["fault"],"fault_pc":e["fault_pc"],
                         "regs":[f"{x:016x}" for x in regs],"memory_hex":mem.hex()})
        self.assertEqual(verify_result({"fixtures":rows}),17)
        rows[0]["regs"][0]="0000000000000001"
        with self.assertRaises(AssertionError):
            verify_result({"fixtures":rows})

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--result",type=Path,required=True)
    args=parser.parse_args()
    try:
        count=verify_result(json.loads(args.result.read_text(encoding="utf-8-sig")))
    except (AssertionError,ValueError,KeyError,OSError,TypeError) as e:
        parser.exit(1,f"FAIL: {e}\n")
    print(f"PASS: {count} actual fixture states matched independent expected outcomes")
