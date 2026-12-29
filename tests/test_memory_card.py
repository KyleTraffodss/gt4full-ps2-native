"""Independent synthetic byte-layout and bounded I/O tests for W9 card probe."""
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import inspect_memory_card as card


def fixture_pages(*, spare=False, version=b"1.2.0.0", alloc_offset=41,
                  alloc_count=8135, ifc=8, fat=None, flags=0x2B):
    """Author only minimal independent geometry metadata; NOT a usable FS.

    The caller maps pages into sparse data-only or spare-inclusive transport.
    Offsets and numeric defaults are deliberately not imported from parser.
    """
    header = bytearray(512)
    header[0:28] = b"Sony PS2 Memory Card Format "
    header[28:40] = version.ljust(12, b"\0")
    struct.pack_into("<4H", header, 40, 512, 2, 16, 0xFF00)
    struct.pack_into("<6I", header, 48, 8192, alloc_offset, alloc_count, 0, 1023, 1022)
    struct.pack_into("<32I", header, 80, ifc, *([0xFFFFFFFF] * 31))
    struct.pack_into("<32I", header, 208, *([0xFFFFFFFF] * 32))
    header[336:338] = bytes([2, flags])
    if fat is None:
        fat = list(range(9, 41))
    ifc_raw = struct.pack("<256I", *fat, *([0xFFFFFFFF] * (256-len(fat))))
    pages = dict([(0, bytes(header)), (2 * ifc, ifc_raw[:512]), (2 * ifc + 1, ifc_raw[512:])])
    erase = bytes([0 if flags & 16 else 255]) * 512
    for page in range(1022*16, 1023*16):
        pages[page] = erase
    return pages


def mutate(pages, offset, value, width=4, page=0):
    out = dict(pages)
    data = bytearray(out[page])
    data[offset:offset+width] = value.to_bytes(width, "little")
    out[page] = bytes(data)
    return out


class SparseReadAudit:
    """Independent logical sparse stream, permitting exact parser page calls only."""

    def __init__(self, pages, *, spare=False, short_page=None):
        self.pages = pages
        self.stride = 528 if spare else 512
        self.size = 16384 * self.stride
        self.pos = 0
        self.calls = []
        self.short_page = short_page

    def seek(self, offset):
        if type(offset) is not int or offset % self.stride or not 0 <= offset < self.size:
            raise AssertionError("Parser tried non-page-boundary seek")
        self.pos = offset

    def read(self, length):
        if not 1 <= length <= 512 or self.pos + length > self.size:
            raise AssertionError("Parser attempted unbounded or spare-area data read")
        page = self.pos // self.stride
        if page not in self.pages:
            raise AssertionError("Parser attempted FAT-content or user-data read")
        self.calls.append((page, length))
        value = self.pages[page][:length]
        return value[:-1] if page == self.short_page else value


def write_sparse(path, pages, spare=False):
    # Synthetic scratch file only. Each page spare is intentionally arbitrary;
    # the metadata gate must neither consume nor claim valid ECC.
    stride = 528 if spare else 512
    with path.open("xb") as out:
        out.truncate(16384 * stride)
        for page, data in sorted(pages.items()):
            out.seek(page * stride)
            out.write(data)
            if spare:
                out.write(bytes([0xA5]) * 16)


def digest(path):
    hasher = hashlib.sha256()
    with path.open("rb") as source:
        while True:
            chunk = source.read(65536)
            if not chunk:
                return hasher.hexdigest()
            hasher.update(chunk)


