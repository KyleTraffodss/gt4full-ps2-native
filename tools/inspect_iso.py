"""Read-only ISO9660 system metadata inspector, 2048-byte sectors."""
import argparse
import hashlib
import json
import re
import struct
from pathlib import Path

SECTOR = 2048
MAX_DIRECTORY = 16 * 1024 * 1024
MAX_CONFIG = 64 * 1024


def extent(record):
    if len(record) < 34 or record[0] != len(record):
        raise ValueError("Malformed ISO directory record")
    block, length = struct.unpack_from("<I", record, 2)[0], struct.unpack_from("<I", record, 10)[0]
    name_length = record[32]
    if 33 + name_length > len(record):
        raise ValueError("Malformed ISO filename")
    return block, length, record[25], record[33:33 + name_length]


def read_at(f, size, offset, length, limit):
    if length > limit or offset < 0 or offset + length > size:
        raise ValueError("ISO extent outside file or exceeding inspection limit")
    f.seek(offset)
    data = f.read(length)
    if len(data) != length:
        raise ValueError("Truncated ISO")
    return data


def inspect(path, with_hash=False):
    path = Path(path)
    with path.open("rb") as f:
        size = path.stat().st_size
        for index in range(16, 64):
            pvd = read_at(f, size, index * SECTOR, SECTOR, SECTOR)
            if pvd[1:6] != b"CD001" or pvd[6] != 1:
                raise ValueError("Unsupported ISO9660 descriptor")
            if pvd[0] == 1:
                break
            if pvd[0] == 255:
                raise ValueError("No primary volume descriptor")
        else:
            raise ValueError("No primary volume descriptor within inspection limit")
        if struct.unpack_from("<H", pvd, 128)[0] != SECTOR:
            raise ValueError("Only 2048-byte logical blocks supported")
        volume = pvd[40:72].decode("ascii", "replace").strip()
        root = pvd[156:156 + pvd[156]]
        block, length, flags, _ = extent(root)
        if not flags & 2:
            raise ValueError("Invalid root directory")
        directory = read_at(f, size, block * SECTOR, length, MAX_DIRECTORY)
        pos = 0
        while pos < len(directory):
            record_len = directory[pos]
            if record_len == 0:
                pos = ((pos // SECTOR) + 1) * SECTOR
                continue
            if pos + record_len > len(directory) or pos % SECTOR + record_len > SECTOR:
                raise ValueError("Truncated directory record")
            b, n, flag, name = extent(directory[pos:pos + record_len])
            pos += record_len
            if name.upper().split(b";")[0] == b"SYSTEM.CNF" and not flag & 2:
                if flag & 128:
                    raise ValueError("Multi-extent SYSTEM.CNF unsupported")
                raw = read_at(f, size, b * SECTOR, n, MAX_CONFIG)
                break
        else:
            raise ValueError("SYSTEM.CNF not found in root")
        config = raw.decode("ascii", "replace").replace("\r", "")
        match = re.search(r"(?im)^\s*BOOT2\s*=\s*([^\n]+)", config)
        boot = match.group(1).strip() if match else None
        serial_match = re.search(r"(?i)\b([A-Z]{4})[_-](\d{3})\.(\d{2})\b", boot or "")
        serial = (serial_match.group(1).upper() + "-" + serial_match.group(2) + serial_match.group(3)) if serial_match else None
        out = {"size_bytes": size, "volume_id": volume, "boot2": boot, "serial": serial}
        if with_hash:
            f.seek(0)
            digest = hashlib.sha256()
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                digest.update(chunk)
            out["sha256"] = digest.hexdigest()
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iso", required=True, type=Path)
    parser.add_argument("--sha256", action="store_true")
    args = parser.parse_args()
    try:
        print(json.dumps(inspect(args.iso, args.sha256), indent=2))
    except (OSError, ValueError) as exc:
        parser.exit(2, f"ISO inspection failed: {exc}\n")
