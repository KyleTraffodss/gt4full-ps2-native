"""Read-only PS2 8 MiB raw card geometry and bounded allocation-index probe.

Original implementation. See docs/W9_MEMORY_CARD.md for source evidence and
scope. No save contents, FAT chains, ECC correction, recovery, or writes.
"""
import argparse
import json
import os
from pathlib import Path
import stat
import struct

MAGIC = b"Sony PS2 Memory Card Format "
VERSION = b"1.2.0.0".ljust(12, b"\0")
PAGE_BYTES = 512
SPARE_BYTES = 16
PAGES_PER_CLUSTER = 2
PAGES_PER_BLOCK = 16
CLUSTERS = 8192
PAGES = CLUSTERS * PAGES_PER_CLUSTER
BLOCKS = PAGES // PAGES_PER_BLOCK
CLUSTERS_PER_BLOCK = PAGES_PER_BLOCK // PAGES_PER_CLUSTER
CLUSTER_BYTES = PAGE_BYTES * PAGES_PER_CLUSTER
DATA_BYTES = PAGES * PAGE_BYTES
RAW_BYTES = PAGES * (PAGE_BYTES + SPARE_BYTES)
SUPERBLOCK_BYTES = 340
FAT_POINTERS = CLUSTERS // (CLUSTER_BYTES // 4)
METADATA_BUDGET = SUPERBLOCK_BYTES + CLUSTER_BYTES + PAGES_PER_BLOCK * PAGE_BYTES
UNUSED = (0, 0xFFFFFFFF)


class CardError(ValueError):
    def __init__(self, code, detail):
        super().__init__(detail)
        self.code = code


def require(condition, code, detail):
    if not condition:
        raise CardError(code, detail)


def _layout(size):
    require(type(size) is int and size in (DATA_BYTES, RAW_BYTES),
            "IMAGE_SIZE", "Only exact standard 8 MiB data-only or per-page spare layouts are supported")
    return ("data-only", PAGE_BYTES) if size == DATA_BYTES else ("page-spare16", PAGE_BYTES + SPARE_BYTES)


class _Reader:
    """Read only individual page data spans, with an explicit aggregate budget."""

    def __init__(self, stream, size):
        self.stream = stream
        self.size = size
        self.layout, self.stride = _layout(size)
        self.bytes_read = 0
        self.read_calls = 0

    def page(self, page, length=PAGE_BYTES):
        require(type(page) is int and 0 <= page < PAGES and
                type(length) is int and 1 <= length <= PAGE_BYTES,
                "READ_RANGE", "Page request outside fixed data geometry")
        offset = page * self.stride
        require(offset + length <= self.size and self.bytes_read + length <= METADATA_BUDGET,
                "READ_BUDGET", "Metadata read exceeds fixed capacity or budget")
        self.stream.seek(offset)
        data = self.stream.read(length)
        self.bytes_read += length
        self.read_calls += 1
        require(isinstance(data, bytes) and len(data) == length,
                "TRUNCATED", "Incomplete page-data metadata read")
        return data

    def cluster(self, index):
        require(0 <= index < CLUSTERS, "READ_RANGE", "Cluster outside fixed geometry")
        page = index * PAGES_PER_CLUSTER
        return self.page(page) + self.page(page + 1)


