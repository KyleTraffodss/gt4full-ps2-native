"""Small authored primary-volume fixture. Does not accept an external image."""
import struct

PROFILE = "synthetic-disc-v1"
MAPPED = "synthetic-disc-v2"
TEXT = 0x00120000
ENTRY = TEXT + 8
DATA = 0x00200000
SECTOR = 2048
MAX_WORDS = 256


def enabled(obj):
    if "boot_profile" not in obj:
        return False
    if obj["boot_profile"] not in (PROFILE,MAPPED) or "bridge_mode" in obj:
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


def mapped_executable(words, data, layout):
    """Build two RX spans, one constant span and one writable page."""
    keys={"text","entry","second","split","ro","rw","constants"}
    if type(layout) is not dict or set(layout)!=keys:
        raise ValueError("invalid boot layout")
    if any(type(layout[k]) is not int for k in keys-{"constants"}):
        raise ValueError("invalid numeric boot field")
    if type(layout["constants"]) is not str:
        raise ValueError("invalid boot constants")
    constants=bytes.fromhex(layout["constants"])
    split=layout["split"]
    if not 0<split<len(words)<=MAX_WORDS or not 0<len(constants)<=1024 or not 0<len(data)<=1024:
        raise ValueError("invalid mapped segment size")
    bases=[layout[key] for key in ("text","second","ro","rw")]
    if any(base%4096 or not 0x100000<=base<0x2000000 or base==0x300000 for base in bases):
        raise ValueError("invalid segment address")
    if len(set(bases))!=4:
        raise ValueError("overlapping load segments")
    code=struct.pack("<%dI"%len(words),*words)
    entry=layout["entry"]
    pieces=(code[:split*4],code[split*4:],constants,data)
    if entry%4 or not any(bases[i]<=entry<bases[i]+len(pieces[i]) for i in (0,1)):
        raise ValueError("entry outside executable segment")
    # Virtual address order differs from physical order. File extents use
    # 1 KiB alignment so the whole executable fits the small disc fixture.
    header=struct.pack("<16sHHIIIIIHHHHHH",b"\x7fELF\x01\x01\x01",2,8,1,
                       entry,52,0,0,52,32,4,0,0,0)
    out=bytearray(10240+len(data))
    out[:52]=header
    for index,i in enumerate(sorted(range(4),key=bases.__getitem__)):
        off=(4096,2048,7168,10240)[i]
        piece=pieces[i]
        struct.pack_into("<8I",out,52+32*index,1,off,bases[i],bases[i],
                         len(piece),4096 if i==3 else len(piece),(5,5,4,6)[i],1024)
        out[off:off+len(piece)]=piece
    return bytes(out)


def decode_mapped(raw):
    if not 10241<=len(raw)<=11264:
        raise ValueError("invalid mapped ELF length")
    segments={}
    for i in range(4):
        _,off,base,_,length,_,_,_=struct.unpack_from("<8I",raw,52+32*i)
        if off not in (4096,2048,7168,10240) or off in segments or not 1<=length<=1024:
            raise ValueError("invalid mapped ELF extent")
        segments[off]=(base,raw[off:off+length])
    first,second,ro,rw=(segments[k] for k in (4096,2048,7168,10240))
    payload=first[1]+second[1]
    if len(first[1])%4 or len(second[1])%4:
        raise ValueError("misaligned mapped code")
    words=list(struct.unpack("<%dI"%(len(payload)//4),payload))
    layout=dict(text=first[0],second=second[0],ro=ro[0],rw=rw[0],
                entry=struct.unpack_from("<I",raw,24)[0],split=len(first[1])//4,
                constants=ro[1].hex())
    if mapped_executable(words,rw[1],layout)!=raw:
        raise ValueError("noncanonical mapped ELF")
    return words,rw[1],layout


def image(elf, profile=PROFILE):
    if profile==MAPPED:
        decode_mapped(elf)
    elif profile==PROFILE:
        decode(elf)
    else:
        raise ValueError("unknown boot profile")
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
