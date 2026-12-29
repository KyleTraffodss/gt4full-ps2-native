"""Build deterministic, authored synthetic ELF fixtures. No commercial inputs."""
import argparse
import synthetic_boot
import hashlib
import json
import re
import struct
import os
import tempfile
from pathlib import Path

TEXT = 0x00100000
DATA = 0x00200000
SIZE = 4096
RETURN = 0x00300000
SCHEMA = "synthetic-aot-v1"
BRIDGE_MODE = "synthetic-host-services-v1"

# The optional mode is a fixture-only harness contract, never PS2 BREAK
# semantics, BIOS service numbers, or an opt-in inferred from the ELF words.
def bridge_mode(obj):
    if "bridge_mode" not in obj: return None
    value = obj["bridge_mode"]
    if type(value) is not str or value != BRIDGE_MODE:
        raise ValueError("invalid synthetic bridge_mode")
    return value

MAX_WORDS = 16384
# Shared fixture-generation count and report budgets; total suite size is
# distinct from the per-report size. Never emit an unbounded aggregate.
MAX_FIXTURES = 384
SHARD_FIXTURES = 96
LEGACY_FIXTURES = 192
MAX_REPORT_BYTES = 2 * 1024 * 1024
MAX_TOTAL_WORDS = 65536
MAX_JSON = 1024 * 1024

def valid_ident(value):
    return (isinstance(value,str) and bool(re.fullmatch(r'[A-Za-z0-9_-]{1,64}',value))
            and value.upper() not in {'CON','PRN','AUX','NUL',*(f'COM{i}' for i in range(1,10)),*(f'LPT{i}' for i in range(1,10))})

def strict_json(raw):
    if len(raw) > MAX_JSON: raise ValueError("JSON exceeds byte limit")
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result: raise ValueError(f"duplicate JSON key: {key}")
            result[key] = value
        return result
    def reject_constant(value): raise ValueError(f"invalid JSON constant: {value}")
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=reject_constant)

def plain(path):
    path=Path(path)
    if any(p.is_symlink() or getattr(p,"is_junction",lambda:False)() for p in (path,*path.parents)):
        raise ValueError(f"symlink/junction path: {path.name}")
    return path

def bounded_read(path, limit):
    path=plain(path)
    if not path.is_file() or path.stat().st_size>limit: raise ValueError(f"invalid input size or type: {path.name}")
    with path.open("rb") as f: raw=f.read(limit+1)
    if len(raw)>limit: raise ValueError("input exceeded size limit")
    return raw

def invalidate(path):
    path=plain(path)
    if path.exists():
        if not path.is_file(): raise ValueError(f"output is not a regular file: {path.name}")
        path.unlink()

def atomic_write(path, raw):
    path=plain(path)
    if path.exists() and not path.is_file(): raise ValueError(f"output is not a regular file: {path.name}")
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".aot-", delete=False) as f:
        tmp=Path(f.name)
        try: f.write(raw); f.flush(); os.fsync(f.fileno())
        except BaseException:
            f.close(); tmp.unlink(); raise
    try: os.replace(tmp,path)
    finally:
        if tmp.exists(): tmp.unlink()

def json_bytes(value):
    return (json.dumps(value,indent=2,sort_keys=True)+"\n").encode("utf-8")

def number(value, bits):
    if isinstance(value, bool):
        raise ValueError("boolean is not an integer")
    if isinstance(value, str):
        if not re.fullmatch(r"(?:0[xX])?[0-9a-fA-F]+", value): raise ValueError("invalid hex integer string")
        value = int(value, 16)
    if not isinstance(value, int) or not 0 <= value < 1 << bits:
        raise ValueError(f"out of range unsigned {bits}-bit integer")
    return value

def make_elf(words, data):
    if not 0<len(words)<=MAX_WORDS or len(data)>SIZE: raise ValueError("invalid fixture segment size")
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
    plain(a.out).mkdir(parents=True,exist_ok=True)
    # Invalidate only our own derived products, not the source or any unrelated files.
    for name in ("fixture_manifest.json","translation_manifest.json","aot_suite.cpp"):
        invalidate(a.out/name)
    entries=[]
    pending=[]
    seen=set()
    total_words=0
    inputs=sorted(plain(a.fixtures).glob("*.json"))
    if not 0<len(inputs)<=MAX_FIXTURES: raise ValueError("invalid fixture count")
    for src in inputs:
        raw=bounded_read(src, MAX_JSON)
        obj=strict_json(raw)
        if type(obj) is not dict or not {"id","words"}<=obj.keys() or set(obj)-{"id","words","data_hex","initial_regs","provenance","expected","bridge_mode","boot_profile","layout"}:
            raise ValueError("invalid synthetic fixture fields")
        mode=bridge_mode(obj)
        ident=obj["id"]
        if not valid_ident(ident) or ident.casefold() in seen or ident != src.stem:
            raise ValueError("invalid or duplicate fixture id")
        seen.add(ident.casefold())
        if not isinstance(obj["words"],list) or not 0<len(obj["words"])<=MAX_WORDS:
            raise ValueError(f"{ident}: invalid instruction count")
        total_words+=len(obj["words"])
        if total_words>MAX_TOTAL_WORDS: raise ValueError("total instruction budget exceeded")
        words=[number(v,32) for v in obj["words"]]
        data=bytes.fromhex(obj.get("data_hex",""))
        if len(data)>SIZE:
            raise ValueError("initial data exceeds mapped memory")
        regs=[0]*32
        regs[31]=RETURN
        for k,v in obj.get("initial_regs",{}).items():
            if not re.fullmatch(r"(?:0|[1-9][0-9]?)",k): raise ValueError("invalid register key")
            idx=int(k)
            if not 0<=idx<32: raise ValueError("invalid register")
            if idx==0 and number(v,64)!=0: raise ValueError("r0 must begin zero")
            regs[idx]=number(v,64)
        boot=synthetic_boot.enabled(obj)
        if boot and obj.get("initial_regs",{}):
            raise ValueError("boot profile initializes its own registers")
        if obj.get("boot_profile")==synthetic_boot.MAPPED:
            elf=synthetic_boot.mapped_executable(words,data,obj.get("layout"))
        else:
            if "layout" in obj: raise ValueError("unexpected boot layout")
            elf=synthetic_boot.executable(words,data) if boot else make_elf(words,data)
        name=ident+".elf"
        # Validate all fixtures before publishing any new ELF.
        plain(a.out/name)
        pending.append((a.out/name,elf))
        entry={"id":ident,"elf":name,"elf_sha256":sha(elf),"source_sha256":sha(raw),"initial_regs":[f"{n:016x}" for n in regs]}
        if boot:
            entry["boot_profile"]=obj["boot_profile"]
            disc=synthetic_boot.image(elf,obj["boot_profile"])
            entry["disc_sha256"]=sha(disc)
            pending.append((plain(a.out/(ident+".disc-fixture")),disc))
        if mode is not None: entry["bridge_mode"]=mode
        entries.append(entry)
    if not entries:
        raise ValueError("no synthetic fixture JSON files")
    manifest={"schema":SCHEMA,"fixture_count":len(entries),"fixtures":entries}
    for path,elf in pending: atomic_write(path,elf)
    atomic_write(a.out/"fixture_manifest.json",json_bytes(manifest))
    print(f"generated {len(entries)} synthetic ELF fixtures")

if __name__=="__main__":
    main()