def inspect_stream(stream, size):
    """Inspect a trusted seekable binary read stream and externally known length.

    No access to directory records or save payloads. Even success means only
    supported metadata, not a validated filesystem or import-ready card.
    """
    reader = _Reader(stream, size)
    header = reader.page(0, SUPERBLOCK_BYTES)

    def u16(offset):
        return struct.unpack_from("<H", header, offset)[0]

    def u32(offset):
        return struct.unpack_from("<I", header, offset)[0]

    require(header[:28] == MAGIC, "MAGIC", "PS2 superblock signature absent")
    require(header[28:40] == VERSION, "VERSION", "Only canonical version 1.2.0.0 is supported")
    require((u16(0x28), u16(0x2A), u16(0x2C), u32(0x30)) ==
            (PAGE_BYTES, PAGES_PER_CLUSTER, PAGES_PER_BLOCK, CLUSTERS),
            "GEOMETRY", "Header geometry does not match the standard 8 MiB card")
    require(header[0x150] == 2, "CARD_TYPE", "Superblock does not describe a PS2 card")

    alloc_offset = u32(0x34)
    alloc_count = u32(0x38)
    root_relative = u32(0x3C)
    backups = (u32(0x40), u32(0x44))
    require(root_relative == 0, "ROOT", "Only the standard relative root cluster zero is supported")
    require(all(1 <= b < BLOCKS for b in backups) and backups[0] != backups[1],
            "BACKUP_RANGE", "Backup erase blocks overlap or lie outside the card")
    earliest_backup = min(backups) * CLUSTERS_PER_BLOCK
    # Metadata lives outside block zero and before the allocation area.
    require(CLUSTERS_PER_BLOCK + FAT_POINTERS + 1 <= alloc_offset < earliest_backup,
            "ALLOCATION_OFFSET", "Insufficient/disallowed area before allocation start")
    require(0 < alloc_count <= earliest_backup - alloc_offset,
            "ALLOCATION_RANGE", "Allocation range is empty or overlaps backup/card bounds")
    alloc_limit = alloc_offset + alloc_count

    # Bad-block remapping is outside this metadata-only gate. First reject
    # nonsensical list entries, then report known but unsupported defects.
    bad_entries = [u32(0xD0 + index * 4) for index in range(32)]
    bad_blocks = [value for value in bad_entries if value != 0xFFFFFFFF]
    require(all(0 <= b < BLOCKS for b in bad_blocks) and
            len(set(bad_blocks)) == len(bad_blocks),
            "BAD_BLOCK_LIST", "Bad-block list contains out-of-range or repeated entries")
    require(not bad_blocks, "BAD_BLOCK_UNSUPPORTED",
            "Nonempty bad-block list needs a separate remap/recovery implementation")

    indirect_list = [u32(0x50 + index * 4) for index in range(32)]
    indirect = indirect_list[0]
    require(CLUSTERS_PER_BLOCK <= indirect < alloc_offset,
            "IFC_RANGE", "Indirect FAT cluster overlaps superblock/allocation or lies out of range")
    require(all(value in UNUSED for value in indirect_list[1:]),
            "IFC_UNSUPPORTED", "Unexpected additional indirect FAT cluster")

    # There is one 256-entry index cluster. For an ordinary 8192-cluster
    # memory card, 32 FAT table clusters are needed, even when the declared
    # allocatable subset is smaller. Validate only the addresses, not FAT
    # contents, and don't assume those metadata clusters are contiguous.
    table = struct.unpack("<256I", reader.cluster(indirect))
    fat_clusters = table[:FAT_POINTERS]
    require(all(CLUSTERS_PER_BLOCK <= value < alloc_offset and value != indirect
                for value in fat_clusters),
            "FAT_POINTER_RANGE", "FAT pointer overlaps fixed/indirect/allocation area or lies out of range")
    require(len(set(fat_clusters)) == len(fat_clusters),
            "FAT_POINTER_DUPLICATE", "FAT index contains duplicated metadata clusters")
    require(all(value in UNUSED for value in table[FAT_POINTERS:]),
            "FAT_INDEX_UNSUPPORTED", "Unexpected nonempty trailing FAT index pointers")

    # No recovery is performed. Require all logical data bytes in backup
    # block 2 to be genuinely in the erased state indicated by its flag.
    flags = header[0x151]
    erased_byte = 0 if flags & 0x10 else 255
    erased_page = bytes([erased_byte]) * PAGE_BYTES
    for offset in range(PAGES_PER_BLOCK):
        require(reader.page(backups[1] * PAGES_PER_BLOCK + offset) == erased_page,
                "RECOVERY_REQUIRED", "Backup block 2 is not erased; recovery not implemented")

    return {
        "status": "PASS_METADATA_ONLY",
        "scope": "standard-8mib-superblock-and-index",
        "format_version": "1.2.0.0",
        "layout": reader.layout,
        "image_bytes": size,
        "data_bytes": DATA_BYTES,
        "data_page_bytes": PAGE_BYTES,
        "physical_page_bytes": reader.stride,
        "spare_bytes_per_page": reader.stride - PAGE_BYTES,
        "pages": PAGES,
        "pages_per_cluster": PAGES_PER_CLUSTER,
        "clusters": CLUSTERS,
        "pages_per_erase_block": PAGES_PER_BLOCK,
        "erase_blocks": BLOCKS,
        "card_type": 2,
        "card_flags_raw": flags,
        "alloc_offset_cluster": alloc_offset,
        "alloc_count_relative": alloc_count,
        "alloc_end_exclusive_cluster": alloc_limit,
        "root_absolute_cluster": alloc_offset,
        "backup_blocks": list(backups),
        "backup2_data_erased": True,
        "ifc_cluster": indirect,
        "fat_index_clusters": list(fat_clusters),
        "bad_blocks_declared": 0,
        "metadata_bytes_read": reader.bytes_read,
        "metadata_read_calls": reader.read_calls,
        "spare_ecc": "NOT_VERIFIED" if reader.stride != PAGE_BYTES else "NOT_PRESENT",
        "filesystem": "NOT_VERIFIED",
        "save_import": "NOT_SUPPORTED",
        "game_id": None,
        "region": None,
        "game_completion": "NOT_TESTED",
    }


