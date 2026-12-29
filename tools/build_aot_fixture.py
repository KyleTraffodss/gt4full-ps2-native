"""Build deterministic, authored synthetic ELF fixtures. No commercial inputs."""
import argparse
import hashlib
import json
import re
import struct
from pathlib import Path

TEXT = 0x00100000
DATA = 0x00200000
SIZE = 4096
RETURN = 0x00300000
SCHEMA = "synthetic-aot-v1"
MAX_WORDS = 16384

def number(value, bits):
    if isinstance(value, bool):
        raise ValueError("boolean is not an integer")
    if isinstance(value, str):
        value = int(value, 16 if value.lower().startswith("0x") or any(c in "abcdefABCDEF" for c in value) else 10)
    if not isinstance(value, int) or not 0 <= value < 1 << bits:
        raise ValueError(f"out of range unsigned {bits}-bit integer")
    return value

def make_elf(words, data):
    code = struct.pack("<" + "I" * len(words), *words)
    text_offset = 0x1000
    data_offset = (text_offset + len(code) + 4095) & ~4095
    header = struct.pack("<16sHHIIIIIHHHHHH", b"\x7fELF\x01\x01\x01" + bytes(9),
                         2, 8, 1, TEXT, 52, 0, 0, 52, 32, 2, 0, 0, 0)
    ph = struct.pack("<IIIIIIII", 1,text_offset,TEXT,TEXT,len(code),len(code),5,4096)
    ph += struct.pack("<IIIIIIII",1,data_offset,DATA,DATA,SIZE,SIZE,6,4096)
    return (header+ph).ljust(text_offset,b"\0") + code.ljust(data_offset-text_offset,b"\0") + data.ljust(SIZE,b"\0")

def sha(data):
    return hashlib.sha256(data).hexdigest()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--fixtures",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=True)
    entries=[]
    seen=set()
    for src in sorted(a.fixtures.glob("*.json")):
        raw=src.read_bytes()
        obj=json.loads(raw)
        ident=obj["id"]
        if not isinstance(ident,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}",ident) or ident in seen:
            raise ValueError("invalid or duplicate fixture id")
        seen.add(ident)
        words=[number(v,32) for v in obj["words"]]
        if not 0<len(words)<=MAX_WORDS:
            raise ValueError(f"{ident}: invalid instruction count")
        data=bytes.fromhex(obj.get("data_hex",""))
        if len(data)>SIZE:
            raise ValueError("initial data exceeds mapped memory")
        regs=[0]*32
        regs[31]=RETURN
        for k,v in obj.get("initial_regs",{}).items():
            idx=int(k)
            if not 0<=idx<32: raise ValueError("invalid register")
            if idx==0 and number(v,64)!=0: raise ValueError("r0 must begin zero")
            regs[idx]=number(v,64)
        elf=make_elf(words,data)
        name=ident+".elf"
        (a.out/name).write_bytes(elf)
        entries.append({"id":ident,"elf":name,"elf_sha256":sha(elf),"source_sha256":sha(raw),"initial_regs":[f"{n:016x}" for n in regs]})
    if not entries:
        raise ValueError("no synthetic fixture JSON files")
    manifest={"schema":SCHEMA,"fixture_count":len(entries),"fixtures":entries}
    (a.out/"fixture_manifest.json").write_text(json.dumps(manifest,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    print(f"generated {len(entries)} synthetic ELF fixtures")

if __name__=="__main__":
    main()
