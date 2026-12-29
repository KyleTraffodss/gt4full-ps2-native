"""Bounded, read-only PS2 card FAT graph and root inventory (W10).

The W9 metadata verifier runs first. This is not a filesystem mount, recursive
fsck, export, ECC implementation, or save importer. See W10_MEMORY_CARD_FAT.md.
"""
import argparse
import json
import os
from pathlib import Path
import stat
import struct

import inspect_memory_card as metadata


CardError = metadata.CardError
require = metadata.require
ALLOCATED = 0x80000000
CHAIN_END = 0xFFFFFFFF
NEXT_MASK = 0x7FFFFFFF
ROOT_CAP = 1024
FAT_WORDS = metadata.CLUSTERS
DIR_ENTRY_BYTES = 512
ENTRIES_PER_CLUSTER = metadata.CLUSTER_BYTES // DIR_ENTRY_BYTES
MAX_DATA_READ = (metadata.METADATA_BUDGET + FAT_WORDS * 4
                 + ROOT_CAP * DIR_ENTRY_BYTES)
MAX_CALLS = 19 + metadata.FAT_POINTERS * metadata.PAGES_PER_CLUSTER + ROOT_CAP

EXISTS = 0x8000
FILE = 0x0010
DIRECTORY = 0x0020
# Only the persistent mode subset with documented meaning is accepted.
# In-progress create flags and unknown bits fail closed.
MODE_MASK = (EXISTS | FILE | DIRECTORY | 0x000F | 0x0080 | 0x0400
             | 0x0800 | 0x1000 | 0x2000)
PORTABLE_FORBIDDEN = set('\\/:*?"<>|')
DEVICE_NAMES = ({"CON", "PRN", "AUX", "NUL"}
                | {f"COM{i}" for i in range(1, 10)}
                | {f"LPT{i}" for i in range(1, 10)})


class _BoundedPages:
    """Enforce aggregate bounds across the W9 probe and this extension.

    This wrapper is only a binary read/seek capability. It never enters spare
    bytes, file payload pages, or descendant directory pages in this algorithm.
    """
    def __init__(self, stream, size):
        self.stream = stream
        self.size = size
        self.layout, self.stride = metadata._layout(size)
        self.offset = 0
        self.bytes_read = 0
        self.read_calls = 0

    def seek(self, offset):
        require(type(offset) is int and 0 <= offset < self.size
                and offset % self.stride == 0,
                "READ_RANGE", "Read must start at an in-range page boundary")
        self.offset = offset
        self.stream.seek(offset)

    def read(self, length):
        require(type(length) is int and 1 <= length <= metadata.PAGE_BYTES
                and self.offset + length <= self.size,
                "READ_RANGE", "Read must stay in one logical data page")
        require(self.bytes_read + length <= MAX_DATA_READ
                and self.read_calls < MAX_CALLS,
                "READ_BUDGET", "Metadata read budget exceeded")
        self.bytes_read += length
        self.read_calls += 1
        data = self.stream.read(length)
        self.offset += length
        require(isinstance(data, bytes) and len(data) == length,
                "TRUNCATED", "Incomplete data-page read")
        return data

    def page(self, number):
        require(type(number) is int and 0 <= number < metadata.PAGES,
                "READ_RANGE", "Page outside supported geometry")
        self.seek(number * self.stride)
        return self.read(metadata.PAGE_BYTES)

    def cluster(self, absolute):
        require(type(absolute) is int and 0 <= absolute < metadata.CLUSTERS,
                "READ_RANGE", "Cluster outside supported geometry")
        first = absolute * metadata.PAGES_PER_CLUSTER
        return self.page(first) + self.page(first + 1)


