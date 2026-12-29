"""Restricted EMS/PSU flat-save codec from public-domain mymc layout evidence.

No game-specific payload interpretation. See docs/W3_PSU.md for scope.
"""
from dataclasses import dataclass
import re
import struct

RECORD = 512
CLUSTER = 1024
MAX_PAYLOAD = 8 * 1024 * 1024
MAX_ENTRIES = 1024
MAX_CONTAINER = MAX_PAYLOAD + MAX_ENTRIES * (RECORD + CLUSTER - 1) + 3 * RECORD
FORMAT = "psu-flat-v1"
EXISTS, FILE, DIRECTORY = 0x8000, 0x10, 0x20
TYPE_MASK = EXISTS | FILE | DIRECTORY
ALLOWED_FLAGS = TYPE_MASK | 0x0007 | 0x0400
DIR_MODE = EXISTS | DIRECTORY | 0x0407
FILE_MODE = EXISTS | FILE | 0x0407
# Fixed valid JST timestamp 2020-01-01 00:00:00; deterministic normalized export.
TIMESTAMP = bytes((0, 0, 0, 0, 1, 1, 0xE4, 0x07))
RESERVED = {"CON", "PRN", "AUX", "NUL"} | {f"{p}{i}" for p in ("COM", "LPT") for i in range(1, 10)}


class PsuError(ValueError):
    def __init__(self, code, detail):
        super().__init__(detail)
        self.code = code


def require(ok, code, detail):
    if not ok:
        raise PsuError(code, detail)


def valid_name(name):
    require(isinstance(name, str) and 1 <= len(name) <= 32 and name.isascii(), "UNSAFE_NAME", "Invalid PSU name length/encoding")
    require(all(32 <= ord(c) < 127 and c not in '/\\:<>\"|?*' for c in name)
            and name not in (".", "..") and not name.endswith((".", " "))
            and name.split(".", 1)[0].upper() not in RESERVED
            and name.casefold() != "save-manifest.json", "UNSAFE_NAME", "Unsafe PSU name")
    return name.casefold()


def game_id_from_root(name):
    """Recognize explicit synthetic ID and narrowly documented NTSC-U serial prefix.

    Name is association metadata, not authentication of private game contents.
    """
    valid_name(name)
    if name == "TEST-00001":
        return name
    match = re.fullmatch(r"BA(SCUS|SLUS)-([0-9]{5})(?:[A-Z0-9_-]*)", name)
    if match:
        return f"{match[1]}-{match[2]}"
    # Unknown regional naming conventions deliberately fail closed.
    raise PsuError("REGION_UNKNOWN", "Unrecognized PSU save root ID; no region inferred")


def candidate(prefix):
    # No magic: test directory flags and minimum count only as a *candidate*.
    # A full parse is obligatory before accepting a file.
    if len(prefix) < RECORD:
        return False
    mode, length = struct.unpack_from("<HxxI", prefix)
    return mode & TYPE_MASK == EXISTS | DIRECTORY and length >= 2


@dataclass(frozen=True)
class Record:
    mode: int
    length: int
    name: str


def _entry(raw, kind, dot=None):
    require(len(raw) == RECORD, "CORRUPT", "Truncated PSU directory record")
    mode, length = struct.unpack_from("<HxxI", raw)
    require(mode & TYPE_MASK == EXISTS | kind, "CORRUPT", "Unexpected PSU entry type or unavailable entry")
    require(mode & ~ALLOWED_FLAGS == 0, "UNSUPPORTED", "Unsupported PS2 entry mode flags")
    field = raw[0x40:0x60]
    before, sep, after = field.partition(b"\0")
    require(not sep or not any(after), "CORRUPT", "Nonzero padding after PSU name terminator")
    require(not any(raw[0x60:]), "UNSUPPORTED", "Extended PSU name/entry area not supported")
    require(not any(raw[0x24:0x40]), "UNSUPPORTED", "Nonzero reserved entry bytes not supported")
    try:
        name = before.decode("ascii")
    except UnicodeDecodeError as exc:
        raise PsuError("UNSAFE_NAME", "Unsupported PSU name encoding") from exc
    if dot is not None:
        require(name == dot and length == 0, "CORRUPT", "Invalid PSU dot record")
    else:
        valid_name(name)
    return Record(mode, length, name)


