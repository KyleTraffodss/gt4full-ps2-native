"""Add only generated DEX and synthetic native payload to aapt2 base APK."""
from pathlib import Path
import shutil
import struct
import sys
import zipfile

def verify(apk):
    with zipfile.ZipFile(apk) as z:
        names = z.namelist()
        if len(names) != len(set(names)) or z.testzip() is not None:
            raise SystemExit("APK duplicate/corrupt entries")
        if "AndroidManifest.xml" not in names or "classes.dex" not in names:
            raise SystemExit("APK incomplete")
        libs = [n for n in names if n.startswith("lib/") and not n.endswith("/")]
        if libs != ["lib/arm64-v8a/libps2kit.so"]:
            raise SystemExit("Unexpected native payload")
        i = z.getinfo(libs[0])
        b = z.read(i)
        if i.compress_type != zipfile.ZIP_STORED or len(b) < 64 or b[:6] != b"\x7fELF\x02\x01" or struct.unpack_from("<H",b,18)[0] != 183:
            raise SystemExit("Expected uncompressed ELF64 little-endian EM_AARCH64")
        print("APK payload verified:", i.filename, len(b), "bytes")

def package(base,dex,lib,out):
    if out.exists():
        raise SystemExit("Refusing overwrite")
    shutil.copyfile(base,out)
    with zipfile.ZipFile(out,"a",compression=zipfile.ZIP_STORED) as z:
        files=sorted(dex.glob("classes*.dex"))
        if not files or any(p.name in z.namelist() for p in files):
            raise SystemExit("Missing or colliding DEX")
        for p in files:
            z.write(p,p.name)
        z.write(lib,"lib/arm64-v8a/libps2kit.so")
    verify(out)

if __name__=="__main__":
    if len(sys.argv)==3 and sys.argv[1]=="--verify":
        verify(Path(sys.argv[2]))
    elif len(sys.argv)==5:
        package(*map(Path,sys.argv[1:]))
    else:
        raise SystemExit("Usage: package_apk.py BASE DEX_DIR LIB OUT | --verify APK")