class MemoryCardProbeTests(unittest.TestCase):
    def inspect(self, pages=None, spare=False, short_page=None, size=None):
        stream = SparseReadAudit(fixture_pages() if pages is None else pages,
                                 spare=spare, short_page=short_page)
        result = card.inspect_stream(stream, stream.size if size is None else size)
        return result, stream.calls

    def rejects(self, pages, code, **kwargs):
        with self.assertRaises(card.CardError) as failure:
            self.inspect(pages, **kwargs)
        self.assertEqual(failure.exception.code, code)

    def test_exact_layouts_and_read_budget(self):
        for spare in (False, True):
            with self.subTest(spare=spare):
                result, calls = self.inspect(spare=spare)
                self.assertEqual(result["status"], "PASS_METADATA_ONLY")
                self.assertEqual(result["image_bytes"], 8650752 if spare else 8388608)
                self.assertEqual(result["physical_page_bytes"], 528 if spare else 512)
                self.assertEqual(result["data_bytes"], 8388608)
                self.assertEqual(result["spare_ecc"], "NOT_VERIFIED" if spare else "NOT_PRESENT")
                self.assertEqual(result["fat_index_clusters"], list(range(9, 41)))
                self.assertEqual(result["alloc_offset_cluster"], 41)
                self.assertEqual(result["alloc_count_relative"], 8135)
                self.assertEqual(result["alloc_end_exclusive_cluster"], 8176)
                self.assertEqual(result["root_absolute_cluster"], 41)
                self.assertEqual(result["metadata_read_calls"], 19)
                self.assertEqual(result["metadata_bytes_read"], 9556)
                self.assertEqual(calls, [(0,340), (16,512), (17,512)] +
                                 [(p,512) for p in range(16352,16368)])
                self.assertEqual(result["filesystem"], "NOT_VERIFIED")
                self.assertEqual(result["save_import"], "NOT_SUPPORTED")
                self.assertIsNone(result["game_id"])
                self.assertIsNone(result["region"])
                self.assertEqual(result["game_completion"], "NOT_TESTED")

    def test_nonfixed_metadata_locations_and_unused_zero(self):
        # Noncontiguous, reversed FAT metadata; table must follow declared IFC.
        fat = list(range(24, 56))
        fat = fat[::2] + fat[1::2]
        pages = fixture_pages(alloc_offset=56, alloc_count=8120, ifc=18, fat=fat)
        pages = mutate(pages, 84, 0)
        result, calls = self.inspect(pages)
        self.assertEqual(result["ifc_cluster"], 18)
        self.assertEqual(result["fat_index_clusters"], fat)
        self.assertEqual(result["alloc_end_exclusive_cluster"], 8176)
        self.assertEqual(calls[1:3], [(36,512),(37,512)])

    def test_sizes_fail_before_first_read(self):
        for size in (0, 339, 340, 8388607, 8388609, 8650751, 8650753,
                     16777216, (1<<64)-1, True, "8388608"):
            with self.subTest(size=size):
                stream = SparseReadAudit({})
                with self.assertRaises(card.CardError) as caught:
                    card.inspect_stream(stream, size)
                self.assertEqual(caught.exception.code, "IMAGE_SIZE")
                self.assertEqual(stream.calls, [])

    def test_magic_version_and_type(self):
        pages = fixture_pages()
        self.rejects(mutate(pages, 0, 0, width=1), "MAGIC")
        self.rejects(fixture_pages(version=b"1.1.0.0"), "VERSION")
        self.rejects(fixture_pages(version=b"1.2.0.0BAD"), "VERSION")
        self.rejects(mutate(pages, 336, 1, width=1), "CARD_TYPE")

    def test_geometry_fields_each_independently_rejected(self):
        for offset, width, values in ((40,2,(0,1,1024,65535)),
                                      (42,2,(0,1,4,65535)),
                                      (44,2,(0,8,32,65535)),
                                      (48,4,(0,4096,8193,0xFFFFFFFF))):
            for value in values:
                with self.subTest(offset=offset, value=value):
                    self.rejects(mutate(fixture_pages(), offset, value, width), "GEOMETRY")

    def test_allocation_and_root_boundaries(self):
        pages = fixture_pages()
        for value in (0,1,40,8176,8192,0xFFFFFFFF):
            with self.subTest(offset=value):
                self.rejects(mutate(pages,52,value), "ALLOCATION_OFFSET")
        for value in (0,8136,8192,0xFFFFFFFF):
            with self.subTest(count=value):
                self.rejects(mutate(pages,56,value), "ALLOCATION_RANGE")
        for value in (1,8192,0xFFFFFFFF):
            self.rejects(mutate(pages,60,value), "ROOT")
        # A smaller declared allocatable area is valid with full metadata index.
        result, _ = self.inspect(mutate(pages,56,4000))
        self.assertEqual(result["alloc_end_exclusive_cluster"], 4041)
        self.assertEqual(len(result["fat_index_clusters"]), 32)

    def test_backup_blocks_conflict_out_of_range_or_overlap(self):
        pages = fixture_pages()
        for value in (0,1022,1024,0xFFFFFFFF):
            self.rejects(mutate(pages,64,value), "BACKUP_RANGE")
        self.rejects(mutate(pages,68,1023), "BACKUP_RANGE")
        self.rejects(mutate(pages,64,7), "ALLOCATION_RANGE")
        self.rejects(mutate(pages,64,1), "ALLOCATION_OFFSET")

    def test_bad_block_lists_fail_closed(self):
        pages = fixture_pages()
        self.rejects(mutate(pages,208,1024), "BAD_BLOCK_LIST")
        self.rejects(mutate(pages,208,0xFFFFFFFE), "BAD_BLOCK_LIST")
        dup = mutate(mutate(pages,208,7),212,7)
        self.rejects(dup, "BAD_BLOCK_LIST")
        self.rejects(mutate(pages,208,300), "BAD_BLOCK_UNSUPPORTED")

    def test_indirect_fat_pointer_validation(self):
        pages = fixture_pages()
        for value in (0,1,7,41,8191,8192,0xFFFFFFFF):
            self.rejects(mutate(pages,80,value), "IFC_RANGE")
        self.rejects(mutate(pages,84,10), "IFC_UNSUPPORTED")
        for value in (0,1,7,8,41,8192,0xFFFFFFFF):
            self.rejects(mutate(pages,0,value,page=16), "FAT_POINTER_RANGE")
        self.rejects(mutate(pages,0,10,page=16), "FAT_POINTER_DUPLICATE")
        self.rejects(mutate(pages,128,42,page=16), "FAT_INDEX_UNSUPPORTED")
        # Reject pointer failures before reading backup or data.
        stream = SparseReadAudit(mutate(pages,0,10,page=16))
        with self.assertRaises(card.CardError):
            card.inspect_stream(stream, stream.size)
        self.assertEqual(stream.calls, [(0,340),(16,512),(17,512)])

    def test_recovery_required_and_zero_erase_flag(self):
        pages = fixture_pages(flags=0x52)
        result, _ = self.inspect(pages)
        self.assertEqual(result["card_flags_raw"], 0x52)
        self.assertTrue(result["backup2_data_erased"])
        self.rejects(mutate(pages,0,0xFF,width=1,page=16352), "RECOVERY_REQUIRED")
        # Detect later corruption too; never assume first word = entire block.
        self.rejects(mutate(fixture_pages(),511,0,width=1,page=16367), "RECOVERY_REQUIRED")

    def test_short_reads_at_each_metadata_phase(self):
        for page in (0,16,17,16352,16367):
            self.rejects(fixture_pages(), "TRUNCATED", short_page=page)

    def test_real_files_sha_roundtrip_and_cli(self):
        with tempfile.TemporaryDirectory() as directory:
            for spare in (False, True):
                path = Path(directory) / ("raw-spare.bin" if spare else "raw-dat.bin")
                write_sparse(path, fixture_pages(), spare)
                before = (digest(path), path.stat().st_size, path.stat().st_mtime_ns)
                result = card.inspect_image(path)
                proc = subprocess.run([sys.executable, "-B", str(ROOT/"tools"/"inspect_memory_card.py"),
                                       str(path)], capture_output=True, text=True, check=False, timeout=15)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(json.loads(proc.stdout), result)
                self.assertEqual(result["source_snapshot"], "IDENTITY_AND_STAT_STABLE")
                self.assertEqual(result["source_open_mode"], "rb")
                self.assertEqual(before, (digest(path), path.stat().st_size, path.stat().st_mtime_ns))
                bad = Path(directory) / ("bad-spare.bin" if spare else "bad-dat.bin")
                write_sparse(bad, mutate(fixture_pages(),56,0xFFFFFFFF), spare)
                before_bad = digest(bad)
                proc = subprocess.run([sys.executable,"-B",str(ROOT/"tools"/"inspect_memory_card.py"),
                                       str(bad)], capture_output=True, text=True, check=False, timeout=15)
                self.assertEqual(proc.returncode, 1)
                self.assertEqual(json.loads(proc.stdout)["code"], "ALLOCATION_RANGE")
                self.assertNotIn(str(bad), proc.stdout + proc.stderr)
                self.assertEqual(before_bad, digest(bad))

    def test_reject_directory_and_hardlink(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            with self.assertRaises(card.CardError) as caught:
                card.inspect_image(folder)
            self.assertEqual(caught.exception.code, "UNSAFE_PATH")
            path = folder/"card.bin"
            write_sparse(path, fixture_pages())
            link = folder/"alias.bin"
            try:
                os.link(path, link)
            except OSError as exc:
                self.skipTest(f"hardlink unavailable errno={exc.errno}")
            for candidate in (link, path):
                with self.assertRaises(card.CardError) as caught:
                    card.inspect_image(candidate)
                self.assertEqual(caught.exception.code, "UNSAFE_PATH")

    def test_reject_symlink_if_available(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            path = folder/"card.bin"
            write_sparse(path, fixture_pages())
            link = folder/"alias.bin"
            try:
                link.symlink_to(path)
            except OSError as exc:
                self.skipTest(f"symlink privilege unavailable errno={exc.errno}")
            with self.assertRaises(card.CardError) as caught:
                card.inspect_image(link)
            self.assertEqual(caught.exception.code, "UNSAFE_PATH")

    def test_mocked_reparse_attribute_and_readonly_open(self):
        suspect = mock.Mock(st_mode=0o100600, st_file_attributes=0x400)
        with mock.patch.object(Path,"lstat",return_value=suspect):
            with self.assertRaises(card.CardError) as caught:
                card.inspect_image("synthetic-reparse.bin")
        self.assertEqual(caught.exception.code, "UNSAFE_PATH")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"synthetic.bin"
            write_sparse(path, fixture_pages())
            with mock.patch.object(card.os,"open", wraps=os.open) as opening:
                self.assertEqual(card.inspect_image(path)["status"], "PASS_METADATA_ONLY")
            self.assertEqual(opening.call_count,1)
            flags = opening.call_args.args[1]
            self.assertEqual(flags & (os.O_WRONLY | os.O_RDWR),0)
            self.assertEqual(flags & (os.O_CREAT | os.O_TRUNC | os.O_APPEND),0)

    def test_detect_changed_source_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.bin"
            write_sparse(path, fixture_pages())
            real_inspection = card.inspect_stream

            def inspect_then_touch(stream, size):
                result = real_inspection(stream, size)
                # Synthetic input only; force an observable external change.
                current = path.stat()
                os.utime(path, ns=(current.st_atime_ns, current.st_mtime_ns-5000000000))
                return result

            with mock.patch.object(card,"inspect_stream",side_effect=inspect_then_touch):
                with self.assertRaises(card.CardError) as caught:
                    card.inspect_image(path)
            self.assertEqual(caught.exception.code, "SOURCE_CHANGED")


if __name__ == "__main__":
    unittest.main()
