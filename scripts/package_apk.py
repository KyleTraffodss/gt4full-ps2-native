"""Deterministically package a bounded synthetic APK, fail closed on unsafe ZIPs."""
from pathlib import Path, PurePosixPath
import os
import re
import shutil
import stat
import struct
import sys
import tempfile
import zipfile

MAX_TOTAL = 64 * 1024 * 1024
MAX_ENTRY = 32 * 1024 * 1024
MAX_ENTRIES = 4096
STAMP = (1980, 1, 1, 0, 0, 0)
LIB = "lib/arm64-v8a/libps2kit.so"
DEX_RE = re.compile(r"classes(?:[2-9]|[1-9][0-9]+)?\.dex\Z")

def safe_name(name):
    if not name or "\\" in name or ":" in name or name.startswith("/") or any(ord(c) < 32 for c in name):
        raise ValueError(f"Unsafe ZIP entry: {name!r}")
    parts = name.rstrip("/").split("/")
    if any(p in ("", ".", "..") for p in parts):
        raise ValueError(f"Unsafe ZIP entry: {name!r}")
    return name.casefold()

def inspect(z, base_only=False):
    entries=z.infolist()
    if not entries or len(entries) > MAX_ENTRIES:
        raise ValueError("Invalid ZIP entry count")
    total=0
    seen=set()
    for i in entries:
        key=safe_name(i.orig_filename)
        if i.orig_filename!=i.filename:
            raise ValueError("ZIP name normalized or truncated by parser")
        if key in seen:
            raise ValueError(f"Duplicate ZIP entry: {i.filename}")
        seen.add(key)
        mode=i.external_attr >> 16
        if stat.S_ISLNK(mode) or (mode and stat.S_IFMT(mode) not in (0, stat.S_IFREG, stat.S_IFDIR)):
            raise ValueError("Non-regular ZIP entry")
        if i.flag_bits & 1 or i.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            raise ValueError("Encrypted or unsupported ZIP entry")
        if not 0 <= i.file_size <= MAX_ENTRY or (i.is_dir() and i.file_size != 0):
            raise ValueError("Invalid ZIP entry size")
        total += i.file_size
        if total > MAX_TOTAL:
            raise ValueError("APK total uncompressed size cap")
        n=i.filename
        if n in ("AndroidManifest.xml","resources.arsc") or n.startswith("res/"):
            continue
        if not base_only and (DEX_RE.fullmatch(n) or n==LIB or re.fullmatch(r"META-INF/(?:MANIFEST\.MF|[A-Za-z0-9_-]+\.(?:SF|RSA|DSA|EC))", n)):
            continue
        raise ValueError(f"Unexpected APK payload: {n!r}")
    if "AndroidManifest.xml" not in z.namelist():
        raise ValueError("APK missing manifest")
    if z.testzip() is not None:
        raise ValueError("Corrupt ZIP entry")
    return entries

def check_dex_names(names):
    if not names or any(not DEX_RE.fullmatch(n) for n in names):
        raise ValueError("Missing or invalid DEX filename")
    ordered=sorted(names, key=lambda n: 1 if n=="classes.dex" else int(n[7:-4]))
    expected=["classes.dex"]+[f"classes{i}.dex" for i in range(2,len(names)+1)]
    if ordered!=expected:
        raise ValueError("Noncontiguous DEX sequence")
    return ordered

def check_dex(data):
    if len(data)<112 or not re.match(br"dex\n[0-9]{3}\x00",data[:8]):
        raise ValueError("Invalid DEX header")

def check_lib(data):
    if len(data)<64 or data[:6]!=b"\x7fELF\x02\x01" or struct.unpack_from("<HH",data,16)!=(3,183):
        raise ValueError("Expected ELF64 little-endian EM_AARCH64 ET_DYN library")

