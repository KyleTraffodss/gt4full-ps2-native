"""Structural ARM64 shared ELF/APK verifier, not native execution or game proof.

Reads files only, never extracts APK entries or installs an application.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys
from zipfile import BadZipFile, ZipFile

MAX_LIBRARY_BYTES = 128 * 1024 * 1024
ELF_HDR = struct.Struct("<16sHHIQQQIHHHHHH")
PHDR = struct.Struct("<IIQQQQQQ")
EM_AARCH64 = 183
ET_DYN = 3
PT_LOAD = 1
PF_X = 1
LIB_PREFIX = "lib/arm64-v8a/"
REQUIRED_LIB = LIB_PREFIX + "libps2kit.so"


def bounded_file(path: Path) -> bytes:
    with path.open("rb") as file:
        data = file.read(MAX_LIBRARY_BYTES + 1)
    if len(data) > MAX_LIBRARY_BYTES:
        raise ValueError("ELF exceeds maximum size")
    return data


def verify_elf(data: bytes) -> dict:
    if len(data) < ELF_HDR.size:
        raise ValueError("Truncated ELF64 header")
    (ident, etype, machine, version, entry, phoff, _shoff, _flags,
     ehsize, phentsize, phnum, _shentsize, _shnum, _shstrndx) = ELF_HDR.unpack_from(data)
    if ident[:7] != b"\x7fELF\x02\x01\x01":
        raise ValueError("Expected ELF64 little-endian current-version magic")
    if machine != EM_AARCH64 or etype != ET_DYN or version != 1:
        raise ValueError(f"Expected AArch64 ET_DYN v1; machine={machine} type={etype} version={version}")
    if ehsize != ELF_HDR.size or phentsize != PHDR.size or not 0 < phnum < 65535:
        raise ValueError("Invalid ELF64 program header layout")
    if phoff < ehsize or phoff + phnum * phentsize > len(data):
        raise ValueError("Program headers out of bounds")
    loads = executable = 0
    for i in range(phnum):
        kind, flags, off, va, _pa, file_size, mem_size, alignment = PHDR.unpack_from(data, phoff + i * phentsize)
        if kind != PT_LOAD:
            continue
        if file_size > mem_size or off > len(data) or file_size > len(data) - off:
            raise ValueError("PT_LOAD file extent invalid")
        if mem_size > (1 << 64) - 1 - va:
            raise ValueError("PT_LOAD virtual extent overflows")
        if alignment > 1 and (alignment & (alignment - 1) or off % alignment != va % alignment):
            raise ValueError("PT_LOAD alignment invalid")
        loads += 1
        if flags & PF_X and file_size:
            executable += 1
    if not loads or not executable:
        raise ValueError("No file-backed executable PT_LOAD")
    return {"elf_class": 64, "endianness": "little", "machine": machine,
            "type": etype, "entry": entry, "pt_load": loads,
            "executable_load": executable, "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "structural_check": "PASS", "execution": "NOT_RUN"}


def verify_apk(path: Path) -> dict:
    with ZipFile(path, "r") as archive:
        entries = archive.infolist()
        names = [item.filename for item in entries]
        if len(set(names)) != len(names):
            raise ValueError("Duplicate ZIP entry names")
        if "AndroidManifest.xml" not in names or "classes.dex" not in names:
            raise ValueError("Expected AndroidManifest.xml and classes.dex")
        if REQUIRED_LIB not in names:
            raise ValueError(f"Missing {REQUIRED_LIB}")
        native = [info for info in entries if info.filename.startswith("lib/") and not info.is_dir()]
        results = {}
        for info in native:
            suffix = info.filename[len(LIB_PREFIX):]
            if not info.filename.startswith(LIB_PREFIX) or "/" in suffix or not suffix.endswith(".so"):
                raise ValueError(f"Non-ARM64 or invalid native library entry: {info.filename!r}")
            if not 0 < info.file_size <= MAX_LIBRARY_BYTES:
                raise ValueError(f"Invalid library size: {info.filename!r}")
            with archive.open(info, "r") as file:
                data = file.read(MAX_LIBRARY_BYTES + 1)
            if len(data) != info.file_size:
                raise ValueError(f"Library size mismatch: {info.filename!r}")
            results[info.filename] = verify_elf(data)
    with path.open("rb") as file:
        apk_digest = hashlib.file_digest(file, "sha256").hexdigest()
    return {"apk": str(path), "apk_sha256": apk_digest,
            "abi": "arm64-v8a", "libraries": results,
            "structural_check": "PASS", "execution": "NOT_RUN",
            "manifest_contents_signature_and_installability": "NOT_VERIFIED"}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apk", type=Path)
    group.add_argument("--elf", type=Path)
    args = parser.parse_args(argv)
    try:
        result = verify_apk(args.apk) if args.apk else verify_elf(bounded_file(args.elf))
    except (OSError, ValueError, RuntimeError, BadZipFile, struct.error) as exc:
        print(json.dumps({"structural_check": "FAIL", "execution": "NOT_RUN",
                          "error": str(exc)}, sort_keys=True))
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
