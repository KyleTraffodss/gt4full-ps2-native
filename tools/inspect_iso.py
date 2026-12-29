"""Read-only bounded ISO9660 boot metadata and optional UDF bridge probe."""
import argparse
import binascii
import hashlib
import json
import os
import re
import struct
from pathlib import Path

SECTOR = 2048
MAX_DIRECTORY = 16 * 1024 * 1024
MAX_CONFIG = 64 * 1024
MAX_DEPTH = 16
MAX_RECORDS = 65536
MAX_PHDR = 128
MAX_METADATA_BYTES = 64 * 1024 * 1024
MAX_VRS_SECTORS = 15
UDF_ANCHOR_ID = 2
UDF_ANCHOR_BYTES = 512


def both(raw, off, n):
    if off + 2*n > len(raw):
        raise ValueError("Truncated ISO both-endian field")
    little = int.from_bytes(raw[off:off+n], "little")
    if little != int.from_bytes(raw[off+n:off+2*n], "big"):
        raise ValueError("ISO both-endian values disagree")
    return little


def extent(record):
    if len(record) < 34 or record[0] != len(record):
        raise ValueError("Malformed ISO directory record")
    block, length = both(record, 2, 4), both(record, 10, 4)
    name_length = record[32]
    if not name_length or 33 + name_length + (name_length % 2 == 0) > len(record):
        raise ValueError("Malformed ISO filename")
    if record[1] or record[26] or record[27] or record[25] & 128:
        raise ValueError("Extended attributes, interleaved or multi-extent files unsupported")
    if both(record, 28, 2) != 1:
        raise ValueError("Multi-volume directory unsupported")
    return block, length, record[25], record[33:33+name_length]


def read_at(f, size, offset, length, limit):
    if length > limit or length < 0 or offset < 0 or offset + length > size:
        raise ValueError("ISO extent outside file or exceeding inspection limit")
    f.seek(offset)
    data = f.read(length)
    if len(data) != length:
        raise ValueError("Truncated ISO")
    return data


def interval(record, size):
    block, length = record[:2]
    start = block * SECTOR
    end = start + length
    if length and (start < 16 * SECTOR or end > size):
        raise ValueError("ISO extent outside declared volume")
    return start, end


def disjoint(a, b):
    return a[0] == a[1] or b[0] == b[1] or a[1] <= b[0] or b[1] <= a[0]