def _check_path(path):
    """Reject nonregular input and reparse/symlink ancestry before opening."""
    path = Path(path).absolute()
    for part in (path, *path.parents):
        info = part.lstat()
        require(not stat.S_ISLNK(info.st_mode) and
                not getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400),
                "UNSAFE_PATH", "Symlink, junction or reparse-point input is not supported")
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
            "UNSAFE_PATH", "Input must be a regular non-hardlinked file")
    return path, info


def _identity(info):
    # atime is deliberately excluded: a read can legitimately update it.
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_nlink)


def inspect_image(path):
    """Open one regular image read-only, bound all reads and check stability."""
    path, before = _check_path(path)
    _layout(before.st_size)
    # O_NOFOLLOW is available on some hosts; compare the actual descriptor
    # before and after even where the operating system does not offer it.
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    with os.fdopen(fd, "rb", buffering=0) as stream:
        opened = os.fstat(stream.fileno())
        require(stat.S_ISREG(opened.st_mode) and _identity(opened) == _identity(before),
                "SOURCE_CHANGED", "Input changed between inspection and open")
        result = inspect_stream(stream, opened.st_size)
        after_open = os.fstat(stream.fileno())
        _, after_path = _check_path(path)
        # Windows stat and fstat can expose different ctime values for the
        # same unchanged file. Compare ctime only within each API, while
        # crosschecking file identity, size and mtime across both APIs.
        require(_identity(before) == _identity(after_open) == _identity(after_path) and
                before.st_ctime_ns == after_path.st_ctime_ns and
                opened.st_ctime_ns == after_open.st_ctime_ns,
                "SOURCE_CHANGED", "Input changed during metadata inspection")
    result["source_open_mode"] = "rb"
    result["source_snapshot"] = "IDENTITY_AND_STAT_STABLE"
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path, help="Local user-authorized raw memory card image")
    args = parser.parse_args(argv)
    try:
        result = inspect_image(args.image)
    except CardError as exc:
        print(json.dumps({"status": "REJECTED", "code": exc.code, "detail": str(exc)}, sort_keys=True))
        return 1
    except OSError:
        # Do not inadvertently disclose a local path or private data in errors.
        print(json.dumps({"status": "REJECTED", "code": "INPUT_IO", "detail": "Unable to inspect input"}, sort_keys=True))
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