def bounded(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected regular input file")
    if not 0 < path.stat().st_size <= MAX_ENTRY:
        raise ValueError("Input file exceeds size cap")
    with path.open("rb") as f:
        b=f.read(MAX_ENTRY+1)
    if not b or len(b)>MAX_ENTRY:
        raise ValueError("Input size invalid")
    return b

def verify(apk):
    if apk.is_symlink() or not apk.is_file() or apk.stat().st_size>MAX_TOTAL:
        raise ValueError("Invalid bounded APK input")
    with zipfile.ZipFile(apk) as z:
        inspect(z)
        names=z.namelist()
        dex_names=check_dex_names([n for n in names if DEX_RE.fullmatch(n)])
        for name in dex_names:
            check_dex(z.read(name))
        if LIB not in names:
            raise ValueError("Missing native payload")
        i=z.getinfo(LIB)
        if i.compress_type!=zipfile.ZIP_STORED:
            raise ValueError("Native payload must be uncompressed")
        check_lib(z.read(i))
        print("APK payload verified:",LIB,i.file_size,"bytes")

def write_entry(z,name,data,method):
    i=zipfile.ZipInfo(name,STAMP)
    i.create_system=3
    i.external_attr=((stat.S_IFDIR|0o755)<<16|0x10) if name.endswith("/") else ((stat.S_IFREG|0o644)<<16)
    i.compress_type=method
    z.writestr(i,data,compress_type=method,compresslevel=9 if method==zipfile.ZIP_DEFLATED else None)

def package(base,dex,lib,out):
    if out.exists() or out.is_symlink():
        raise ValueError("Refusing overwrite")
    if base.is_symlink() or not base.is_file() or base.stat().st_size>MAX_TOTAL:
        raise ValueError("Invalid bounded base APK")
    if dex.is_symlink() or not dex.is_dir():
        raise ValueError("Missing DEX directory")
    files=list(dex.iterdir())
    if len(files)>MAX_ENTRIES or not lib.is_file():
        raise ValueError("Missing lib or excessive DEX count")
    if sum(p.stat().st_size for p in files)+lib.stat().st_size>MAX_TOTAL:
        raise ValueError("APK payload total size cap")
    names=check_dex_names([p.name for p in files])
    extra={}
    for name in names:
        data=bounded(dex/name)
        check_dex(data)
        extra[name]=data
    extra[LIB]=bounded(lib)
    check_lib(extra[LIB])
    # Validate all inputs before publishing. Fresh temporary in same output folder;
    # exclusive destination creation prevents a concurrent overwrite.
    with zipfile.ZipFile(base) as src:
        entries=inspect(src,base_only=True)
        if sum(i.file_size for i in entries)+sum(map(len,extra.values()))>MAX_TOTAL:
            raise ValueError("APK total uncompressed size cap")
        with tempfile.TemporaryDirectory(prefix=".apk-",dir=out.parent) as tmp:
            staged=Path(tmp)/"verified.apk"
            with zipfile.ZipFile(staged,"w",allowZip64=False) as z:
                for i in sorted(entries,key=lambda i:i.filename):
                    write_entry(z,i.filename,src.read(i),i.compress_type)
                for name in sorted(extra):
                    write_entry(z,name,extra[name],zipfile.ZIP_STORED)
            verify(staged)
            created=False
            try:
                with out.open("xb") as dst:
                    created=True
                    with staged.open("rb") as f:
                        shutil.copyfileobj(f,dst)
                    dst.flush()
                    os.fsync(dst.fileno())
            except BaseException:
                if created:
                    out.unlink()
                raise

if __name__=="__main__":
    try:
        if len(sys.argv)==3 and sys.argv[1]=="--verify":
            verify(Path(sys.argv[2]))
        elif len(sys.argv)==5:
            package(*map(Path,sys.argv[1:]))
        else:
            raise ValueError("Usage: package_apk.py BASE DEX_DIR LIB OUT | --verify APK")
    except (OSError,ValueError,zipfile.BadZipFile,RuntimeError) as e:
        print(f"APK packaging FAIL: {e}",file=sys.stderr)
        raise SystemExit(1)
