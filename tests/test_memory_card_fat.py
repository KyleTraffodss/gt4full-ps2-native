"""Synthetic FAT chains on both 512- and 528-byte page transports."""
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_memory_card import fixture_pages, SparseReadAudit, write_sparse, digest, mutate
import inspect_memory_card_fat as fs

END = 0xffffffff
LINK = 0x80000000


def entry(name, size, cluster, mode=0x8017):
    buf = bytearray(512)
    struct.pack_into("<H2xI8xII", buf, 0, mode, size, cluster, 0)
    buf[64:64+len(name)] = name
    return bytes(buf)


def fixture():
    pages = fixture_pages()
    # Relative chain 0 -> 267 -> 3 crosses two FAT tables.
    for i in range(18, 82):
        pages[i] = bytes(512)
    for k, v in {0: LINK+267, 267: LINK+3, 3: END, 4: LINK+10, 10: END, 6: END}.items():
        pages = link(pages, k, v)
    pages.update({82: entry(b".", 6, 0, 0x8027), 83: entry(b"..", 0, 0, 0x8027),
                  616: entry(b"PAYLOAD", 1025, 4), 617: entry(b"EMPTY", 0, END),
                  88: entry(b"SUB", 2, 6, 0x8027), 89: entry(b"deleted", 42, 99999, 0)})
    return pages


def link(pages, i, word):
    return mutate(pages, (i % 128)*4, word, page=18+i//128)


def probe(pages, spare=False, **kwargs):
    stream = SparseReadAudit(pages, spare=spare, **kwargs)
    result = fs.inspect_stream(stream, stream.size)
    assert result["read_calls"] == len(stream.calls)
    return result


class FatTests(unittest.TestCase):
    def reject(self, pages, code, **kwargs):
        with self.assertRaises(fs.CardError) as error:
            probe(pages, **kwargs)
        self.assertEqual(error.exception.code, code)

    def test_inventory_and_transport(self):
        for spare in (False, True):
            r = probe(fixture(), spare)
            self.assertEqual(r["root"]["relative_chain"], [0,267,3])
            self.assertEqual([x["chain_clusters"] for x in r["root"]["live_entries"]], [2,0,1])
            self.assertEqual(r["fat"]["allocated_clusters"], 6)
            self.assertEqual(r["root"]["vacant_slots"], 1)
            self.assertEqual(r["file_payloads"], "NOT_READ")
            self.assertEqual(r["read_calls"], 89)
            self.assertEqual(r["data_bytes_read"], 340+88*512)

    def test_graph(self):
        for node, word, code in (
            (3, LINK, "FAT_CYCLE"), (100, LINK+100, "FAT_CYCLE"),
            (5, LINK+10, "FAT_CROSSLINK"), (4, LINK+8135, "FAT_LINK_RANGE"),
            (267, LINK+5, "FAT_LINK_FREE"), (0, END, "CHAIN_SHORT"),
            (10, LINK+6, "CHAIN_LONG"), (0, 0, "ROOT_CHAIN")):
            with self.subTest(node=node, word=word):
                self.reject(link(fixture(), node, word), code)

    def test_ifc_and_truncation(self):
        self.reject(mutate(fixture(),4,9,page=16), "FAT_POINTER_DUPLICATE")
        self.reject(mutate(fixture(),4,8,page=16), "FAT_POINTER_RANGE")
        for page in (18,81,82,616,89):
            self.reject(fixture(), "TRUNCATED", short_page=page)

    def test_live_entries(self):
        for page, value, code in (
            (82, entry(b".",1025,0,0x8027), "ROOT_LENGTH"),
            (83, entry(b"..",1,0,0x8027), "ROOT_DOT"),
            (617,entry(b"copy",1025,4),"DIRECTORY_CROSSLINK"),
            (617,entry(b"alias",1,10),"CHAIN_NOT_HEAD"),
            (617,entry(b"payload",0,END),"NAME_DUPLICATE"),
            (617,entry(b"bad",0,1),"EMPTY_FILE_POINTER"),
            (617,entry(b"bad",1,8135),"CHAIN_START"),
            (617,entry(b"bad",END,4),"CHAIN_LENGTH"),
            (617,entry(b"../bad",0,END),"NAME_UNSUPPORTED"),
            (617,entry(b"bad",0,END,0x8037),"ENTRY_TYPE")):
            with self.subTest(code=code):
                self.reject({**fixture(),page:value},code)

    def test_exact_budget(self):
        p = fixture()
        for i in range(512):
            p = link(p,i,LINK+i+1 if i<511 else END)
        for i in range(84,82+1024):
            p[i] = bytes(512)
        p[82] = entry(b".",1024,0,0x8027)
        r = probe(p)
        self.assertEqual(r["data_bytes_read"],fs.MAX_DATA_READ)
        self.assertEqual(r["read_calls"],fs.MAX_CALLS)
        for key in ("MAX_DATA_READ","MAX_CALLS"):
            with patch.object(fs,key,getattr(fs,key)-1):
                self.reject(p,"READ_BUDGET")

    def test_whole_image_unchanged(self):
        with tempfile.TemporaryDirectory() as temp:
            for spare in (False, True):
                for invalid in (False, True):
                    path = Path(temp)/f"synthetic-{spare}-{invalid}"
                    write_sparse(path,link(fixture(),3,LINK) if invalid else fixture(),spare)
                    before = digest(path)
                    if invalid:
                        with self.assertRaises(fs.CardError):
                            fs.inspect_image(path)
                    else:
                        self.assertEqual(fs.inspect_image(path)["source_open_mode"],"rb")
                    self.assertEqual(before,digest(path))