def directory(f, size, directory_record, descriptor_span):
    b, n, flag, _ = directory_record
    if not flag & 2 or n == 0 or not disjoint(interval(directory_record,size), descriptor_span):
        raise ValueError("Invalid or overlapping directory extent")
    data = read_at(f, size, b*SECTOR, n, MAX_DIRECTORY)
    out = []
    pos = 0
    while pos < len(data):
        length = data[pos]
        if length == 0:
            end = min(len(data), ((pos//SECTOR)+1)*SECTOR)
            if any(data[pos:end]):
                raise ValueError("Nonzero ISO directory padding")
            pos = end
            continue
        if pos + length > len(data) or pos%SECTOR+length > SECTOR:
            raise ValueError("Truncated directory record")
        r = extent(data[pos:pos+length])
        pos += length
        if r[3] in (b"\0",b"\1"):
            if not r[2]&2:
                raise ValueError("Invalid dot directory record")
            rg = interval(r,size)
            if not r[1] or not disjoint(rg, descriptor_span):
                raise ValueError("Invalid dot directory extent")
            if r[3] == b"\0" and rg != interval(directory_record,size):
                raise ValueError("Dot directory extent differs from containing directory")
            continue
        rg = interval(r,size)
        if not disjoint(rg, descriptor_span) or not disjoint(rg, interval(directory_record,size)):
            raise ValueError("ISO directory entry overlaps metadata")
        if len(out) >= MAX_RECORDS:
            raise ValueError("ISO directory record count exceeds limit")
        try:
            name=r[3].decode("ascii")
        except UnicodeDecodeError as e:
            raise ValueError("Non-ASCII primary ISO filename unsupported") from e
        if not re.fullmatch(r"[A-Za-z0-9_.-]+(?:;[1-9][0-9]{0,4})?",name):
            raise ValueError("Malformed or unsupported ISO filename")
        if name.split(";")[0] in (".",".."):
            raise ValueError("Unsafe directory entry")
        out.append(r)
    spans=sorted(interval(r,size) for r in out if r[1])
    for a,b in zip(spans,spans[1:]):
        if not disjoint(a,b):
            raise ValueError("Overlapping directory entry extents unsupported")
    return out


def choose(entries, component):
    # Resolve exact version if given; unversioned names must be unique.
    key=component.upper().encode("ascii")
    matches=[r for r in entries if r[3].upper()==key or
             (b";" not in key and r[3].upper().split(b";")[0]==key)]
    if len(matches)!=1:
        raise ValueError("ISO path missing or ambiguously versioned: "+component)
    return matches[0]


def boot_components(config):
    matches=re.findall(r"(?im)^\s*BOOT2\s*=\s*([^\n]+)",config)
    if len(matches)!=1:
        raise ValueError("Missing or duplicate BOOT2")
    boot=matches[0].strip()
    match=re.fullmatch(r"cdrom0:[\\/](.+)",boot,re.IGNORECASE)
    if not match:
        raise ValueError("BOOT2 must be an absolute cdrom0 path")
    components=re.split(r"[\\/]",match[1])
    if not 1<=len(components)<=MAX_DEPTH or any(
        not re.fullmatch(r"[A-Za-z0-9_.-]+(?:;[1-9][0-9]{0,4})?",s)
        or s.split(";")[0] in (".","..") for s in components):
        raise ValueError("Unsafe or unsupported BOOT2 component")
    return boot,components


def elf_metadata(f,size,entry):
    start,end=interval(entry,size)
    length=end-start
    if length<52:
        raise ValueError("Truncated boot ELF header")
    h=read_at(f,size,start,52,52)
    if h[:7]!=b"\x7fELF\x01\x01\x01":
        raise ValueError("Boot file is not ELF32 little-endian")
    typ,machine,version,pc,phoff,shoff,flags,ehsz,phsz,phnum,shsz,shnum,shstr=struct.unpack_from("<HHIIIIIHHHHHH",h,16)
    if typ!=2 or machine!=8 or version!=1 or ehsz!=52 or pc%4:
        raise ValueError("Unsupported boot ELF type, machine, version or entry")
    if phsz!=32 or not 1<=phnum<=MAX_PHDR or phoff<52 or phoff+phsz*phnum>length:
        raise ValueError("Malformed boot ELF program header table")
    if shoff or shnum or shstr:
        if shsz!=40 or shnum<1 or shoff<52 or shoff+shsz*shnum>length or shstr>=shnum:
            raise ValueError("Unsupported/malformed ELF section table")
        if not disjoint((shoff,shoff+shsz*shnum),(phoff,phoff+phsz*phnum)):
            raise ValueError("Overlapping ELF header tables")
    table=read_at(f,size,start+phoff,phnum*phsz,MAX_PHDR*32)
    loads=[]
    for i in range(phnum):
        ptype,off,va,pa,filesz,memsz,pflags,align=struct.unpack_from("<IIIIIIII",table,i*32)
        if off+filesz>length:
            raise ValueError("ELF segment outside boot file")
        if ptype!=1:
            continue
        if memsz<filesz or va+memsz>2**32 or (align>1 and (align&(align-1) or va%align!=off%align)):
            raise ValueError("Malformed ELF PT_LOAD size/alignment")
        candidate={"file_offset":off,"virtual_address":va,"physical_address":pa,"file_size":filesz,"memory_size":memsz,"flags":pflags,"alignment":align}
        for a in loads:
            if not disjoint((va,va+memsz),(a["virtual_address"],a["virtual_address"]+a["memory_size"])) or not disjoint((off,off+filesz),(a["file_offset"],a["file_offset"]+a["file_size"])):
                raise ValueError("Overlapping ELF PT_LOAD unsupported")
        loads.append(candidate)
    if not any(a["flags"]&1 and a["virtual_address"]<=pc<a["virtual_address"]+a["file_size"] for a in loads):
        raise ValueError("ELF entry not in file-backed executable PT_LOAD")
    return {"class":"ELF32","endianness":"little","machine":machine,"type":typ,"entry":pc,"flags":flags,"program_header_count":phnum,"load_segments":loads}


class BoundedMetadataReader:
    """Limit aggregate reads as well as individual extents; never fetch a whole image."""
    def __init__(self, stream, size):
        self.stream, self.size = stream, size
        self.position = self.bytes_read = 0

    def seek(self, offset):
        if not 0 <= offset <= self.size:
            raise ValueError("Metadata seek outside image")
        self.stream.seek(offset)
        self.position = offset

    def read(self, length):
        if length < 0 or self.position + length > self.size:
            raise ValueError("Metadata read outside image")
        if self.bytes_read + length > MAX_METADATA_BYTES:
            raise ValueError("Aggregate metadata inspection budget exceeded")
        data = self.stream.read(length)
        self.bytes_read += len(data)
        self.position += len(data)
        return data


def udf_identifier(raw):
    value = raw[1:6]
    return value in (b"BEA01", b"TEA01") or re.fullmatch(rb"NSR[0-9]{2}", value) is not None


def udf_anchor(raw, lba, sector_count):
    """Validate the fixed 512-byte AVDP, not the referenced descriptor sequences."""
    result = {"lba": lba, "status": "absent"}
    if int.from_bytes(raw[:2], "little") != UDF_ANCHOR_ID:
        return result
    try:
        tag_id, version, checksum, reserved, serial, crc, crc_len, location = struct.unpack_from(
            "<HHBBHHHI", raw)
        if tag_id != UDF_ANCHOR_ID or version not in (2, 3) or reserved:
            raise ValueError("Unsupported or malformed UDF anchor tag")
        if checksum != (sum(raw[:4]) + sum(raw[5:16])) % 256:
            raise ValueError("UDF anchor tag checksum mismatch")
        if location != lba:
            raise ValueError("UDF anchor tag location mismatch")
        # Fixed structure, exact body CRC; never trust length to request bytes.
        if crc_len != UDF_ANCHOR_BYTES - 16:
            raise ValueError("UDF anchor descriptor CRC length mismatch")
        if binascii.crc_hqx(raw[16:UDF_ANCHOR_BYTES], 0) != crc:
            raise ValueError("UDF anchor descriptor CRC mismatch")
        if any(raw[32:UDF_ANCHOR_BYTES]):
            raise ValueError("UDF anchor reserved bytes are nonzero")
        extents = []
        for offset in (16,24):
            length, start = struct.unpack_from("<II",raw,offset)
            # DVD bridge profile requires each sequence to cover >=16 sectors.
            if length < 16*SECTOR or length % SECTOR or start < 16:
                raise ValueError("Invalid UDF descriptor sequence extent size/location")
            end = start + length//SECTOR
            if end > sector_count or start <= lba < end:
                raise ValueError("UDF descriptor sequence extent outside image or overlapping anchor")
            extents.append((start,end,length))
        if not disjoint(extents[0][:2],extents[1][:2]):
            raise ValueError("UDF main and reserve descriptor sequences overlap")
        result.update(status="valid", descriptor_version=version, tag_serial=serial,
                      main_extent={"lba":extents[0][0],"length_bytes":extents[0][2]},
                      reserve_extent={"lba":extents[1][0],"length_bytes":extents[1][2]})
    except ValueError as exc:
        result.update(status="invalid",error=str(exc))
    return result


def probe_udf_metadata(f, size, terminator_lba):
    """Bounded DVD bridge recognition and canonical anchor scan, not a UDF mount."""
    count=size//SECTOR
    details=[]
    headers={}
    for lba in range(terminator_lba+1,min(terminator_lba+1+MAX_VRS_SECTORS,count)):
        raw=read_at(f,size,lba*SECTOR,7,7)
        headers[lba]=raw
        if udf_identifier(raw):
            descriptor=read_at(f,size,lba*SECTOR,SECTOR,SECTOR)
            # The ECMA-167 structures in this recognition subset have a 7-byte
            # type/identifier/version prefix. Their reserved payload is zero.
            details.append({"lba":lba,"id":raw[1:6].decode("ascii"),
                            "header_valid":raw[0]==0 and raw[6]==1,
                            "reserved_zero":not any(descriptor[7:])})
    ids=[x["id"] for x in details]
    recognized=False
    if (len(details)==3 and ids[0]=="BEA01" and ids[1] in ("NSR02","NSR03")
            and ids[2]=="TEA01"
            and all(x["header_valid"] and x["reserved_zero"] for x in details)
            and details[0]["lba"]==terminator_lba+1):
        # The bounded bridge profile also allows an intervening boot descriptor.
        recognized=all(headers[i][1:6]==b"BOOT2"
                       for a,b in zip(details,details[1:])
                       for i in range(a["lba"]+1,b["lba"]))
    candidates=sorted({n for n in (256,count-257,count-1) if 16<=n<count})
    anchors=[udf_anchor(read_at(f,size,lba*SECTOR,UDF_ANCHOR_BYTES,UDF_ANCHOR_BYTES),lba,count)
             for lba in candidates]
    valid=[a for a in anchors if a["status"]=="valid"]
    signatures=bool(details or any(a["status"]!="absent" for a in anchors))
    equivalent=(len(valid)>=2 and all(a["main_extent"]==valid[0]["main_extent"] and
              a["reserve_extent"]==valid[0]["reserve_extent"] for a in valid))
    return {"recognition":"recognized" if recognized else "incomplete" if details else "none",
            "recognition_ids":ids,"recognition_details":details,"anchors":anchors,
            "anchor_summary":{"valid_count":len(valid),
                              "matching_extent_pointers":equivalent,
                              "canonical_dvd_anchor_pair":equivalent and any(a["lba"]==256 for a in valid)},
            "filesystem_support":"unresolved" if signatures else "not_detected"}


def inspect_stream(stream, size, expected_serial=None, expected_region=None, *, primary_only=False):
    """Inspect a seek/read-only stream of known size; outputs metadata, never payload."""
    if not isinstance(size,int) or size<=0 or size%SECTOR:
        raise ValueError("Only complete 2048-byte logical-block image supported")
    f=BoundedMetadataReader(stream,size)
    pvd=None
    for index in range(16,64):
        d=read_at(f,size,index*SECTOR,SECTOR,SECTOR)
        if d[1:6] in (b"BEA01",b"NSR02",b"NSR03",b"TEA01"):
            raise ValueError("UDF descriptor unsupported")
        if d[1:6]!=b"CD001" or d[6]!=1:
            raise ValueError("Unsupported ISO9660 descriptor/session format")
        if d[0]==1:
            if pvd is not None:
                raise ValueError("Multiple primary volume descriptors unsupported")
            pvd=d
        elif d[0]==255:
            break
        elif d[0] not in (0,2,3):
            raise ValueError("Unknown volume descriptor")
    else:
        raise ValueError("No ISO descriptor terminator within inspection limit")
    if pvd is None:
        raise ValueError("No primary volume descriptor")
    # Only the explicitly requested mode may inspect a bounded primary subset.
    udf = probe_udf_metadata(f, size, index)
    if not primary_only and udf["filesystem_support"] != "not_detected":
        raise ValueError("Hybrid UDF descriptor unsupported")
    if both(pvd,128,2)!=SECTOR:
        raise ValueError("Only 2048-byte logical blocks supported")
    if both(pvd,120,2)!=1 or both(pvd,124,2)!=1:
        raise ValueError("Multi-volume/session unsupported")
    primary_size=both(pvd,80,4)*SECTOR
    if primary_size > size or primary_size < (index+1)*SECTOR or (not primary_only and primary_size!=size):
        raise ValueError("Declared ISO size differs from file; padded, layered or multisession layout unsupported")
    volume=pvd[40:72].decode("ascii","replace").strip()
    # Never let primary metadata be interpreted as a UDF recognition descriptor.
    # Exclude the bounded observed recognition span, not arbitrary trailing payload.
    metadata_end=max([index]+[r["lba"] for r in udf["recognition_details"]])+1
    descriptors=(16*SECTOR, min(primary_size,metadata_end*SECTOR))
    root=extent(pvd[156:156+pvd[156]])
    entries=directory(f,primary_size,root,descriptors)
    cnf=choose(entries,"SYSTEM.CNF")
    if cnf[2]&2:
        raise ValueError("SYSTEM.CNF unexpectedly a directory")
    config=read_at(f,primary_size,cnf[0]*SECTOR,cnf[1],MAX_CONFIG).decode("ascii").replace("\r","")
    boot,components=boot_components(config)
    occupied=[interval(root,primary_size),interval(cnf,primary_size)]
    for component in components[:-1]:
        next_dir=choose(entries,component)
        rg=interval(next_dir,primary_size)
        if any(not disjoint(rg,prior) for prior in occupied):
            raise ValueError("Cyclic or overlapping boot directory")
        occupied.append(rg)
        entries=directory(f,primary_size,next_dir,descriptors)
    target=choose(entries,components[-1])
    if target[2]&2 or any(not disjoint(interval(target,primary_size),prior) for prior in occupied):
        raise ValueError("BOOT2 target directory or overlapping extent")
    serial_match=re.fullmatch(r"([A-Z]{4})[_-](\d{3})\.(\d{2})(?:;[1-9][0-9]{0,4})?",components[-1],re.I)
    serial=(serial_match[1].upper()+"-"+serial_match[2]+serial_match[3]) if serial_match else None
    prefix=(serial or "")[:4]
    region={"SCUS":"USA","SLUS":"USA","SCES":"EUR","SLES":"EUR","SCPS":"JPN","SLPS":"JPN","SLPM":"JPN"}.get(prefix)
    out={"size_bytes":size,"volume_id":volume,"boot2":boot,"serial":serial,"region_inferred_from_serial":region,
         "serial_match":None if expected_serial is None else serial==expected_serial.upper(),
         "region_match":None if expected_region is None else region==expected_region.upper(),
         "boot_elf":elf_metadata(f,primary_size,target),
         "layout":("primary ISO9660 metadata only; full image layout, UDF filesystem and physical media layer/session unresolved"
                   if primary_only else "single ISO9660 logical volume; physical media layer/session unknown"),
         "image_size_bytes":size, "primary_volume_size_bytes":primary_size,
         "metadata_scope":"primary_iso9660_only" if primary_only else "single_iso9660",
         "udf":udf, "metadata_bytes_read":f.bytes_read}
    return out


def inspect(path, with_hash=False, expected_serial=None, expected_region=None, *, primary_only=False):
    path=Path(path)
    with path.open("rb") as f:
        initial=os.fstat(f.fileno())
        out=inspect_stream(f, initial.st_size, expected_serial, expected_region, primary_only=primary_only)
        if with_hash:
            f.seek(0)
            digest=hashlib.sha256()
            for chunk in iter(lambda:f.read(1024*1024),b""):
                digest.update(chunk)
            out["sha256"]=digest.hexdigest()
        final=os.fstat(f.fileno())
        if initial.st_size!=final.st_size or initial.st_mtime_ns!=final.st_mtime_ns:
            raise ValueError("ISO changed during inspection")
    return out


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iso",required=True,type=Path)
    parser.add_argument("--sha256",action="store_true")
    parser.add_argument("--primary-metadata-only",action="store_true",
                        help="explicitly limit ISO filesystem metadata to the primary declared volume and probe UDF descriptors; not full hybrid support")
    parser.add_argument("--expected-serial")
    parser.add_argument("--expected-region")
    args=parser.parse_args()
    try:
        result=inspect(args.iso,args.sha256,args.expected_serial,args.expected_region,primary_only=args.primary_metadata_only)
        print(json.dumps(result,indent=2))
        if result["serial_match"] is False or result["region_match"] is False:
            parser.exit(3,"ISO inspection completed but expected metadata mismatch\n")
    except (OSError,ValueError) as exc:
        parser.exit(2,f"ISO inspection failed: {exc}\n")