@dataclass(frozen=True)
class Psu:
    root: str
    game_id: str
    payload: dict[str, bytes]


def parse(data: bytes, expected_id=None):
    require(isinstance(data, bytes), "CORRUPT", "PSU input must be immutable bytes")
    require(len(data) <= MAX_CONTAINER, "OVERSIZE", "PSU container exceeds configured limit")
    require(candidate(data), "UNSUPPORTED", "No supported PSU structural header")
    root = _entry(data[:RECORD], DIRECTORY)
    game_id = game_id_from_root(root.name)
    if expected_id is not None:
        require(isinstance(expected_id, str) and re.fullmatch(r"[A-Z]{4}-[0-9]{5}", expected_id),
                "INVALID_ID", "Invalid expected game ID")
        require(game_id == expected_id, "REGION_MISMATCH", "PSU root ID differs from expected ID")
    count = root.length - 2
    require(count <= MAX_ENTRIES, "OVERSIZE", "PSU entry count exceeds configured limit")
    _entry(data[RECORD:2 * RECORD], DIRECTORY, ".")
    _entry(data[2 * RECORD:3 * RECORD], DIRECTORY, "..")
    offset = 3 * RECORD
    total = 0
    names = set()
    files = {}
    for _ in range(count):
        item = _entry(data[offset:offset + RECORD], FILE)
        key = valid_name(item.name)
        require(key not in names, "DUPLICATE_NAME", "Duplicate/case colliding PSU file")
        names.add(key)
        offset += RECORD
        total += item.length
        require(total <= MAX_PAYLOAD, "OVERSIZE", "PSU payload exceeds configured limit")
        end = offset + item.length
        padded = offset + ((item.length + CLUSTER - 1) // CLUSTER) * CLUSTER
        require(padded <= len(data), "CORRUPT", "Truncated PSU file payload or padding")
        require(not any(data[end:padded]), "UNSUPPORTED", "Nonzero PSU payload padding not supported")
        files[item.name] = data[offset:end]
        offset = padded
    require(offset == len(data), "CORRUPT", "Trailing bytes after PSU entries")
    return Psu(root.name, game_id, files)


def make_record(mode, length, name):
    raw = bytearray(RECORD)
    struct.pack_into("<HxxI", raw, 0, mode, length)
    raw[0x08:0x10] = TIMESTAMP
    raw[0x18:0x20] = TIMESTAMP
    encoded = name.encode("ascii")
    raw[0x40:0x40 + len(encoded)] = encoded
    return bytes(raw)


def encode(root, payload, expected_id):
    game_id = game_id_from_root(root)
    require(expected_id == game_id, "REGION_MISMATCH", "Requested PSU root differs from slot game ID")
    require(isinstance(payload, dict) and len(payload) <= MAX_ENTRIES, "OVERSIZE", "Invalid or oversized PSU payload map")
    names = set()
    total = 0
    for name, data in payload.items():
        key = valid_name(name)
        require(key not in names, "DUPLICATE_NAME", "Duplicate/case colliding PSU file")
        names.add(key)
        require(isinstance(data, bytes), "CORRUPT", "PSU payload entries must be bytes")
        total += len(data)
        require(total <= MAX_PAYLOAD, "OVERSIZE", "PSU payload exceeds configured limit")
    chunks = [make_record(DIR_MODE, len(payload) + 2, root),
              make_record(DIR_MODE, 0, "."), make_record(DIR_MODE, 0, "..")]
    for name in sorted(payload):
        data = payload[name]
        chunks.extend((make_record(FILE_MODE, len(data), name), data, b"\0" * ((-len(data)) % CLUSTER)))
    raw = b"".join(chunks)
    return raw