class _Fat:
    """Immutable relative-index graph within the W9 allocation interval."""
    def __init__(self, words):
        self.words = tuple(words)
        self.count = len(words)
        require(0 < self.count <= FAT_WORDS, "FAT_COUNT",
                "Allocation FAT count outside supported geometry")
        self.allocated = {i for i, word in enumerate(words) if word & ALLOCATED}
        self.next = {}
        self.incoming = {}
        for i in self.allocated:
            word = words[i]
            if word == CHAIN_END:
                self.next[i] = None
                continue
            target = word & NEXT_MASK
            require(target < self.count, "FAT_LINK_RANGE",
                    "Allocated FAT link targets outside declared allocation")
            require(target in self.allocated, "FAT_LINK_FREE",
                    "Allocated FAT link targets a free cluster")
            require(target not in self.incoming, "FAT_CROSSLINK",
                    "More than one allocated FAT predecessor")
            self.incoming[target] = i
            self.next[i] = target

        # With indegree at most one and an end/next for each allocated node,
        # traversing all heads visits every noncyclic chain exactly once.
        self.heads = self.allocated - self.incoming.keys()
        visited = set()
        for head in self.heads:
            current = head
            while current is not None:
                require(current not in visited, "FAT_CYCLE",
                        "Allocated chain revisits a cluster")
                visited.add(current)
                current = self.next[current]
        require(visited == self.allocated, "FAT_CYCLE",
                "Allocated FAT contains a cycle without a chain head")

    def claim(self, first, count, owned):
        """Match exact logical extent, preventing aliases to a chain suffix."""
        if count == 0:
            require(first == CHAIN_END, "EMPTY_FILE_POINTER",
                    "A zero-byte file must use the empty-file sentinel")
            return ()
        require(0 < count <= self.count, "CHAIN_LENGTH",
                "Declared extent exceeds allocatable capacity")
        require(first < self.count and first in self.allocated, "CHAIN_START",
                "Directory chain start is outside allocation or free")
        require(first in self.heads, "CHAIN_NOT_HEAD",
                "Directory chain points into an existing chain")
        chain = []
        current = first
        # Stop at the declared length, not only at EOC. A graph cycle or
        # conflicting predecessor has already been rejected globally.
        for _ in range(count):
            require(current is not None, "CHAIN_SHORT",
                    "Allocated chain ends before the declared extent")
            require(current not in owned, "DIRECTORY_CROSSLINK",
                    "Root entries share allocated clusters")
            chain.append(current)
            current = self.next[current]
        require(current is None, "CHAIN_LONG",
                "Allocated chain exceeds the declared extent")
        owned.update(chain)
        return tuple(chain)


def _ceil_units(length, unit):
    return (length + unit - 1) // unit


def _live_entry(page, *, dot=None):
    mode = struct.unpack_from("<H", page, 0)[0]
    # Deleted/unallocated directory slots can retain stale metadata. Never
    # interpret their names or stale cluster pointers.
    if not mode & EXISTS:
        require(dot is None, "ROOT_DOT", "Required root dot entry is not live")
        return None

    require(mode & ~MODE_MASK == 0, "MODE_UNSUPPORTED",
            "Live entry contains unsupported mode bits")
    kind_bits = mode & (FILE | DIRECTORY)
    require(kind_bits in (FILE, DIRECTORY), "ENTRY_TYPE",
            "Live directory slot must select exactly one file/directory type")
    kind = "directory" if kind_bits == DIRECTORY else "file"
    length = struct.unpack_from("<I", page, 4)[0]
    first, index = struct.unpack_from("<II", page, 16)
    name_field = page[64:96]
    raw_name, separator, tail = name_field.partition(b"\x00")
    require(separator and raw_name and not any(tail), "NAME_ENCODING",
            "Live entry requires a nonempty, NUL-terminated canonical name")
    try:
        name = raw_name.decode("ascii")
    except UnicodeDecodeError:
        raise CardError("NAME_UNSUPPORTED", "Only portable ASCII names are supported") from None

    if dot is not None:
        require(name == dot and kind == "directory" and first == 0 and index == 0,
                "ROOT_DOT", "Required root dot entry does not match canonical form")
        if dot == "..":
            require(length == 0, "ROOT_DOT", "Root parent placeholder length is not zero")
    else:
        require(name not in (".", ".."), "ROOT_DOT", "Additional dot entry in root directory")
        require(all(32 <= ord(ch) <= 126 and ch not in PORTABLE_FORBIDDEN for ch in name)
                and name == name.lstrip(" ") and name == name.rstrip(" .")
                and name.split(".", 1)[0].upper() not in DEVICE_NAMES,
                "NAME_UNSUPPORTED", "Entry name is outside the portable ASCII subset")
    return (mode, kind, length, first, name)


