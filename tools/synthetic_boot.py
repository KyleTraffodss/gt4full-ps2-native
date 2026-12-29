"""Small authored primary-volume fixture. Does not accept an external image."""
import struct

PROFILE = "synthetic-disc-v1"
TEXT = 0x00120000
ENTRY = TEXT + 8
DATA = 0x00200000
SECTOR = 2048
MAX_WORDS = 256


def enabled(obj):
    if "boot_profile" not in obj:
        return False
    if obj["boot_profile"] != PROFILE or "bridge_mode" in obj:
        raise ValueError("unknown or conflicting boot profile")
    return True


def executable(words, data):
    if not 3 <= len(words) <= MAX_WORDS or not 1 <= len(data) <= 1024:
        raise ValueError("unsupported boot fixture size")
    code = struct.pack("<%dI" % len(words), *words)
    header = struct.pack("<16sHHIIIIIHHHHHH", b"\x7fELF\x01\x01\x01", 2, 8, 1,
                         ENTRY, 52, 0, 0, 52, 32, 2, 0, 0, 0)
    rx = struct.pack("<8I", 1, 4096, TEXT, TEXT, len(code), len(code), 5, 4096)
    rw = struct.pack("<8I", 1, 8192, DATA, DATA, len(data), 4096, 6, 4096)
    return (header+rx+rw).ljust(4096,b"\0") + code.ljust(4096,b"\0") + data


def decode(raw):
    if not 8193 <= len(raw) <= 9216:
        raise ValueError("invalid boot ELF length")
    length = struct.unpack_from("<I", raw, 68)[0]
    if not 12 <= length <= MAX_WORDS*4 or length % 4:
        raise ValueError("invalid boot text size")
    words = list(struct.unpack_from("<%dI" % (length//4), raw, 4096))
    data = raw[8192:]
    if executable(words, data) != raw:
        raise ValueError("noncanonical boot ELF")
    return words, data


def _both(number, width):
    return number.to_bytes(width,"little") + number.to_bytes(width,"big")


def _record(name, block, length, flags=0):
    out = bytearray(33 + len(name) + (len(name)%2 == 0))
    out[0] = len(out)
    out[2:10] = _both(block,4)
    out[10:18] = _both(length,4)
    out[25] = flags
    out[28:32] = _both(1,2)
    out[32] = len(name)
    out[33:33+len(name)] = name
    return out


def image(elf):
    decode(elf)
    raw = bytearray(32*SECTOR)
    def put(block, offset, data):
        start = block*SECTOR + offset
        raw[start:start+len(data)] = data
    put(16,0,b"\x01CD001\x01")
    put(16,40,b"AOT_BOOT_TEST".ljust(32,b" "))
    put(16,80,_both(32,4))
    put(16,120,_both(1,2)+_both(1,2)+_both(SECTOR,2))
    root = _record(b"\0",20,SECTOR,2)
    put(16,156,root)
    put(17,0,b"\xffCD001\x01")
    cnf = b"BOOT2 = cdrom0:\\DEMO.ELF;1\r\n"
    put(20,0,root + _record(b"\1",20,SECTOR,2) +
        _record(b"SYSTEM.CNF;1",21,len(cnf)) +
        _record(b"SKIP.ELF;1",22,4) + _record(b"DEMO.ELF;1",24,len(elf)))
    put(21,0,cnf)
    put(22,0,b"SKIP")
    put(24,0,elf)
    return bytes(raw)
