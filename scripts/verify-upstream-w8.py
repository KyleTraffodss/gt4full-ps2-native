"""Read-only evidence checker for the authored A06 upstream HOST AOT gate.

Does not execute a compiler, APK, ISO, handset or host executable. A valid
bundle establishes consistency of retained evidence, not a cryptographic
source-to-binary attestation. An independent real rerun is a separate gate.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import sys
import tomllib

PIN = "d21b8ac6cdb50e76e9f5417619cc07d5b4b4dac9"
# Hashes independently re-read from the W6/W7 immutable official blob cache.
ANCHORS = {
    "ps2xRecomp/src/lib/ps2_recompiler.cpp": "65b3755e8697f2ceaa39825d7e43a477285a7099bd692f2f10a97f495bb734a3",
    "ps2xRecomp/src/lib/elf_parser.cpp": "c36ea21a480b0c28680d83928c5272cebd62c7d8d42ace31052654a9460b2b8f",
    "ps2xRecomp/src/lib/r5900_decoder.cpp": "3c7c8bed57c59911de9b893cee658db56a8992dc31ae3cebda81a317a7ab6de2",
    "ps2xRecomp/src/lib/config_manager.cpp": "5367d142de74ec8172598ee6430b3c3e8d4482aa2921832f5fe2d3aa14d528d5",
    # Independently recomputed Git blob SHA-1 against the frozen W6 tree.
    "ps2xRecomp/src/lib/function_emitter.cpp": "a0dc4503e18abd010fa008f2e5b03b16ed9d05434435ff49725a72c11102ba84",
    "ps2xRecomp/src/lib/function_table_emitter.cpp": "256e875ee2b0820a9473cf06111ead34dd4bb1615c9860ad84a41633b4965dbb",
    "ps2xRecomp/src/lib/control_flow_emitter.cpp": "6747596f203482b3fbdc1124392543c167088ce8b132db5ce64595a52f3633de",
}
ENTRY, LEAF, DATA, EXIT = 0x100000, 0x100018, 0x200000, 0x300000
WORDS = (0x03E08021, 0x0C040006, 0x24040007, 0x24430001, 0x02000008,
         0, 0x24820005, 0x03E00008, 0x24420002)
TEXT = struct.pack("<9I", *WORDS)
ZERO_DATA = bytes(4096)
INITIAL = tuple(EXIT if i == 31 else 0 for i in range(32))
FINAL = tuple({2: 14, 3: 15, 4: 7, 16: EXIT, 31: ENTRY+12}.get(i, 0)
              for i in range(32))
SCHEMA = "upstream-a06-host-v1"
MAX_BUNDLE = 256 * 1024
MAX_ARTIFACT = 64 * 1024 * 1024
MAX_TEXT = 4 * 1024 * 1024
MAX_REPORT = 64 * 1024

class EvidenceError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise EvidenceError(message)


def exact_keys(obj, keys, label):
    require(isinstance(obj, dict) and set(obj) == set(keys), f"{label}: unexpected/missing fields")


def strict_json(raw, label):
    def pairs(items):
        out = {}
        for key, val in items:
            require(key not in out, f"{label}: duplicate key {key}")
            out[key] = val
        return out
    def reject(value):
        raise EvidenceError(f"{label}: nonfinite JSON number {value}")
    try:
        return json.loads(raw, object_pairs_hook=pairs, parse_constant=reject)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise EvidenceError(f"{label}: invalid JSON") from exc


def plain(path):
    path = Path(path).absolute()
    for p in (path, *path.parents):
        require(not p.is_symlink() and not getattr(p, "is_junction", lambda: False)(),
                "symlink/junction path")
    return path


def bounded(path, limit):
    path = plain(path)
    require(path.is_file() and 0 < path.stat().st_size <= limit, "invalid/missing artifact size")
    with path.open("rb") as handle:
        data = handle.read(limit+1)
    require(0 < len(data) <= limit, "artifact exceeds byte cap")
    return data


def safe_join(root, rel):
    require(isinstance(rel, str) and len(rel) <= 300 and
            re.fullmatch(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*", rel),
            "artifact path must be a simple relative POSIX path")
    parts = rel.split("/")
    require(all(p not in (".", "..") and not p.endswith(".") and
                p.split(".")[0].upper() not in
                {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                 *(f"LPT{i}" for i in range(1, 10))}
                for p in parts), "unsafe artifact path component")
    return plain(root.joinpath(*parts))


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class Artifacts:
    def __init__(self, root):
        self.root = plain(root)
        self.used = set()

    def get(self, item, label, limit=MAX_ARTIFACT):
        exact_keys(item, ("path", "sha256"), label)
        path = safe_join(self.root, item["path"])
        key = str(path).casefold()
        require(key not in self.used, f"{label}: duplicate artifact path")
        self.used.add(key)
        require(isinstance(item["sha256"], str) and re.fullmatch(r"[0-9a-f]{64}", item["sha256"]),
                f"{label}: invalid SHA256")
        raw = bounded(path, limit)
        require(sha(raw) == item["sha256"], f"{label}: disk SHA256 mismatch")
        return path, raw


def read_source_anchors(root):
    root = plain(root)
    for rel, expected in ANCHORS.items():
        require(sha(bounded(safe_join(root, rel), 2*1024*1024)) == expected,
                f"upstream pin anchor mismatch: {rel}")


def get_u(value, bits=64):
    # Hex strings must carry '0x' or be fixed-width 16 nybbles. Integers are
    # exact uints; bool and implicit decimal/hex ambiguity rejected.
    if isinstance(value, str):
        require(re.fullmatch(r"(?:0x[0-9a-fA-F]{1,16}|[0-9a-fA-F]{16})", value),
                "invalid unsigned register/address literal")
        value = int(value, 16)
    require(type(value) is int and 0 <= value < 1 << bits, "unsigned value out of range")
    return value


def span(data, at, length):
    require(0 <= at <= len(data) and 0 <= length <= len(data)-at,
            "binary span out of bounds")
    return data[at:at+length]


def check_elf(raw):
    """Exact authored PT_LOAD payload and independent STT_FUNC boundaries."""
    require(len(raw) >= 52 and raw[:9] == b"\x7fELF\x01\x01\x01\x00\x00",
            "expected ELF32 LE current version/SYSV")
    fields = struct.unpack("<16sHHIIIIIHHHHHH", raw[:52])
    _, typ, machine, version, entry, phoff, shoff, _, ehsize, phentsize, phnum, shentsize, shnum, shstr = fields
    require((typ, machine, version, entry, ehsize, phentsize) == (2, 8, 1, ENTRY, 52, 32),
            "wrong ELF type, machine, entry or header size")
    require(phnum == 2 and 2 <= shnum <= 64 and shentsize == 40 and 0 < shstr < shnum,
            "expected two load segments and symbol-rich section table")
    ph = span(raw, phoff, phnum*32)
    segments = {}
    ranges = []
    for i in range(phnum):
        kind, off, vaddr, paddr, filesz, memsz, flags, align = struct.unpack_from("<8I", ph, 32*i)
        require(kind == 1 and vaddr == paddr and vaddr in (ENTRY, DATA) and vaddr not in segments,
                "unexpected/duplicate ELF segment")
        want = TEXT if vaddr == ENTRY else ZERO_DATA
        want_flags = 5 if vaddr == ENTRY else 6
        require(filesz == memsz == len(want) and flags == want_flags and
                align in (4, 16, 4096) and off % align == vaddr % align,
                "wrong segment range/alignment/permissions")
        require(span(raw, off, filesz) == want, "ELF payload differs from literal A06")
        require(off >= phoff+len(ph), "segment overlaps headers")
        ranges.append((off, off+filesz))
        segments[vaddr] = (off, filesz)
    require(set(segments) == {ENTRY, DATA}, "missing text/data segment")
    a, b = sorted(ranges)
    require(a[1] <= b[0], "ELF segments overlap")
    table = span(raw, shoff, shnum * 40)
    sections = [struct.unpack_from("<10I", table, i*40) for i in range(shnum)]
    executable = []
    alloc = {}
    symtabs = []
    for i, (name, typ, flags, addr, off, size, link, info, align, entsize) in enumerate(sections):
        if flags & 2: # SHF_ALLOC
            require(typ == 1 and addr in segments and (off, size) == segments[addr]
                    and addr not in alloc, "unexpected allocated/mismatched section")
            alloc[addr] = i
            require(flags == (6 if addr == ENTRY else 3),
                    "wrong section flags")
            if flags & 4:
                executable.append(i)
        if typ == 2: # SHT_SYMTAB
            require(0 < link < shnum and sections[link][1] == 3 and
                    entsize == 16 and size % 16 == 0 and 16 <= size <= 4096,
                    "invalid ELF symbol table")
            symtabs.append((off, size, sections[link][4], sections[link][5]))
    require(set(alloc) == {ENTRY, DATA} and len(executable) == 1 and len(symtabs) == 1,
            "missing/duplicate ELF sections or symbol table")
    off, size, stroff, strsize = symtabs[0]
    require(0 < strsize <= 65536, "symbol string table too large")
    strings = span(raw, stroff, strsize)
    syms = span(raw, off, size)
    functions = {}
    for i in range(0, size, 16):
        name, value, n, info, other, section = struct.unpack_from("<IIIBBH", syms, i)
        if info & 0xf != 2:
            continue
        require(section == executable[0] and (value, n) in ((ENTRY, 24), (LEAF, 12))
                and value not in functions, "unexpected or duplicate STT_FUNC boundary")
        require(0 < name < len(strings) and b"\x00" in strings[name:], "invalid function symbol name")
        symbol = strings[name:strings.index(b"\x00", name)].decode("ascii", "strict")
        require(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,127}", symbol), "invalid function symbol")
        functions[value] = symbol
    require(set(functions) == {ENTRY, LEAF}, "both A06 STT_FUNC symbols required")
    return functions


def check_pe(raw, label):
    require(len(raw) >= 64 and raw[:2] == b"MZ", f"{label}: no PE executable")
    at = struct.unpack_from("<I", raw, 0x3c)[0]
    header = span(raw, at, 24)
    require(header[:4] == b"PE\0\0", f"{label}: no PE signature")
    machine, count, _, _, _, opt_size, flags = struct.unpack("<HHIIIHH", header[4:])
    require(machine == 0x8664 and 0 < count <= 96 and flags & 2 and not flags & 0x2000,
            f"{label}: not AMD64 executable")
    opt = span(raw, at+24, opt_size)
    require(len(opt) >= 112 and struct.unpack_from("<H", opt)[0] == 0x20b,
            f"{label}: not PE32+")
    table = span(raw, at+24+opt_size, 40*count)
    code = False
    for i in range(count):
        sec = table[i*40:(i+1)*40]
        size, ptr = struct.unpack_from("<II", sec, 16)
        characteristics = struct.unpack_from("<I", sec, 36)[0]
        if size:
            span(raw, ptr, size)
        code |= bool(size and characteristics & 0x20 and characteristics & 0x20000000)
    require(code, f"{label}: no executable code section")


def check_config(raw, path, elf, registration, workdir):
    config = tomllib.loads(raw.decode("utf-8"))
    exact_keys(config, ("general",), "translation config")
    general = config["general"]
    required = {"input", "output", "patch_syscalls", "patch_cop0", "patch_cache", "stubs", "skip"}
    optional = {"single_file_output", "low_memory_mode", "output_worker_threads", "output_worker_thread"}
    require(isinstance(general, dict) and required <= general.keys() <= required | optional,
            "config contains unknown/unsafe/missing keys")
    for key in ("patch_syscalls", "patch_cop0", "patch_cache"):
        require(general[key] is False, f"{key} not explicitly disabled")
    require(general["stubs"] == [] and general["skip"] == [], "config contains stubs/skips")
    for key in ("single_file_output", "low_memory_mode"):
        if key in general:
            require(type(general[key]) is bool, f"invalid config {key}")
    for key in ("output_worker_threads", "output_worker_thread"):
        if key in general:
            require(type(general[key]) is int and 0 <= general[key] <= 64, f"invalid config {key}")
    for key in ("input", "output"):
        require(isinstance(general[key], str) and general[key], "invalid config path")
    def config_path(value):
        p = Path(value)
        if not p.is_absolute():
            p = workdir / p # recorded translator working dir, bundle root
        return plain(p)
    require(config_path(general["input"]) == elf, "config input not exact hashed ELF")
    require(config_path(general["output"]) == registration.parent, "config output not exact registration directory")


def check_translation(log, result):
    exact_keys(result, ("exit_code", "skipped", "unsupported", "patched", "stubbed",
                        "decode_failures", "represented_instructions"), "translation")
    for key in result:
        require(type(result[key]) is int and result[key] == (9 if key == "represented_instructions" else 0),
                f"translation {key} not exact expected")
    text = log.decode("utf-8", "strict")
    # Read genuine reporter counters, not just a supplied success flag. Exactly
    # one summary is expected; concatenating a prior failing run is rejected.
    require(text.count("========== PS2Recomp report ==========") == 1,
            "missing or duplicate upstream reporter summary")
    patterns = (
        (r"^Functions processed: ([0-9]+), recompiled: ([0-9]+), stubs: 0, skipped: 0, decode failures: 0\s*$", (2, 2)),
        (r"^Generated functions: ([0-9]+)\s*$", None),
        (r"^Additional entrypoints: 6\s*$", ()),
        # The exact pinned static analysis conservatively promotes six resume
        # entries twice for JR r16. Distinct from runtime fallback execution.
        (r"^Indirect fallback promotions: 2 \(12 fallback entries\)\s*$", ()),
        (r"^Unhandled instructions: 0\s*$", ()),
        (r"^Correctness-critical guest fallbacks: 0, failures: 0\s*$", ()),
        (r"^Warnings: ([0-9]+), errors: 0\s*$", None),
    )
    for pattern, expected in patterns:
        rows = re.findall(pattern, text, re.M)
        require(len(rows) == 1, "invalid/ambiguous upstream summary counters")
        if expected == (2, 2):
            require(tuple(map(int, rows[0])) == expected, "unexpected processed/recompiled count")
        if pattern.startswith("^Generated"):
            require(2 <= int(rows[0]) <= 16, "generated count not consistent with A06")


def check_generated(functions, elf_symbols, registration, code):
    require(isinstance(functions, list) and len(functions) == 2, "two declared generated functions required")
    found = {}
    reg = registration.decode("utf-8", "strict")
    cpp = [v.decode("utf-8", "strict") for v in code]
    # The independent local fixture translator emits these distinctive tokens;
    # rejecting them is a negative check, not a provenance attestation.
    local_markers = ("synthetic-aot-v1", "aot_suite.cpp", "run_fixture_", "ps2kit::aot",
                     "Generic synthetic AOT runner - compiled into generated suite")
    combined = "\n".join(cpp)
    require(not any(marker.lower() in combined.lower() for marker in local_markers),
            "generated source appears to be local fixture translator output")
    # Pinned upstream emits instruction comments for each decoded instruction,
    # including delay slots in control_flow_emitter. Check address AND raw
    # instruction, not merely a summary count or a generated file name.
    actual_words = {(int(addr,16),int(word,16)) for addr,word in
                    re.findall(r"(?m)^\s*//\s*0x([0-9a-fA-F]+):\s*0x([0-9a-fA-F]+)\b", combined)}
    expected_words = {(ENTRY+4*i,w) for i,w in enumerate(WORDS)}
    # Exact observed upstream hasRealDelaySlot() deliberately elides a NOP.
    # Permit ONLY this known zero word's absent comment with explicit resume
    # label, PC check and fallthrough into the original next instruction.
    omitted_nop = (ENTRY+20, 0)
    if actual_words == expected_words-{omitted_nop}:
        require(re.search(r"(?m)^label_100014:\s*$", combined) and
                re.search(r"if\s*\(ctx->pc\s*==\s*0x100014u\)\s*\{\s*ctx->pc\s*=\s*0x100018u;\s*goto\s+label_fallthrough_0x100010;", combined),
                "elided NOP has no exact original-PC resume/fallthrough path")
    else:
        require(actual_words == expected_words,
                "generated instruction-comment coverage differs from literal nine words")
    bases = re.findall(r"g_ps2RecompiledFunctionTableBase\s*=\s*0x([0-9a-fA-F]+)u\s*;", reg)
    require(len(bases) == 1 and int(bases[0], 16) == ENTRY,
            "missing/incorrect upstream function-table base")
    entries = re.findall(r"g_ps2RecompiledFunctionTable\[(\d+)\]\s*=\s*(\w+)\s*;\s*//\s*0x([0-9a-fA-F]+)\b", reg)
    registration_by_addr = {}
    for slot, symbol, address in entries:
        addr = int(address,16)
        require(addr == ENTRY+4*int(slot) and addr not in registration_by_addr and
                ENTRY <= addr <= LEAF+8, "function-table slot/address inconsistent")
        registration_by_addr[addr] = symbol
    for obj in functions:
        exact_keys(obj, ("address", "size", "symbol"), "function")
        addr, size, symbol = get_u(obj["address"], 32), get_u(obj["size"], 32), obj["symbol"]
        require((addr, size) in ((ENTRY,24),(LEAF,12)) and addr not in found and
                isinstance(symbol, str) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,127}", symbol),
                "wrong/duplicate generated function identity")
        require(registration_by_addr.get(addr) == symbol,
                "missing generated registration")
        definition = rf"\bvoid\s+{re.escape(symbol)}\s*\(\s*uint8_t\s*\*\s*rdram\s*,\s*R5900Context\s*\*\s*ctx\s*,\s*PS2Runtime\s*\*\s*runtime\s*\)\s*\{{"
        require(sum(len(re.findall(definition, source, re.S)) for source in cpp) == 1,
                "missing/duplicate generated upstream C++ function body")
        found[addr] = symbol
    require(set(found) == set(elf_symbols) and len(set(found.values())) == 2,
            "generated function list disagrees with actual synthetic ELF")
    return found


def check_functions(functions, elf_symbols, registration, code, native_symbols):
    found = check_generated(functions, elf_symbols, registration, code)
    nm = native_symbols.decode("utf-8", "strict")
    for symbol in found.values():
        # llvm-nm --demangle native text symbol, not an undefined declaration.
        require(re.search(rf"(?m)^[0-9A-Fa-f]+\s+[Tt]\s+(?:[\w:]+::)?{re.escape(symbol)}(?:\(|\s*$)", nm),
                "missing generated native text symbol")


def check_run(raw):
    obj = strict_json(raw, "run")
    exact_keys(obj, ("initial_regs", "final_regs", "initial_data_hex", "final_data_hex",
                     "trace", "final_pc", "completion_count", "unresolved_count", "stub_count",
                     "fallback_count", "interpreter_count", "exit_code"), "run")
    for key, expected in (("initial_regs", INITIAL), ("final_regs", FINAL)):
        require(isinstance(obj[key], list) and len(obj[key]) == 32, f"{key}: expected all 32 low lanes")
        actual = tuple(get_u(value) for value in obj[key])
        require(actual == expected, f"{key}: literal A06 register mismatch")
    for key in ("initial_data_hex", "final_data_hex"):
        require(obj[key] == ZERO_DATA.hex(), f"{key}: 4KiB data changed or invalid")
    require(isinstance(obj["trace"], list) and tuple(get_u(x, 32) for x in obj["trace"]) == (ENTRY, LEAF, EXIT),
            "incorrect entry/leaf/exit boundary trace")
    require(get_u(obj["final_pc"], 32) == EXIT, "final PC is not the exit sentinel")
    for key in ("completion_count", "unresolved_count", "stub_count", "fallback_count", "interpreter_count", "exit_code"):
        require(type(obj[key]) is int and obj[key] == (1 if key == "completion_count" else 0),
                f"run {key} violates completion/fallback gate")
    return obj


def verify(bundle, source_root):
    bundle = plain(bundle)
    obj = strict_json(bounded(bundle, MAX_BUNDLE), "bundle")
    exact_keys(obj, ("schema", "upstream_commit", "artifacts", "functions", "translation"), "bundle")
    require(obj["schema"] == SCHEMA and obj["upstream_commit"] == PIN, "wrong evidence schema/upstream commit")
    read_source_anchors(source_root)
    artifacts = obj["artifacts"]
    exact_keys(artifacts, ("elf","translator","config","translation_log","registration","host_executable",
                           "native_symbols","generated_sources","run_reports"), "artifacts")
    loader = Artifacts(bundle.parent)
    elfpath, elf = loader.get(artifacts["elf"], "elf", MAX_TEXT)
    elf_symbols = check_elf(elf)
    _, translator = loader.get(artifacts["translator"], "translator")
    check_pe(translator, "translator")
    config_path, config = loader.get(artifacts["config"], "config", MAX_BUNDLE)
    _, log = loader.get(artifacts["translation_log"], "translation log", MAX_TEXT)
    regpath, registration = loader.get(artifacts["registration"], "registration", MAX_TEXT)
    require(regpath.name == "register_functions.cpp", "not upstream registration filename")
    check_config(config, config_path, elfpath, regpath, bundle.parent)
    check_translation(log, obj["translation"])
    _, executable = loader.get(artifacts["host_executable"], "host executable")
    check_pe(executable, "host executable")
    require(sha(translator) != sha(executable), "translator and host executable identical")
    _, nm = loader.get(artifacts["native_symbols"], "native symbols", MAX_TEXT)
    sources = artifacts["generated_sources"]
    require(isinstance(sources, list) and 1 <= len(sources) <= 16, "bad generated source inventory")
    code = []
    for item in sources:
        path, contents = loader.get(item, "generated source", MAX_TEXT)
        require(path.suffix == ".cpp" and path.parent.is_relative_to(regpath.parent),
                "generated source is outside translator output")
        code.append(contents)
    check_functions(obj["functions"], elf_symbols, registration, code, nm)
    reports = artifacts["run_reports"]
    require(isinstance(reports, list) and len(reports) == 2, "two independent retained runs required")
    for item in reports:
        _, raw = loader.get(item, "run report", MAX_REPORT)
        check_run(raw)
    return {"status": "CONSISTENT_HOST_EVIDENCE", "upstream_commit": PIN, "fixture": "A06_jal_link",
            "bundle_sha256": sha(bounded(bundle, MAX_BUNDLE)), "host_executable_sha256": sha(executable),
            "elf_sha256": sha(elf), "source_anchors": len(ANCHORS), "runs_checked": 2,
            "native_execution_by_checker": "NOT_RUN", "arm64_execution": "NOT_RUN",
            "title_compatibility": "NOT_TESTED"}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("bundle", type=Path)
    p.add_argument("--source-root", required=True, type=Path)
    args = p.parse_args(argv)
    try:
        result = verify(args.bundle, args.source_root)
    except (EvidenceError, OSError, UnicodeError, ValueError, struct.error) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