def inspect_stream(stream, size):
    """Return root-only graph/metadata findings only after all checks pass."""
    reader = _BoundedPages(stream, size)
    base = metadata.inspect_stream(reader, size)
    # Index entries are absolute; the FAT indexes themselves are relative.
    # The W9 gate has already checked address uniqueness and all metadata
    # locations. Ignore raw entries past the declared allocatable interval.
    table = []
    for cluster in base["fat_index_clusters"]:
        table.extend(struct.unpack("<256I", reader.cluster(cluster)))
    require(len(table) == FAT_WORDS, "FAT_COUNT",
            "Unexpected FAT table size for standard card geometry")
    fat = _Fat(table[:base["alloc_count_relative"]])
    relative_base = base["alloc_offset_cluster"]
    require(0 in fat.heads, "ROOT_CHAIN", "Relative root zero is not an allocated chain head")

    # Read only the first root page to learn the directory slot count.
    first = reader.page(relative_base * metadata.PAGES_PER_CLUSTER)
    dot = _live_entry(first, dot=".")
    slots = dot[2]
    require(2 <= slots <= ROOT_CAP, "ROOT_LENGTH",
            "Root directory slot count outside supported bounds")
    owned = set()
    chain = fat.claim(0, _ceil_units(slots, ENTRIES_PER_CLUSTER), owned)

    entries = []
    names = set()
    vacant = 0
    directory_count = 0
    for slot in range(1, slots):
        absolute = relative_base + chain[slot // ENTRIES_PER_CLUSTER]
        page = reader.page(absolute * metadata.PAGES_PER_CLUSTER + (slot % ENTRIES_PER_CLUSTER))
        entry = _live_entry(page, dot=".." if slot == 1 else None)
        if slot == 1:
            continue
        if entry is None:
            vacant += 1
            continue
        mode, kind, length, start, name = entry
        key = name.lower()
        require(key not in names, "NAME_DUPLICATE",
                "Root inventory contains duplicate or case-ambiguous live names")
        names.add(key)
        if kind == "directory":
            require(length >= 2, "DIRECTORY_LENGTH",
                    "Live child directory must have at least two slots")
            units = _ceil_units(length, ENTRIES_PER_CLUSTER)
            directory_count += 1
        else:
            units = _ceil_units(length, metadata.CLUSTER_BYTES)
        # Check claims of immediate children, without reading any of their
        # clusters. Do not pass names or payload bytes into an error report.
        fat.claim(start, units, owned)
        entries.append({
            "slot": slot,
            "name": name,
            "kind": kind,
            "mode_raw": mode,
            "length": length,
            "length_unit": "entries" if kind == "directory" else "bytes",
            "first_relative_cluster": start if units else None,
            "chain_clusters": units,
        })
    unclaimed = len(fat.allocated) - len(owned)
    require(directory_count or unclaimed == 0, "ALLOCATED_ORPHAN",
            "Allocated clusters are unreferenced and root has no subdirectories")

    return {
        "status": "PASS_FAT_ROOT_ONLY",
        "scope": "standard-8mib-fat-graph-root-inventory",
        "metadata": base,
        "fat": {
            "table_words_read": len(table),
            "relative_entries_verified": fat.count,
            "outside_allocation_not_interpreted": len(table) - fat.count,
            "allocated_clusters": len(fat.allocated),
            "free_clusters": fat.count - len(fat.allocated),
            "chain_heads": len(fat.heads),
            "root_and_immediate_child_claimed_clusters": len(owned),
            "unclaimed_allocated_clusters": unclaimed,
            "graph": "ACYCLIC_UNMERGED_ALLOCATED_CHAINS",
        },
        "root": {
            "slots": slots,
            "cluster_count": len(chain),
            "relative_chain": list(chain),
            "vacant_slots": vacant,
            "live_entries": entries,
            "child_directories": directory_count,
        },
        "data_bytes_read": reader.bytes_read,
        "read_calls": reader.read_calls,
        "data_read_budget": MAX_DATA_READ,
        "read_call_budget": MAX_CALLS,
        "file_payloads": "NOT_READ",
        "descendant_directory_records": "NOT_READ",
        "filesystem": "NOT_FULLY_VERIFIED",
        "spare_ecc": base["spare_ecc"],
        "save_import": "NOT_SUPPORTED",
        "game_id": None,
        "region": None,
        "game_completion": "NOT_TESTED",
    }


def inspect_image(path):
    """One regular read-only handle; fail on detected source changes."""
    path, before = metadata._check_path(path)
    metadata._layout(before.st_size)
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    with os.fdopen(fd, "rb", buffering=0) as stream:
        opened = os.fstat(stream.fileno())
        require(stat.S_ISREG(opened.st_mode)
                and metadata._identity(opened) == metadata._identity(before),
                "SOURCE_CHANGED", "Input changed between inspection and open")
        result = inspect_stream(stream, opened.st_size)
        after_open = os.fstat(stream.fileno())
        _, after_path = metadata._check_path(path)
        require(metadata._identity(before) == metadata._identity(after_open)
                == metadata._identity(after_path)
                and before.st_ctime_ns == after_path.st_ctime_ns
                and opened.st_ctime_ns == after_open.st_ctime_ns,
                "SOURCE_CHANGED", "Input changed during FAT/root inspection")
    result["source_open_mode"] = "rb"
    result["source_snapshot"] = "IDENTITY_AND_STAT_STABLE"
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path, help="Local user-authorized raw memory card")
    args = parser.parse_args(argv)
    try:
        result = inspect_image(args.image)
    except CardError as exc:
        print(json.dumps({"status": "REJECTED", "code": exc.code,
                          "detail": str(exc)}, sort_keys=True))
        return 1
    except OSError:
        print(json.dumps({"status": "REJECTED", "code": "INPUT_IO",
                          "detail": "Unable to inspect input"}, sort_keys=True))
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
