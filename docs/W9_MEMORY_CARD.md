# W9: bounded PS2 raw memory-card metadata gate

## Result / scope

PASS for independently authored synthetic version-1.2 standard 8 MiB card
geometry, superblock, allocation-index pointer validation and backup-block-2
data-state gate. Both exact transport lengths are detected independently of
the input filename or card capability flag:

| Layout | Physical page stride | Exact image length | Logical data area |
| --- | ---: | ---: | ---: |
| Data only | 512 | 8388608 | 8388608 |
| Data plus per-page spare | 528 | 8650752 | 8388608 |

"PASS_METADATA_ONLY" means this restricted metadata check passed, not that a
raw card image is importable or its filesystem is healthy. Filesystem, FAT
entries/chains, directory records, spare ECC, remapped defects, interrupted
write recovery, format conversion, real save contents, region, completion,
and device interoperability remain NOT VERIFIED or NOT SUPPORTED. Game ID
and region are explicitly null. This CLI is not wired into Android or
the existing transactional save manager; .psu support remains unchanged.

This original Python module is not a port of another memory-card implementation.
No third-party source was downloaded into the project or copied. No actual
game save, phone, ADB, ISO, archive, or user's image was accessed, created,
modified, transferred, or committed. Only synthetic authored sparse scratch
images and a fake read-tracing stream were used.

## Primary format evidence

- [Ross Ridge's original memory-card filesystem research, as preserved in the
  versioned PCSX2 1.6.0+dfsg-2 source reference](https://sources.debian.org/data/main/p/pcsx2/1.6.0%2Bdfsg-2/pcsx2/Reference/PS2-MemoryCardFileSystem.htm).
  The author declares this original spec research Public Domain and explicitly
  notes it is not an official Sony specification. The superblock and
  NAND/backup-block sections establish the 340-byte header, 512-byte data and
  16-byte spare per page, 16384 pages, 16 pages per erase block, relative allocation
  fields and double-indirect FAT indexing.
- [Ross Ridge mymc primary implementation at pinned commit
  db5d9e1c141cbbc4ba4e374f73a0518a8d75b7ef](https://github.com/ps2dev/mymc/blob/db5d9e1c141cbbc4ba4e374f73a0518a8d75b7ef/ps2mc.py).
  Public Domain source header, source marker 1.11 dated 22 Jan 2015. The raw
  file was reviewed through its pinned URL, including unpack_superblock,
  initialization, write_superblock, format and read_fat_cluster. Unauthenticated
  repository metadata lookup returned the full SHA above (HTTP success).
  The formatter writes version 1.2.0.0, type 2, flags 0x2B, one indirect
  FAT cluster, the all-ones absent-bad-block sentinel, and permits
  either stored ECC or omitted spare bytes. These are format facts;
  neither code nor algorithm expressions were imported.
- [PS2SDK MCDevInfo and documented flag fields at pinned
  88b94d2e9f33ac94eaa78cff827dcd7b7502bb8c](https://github.com/ps2dev/ps2sdk/blob/88b94d2e9f33ac94eaa78cff827dcd7b7502bb8c/iop/memorycard/mcman/src/mcman-internal.h#L279).
  [Pinned mcman primary implementation](https://github.com/ps2dev/ps2sdk/blob/88b94d2e9f33ac94eaa78cff827dcd7b7502bb8c/iop/memorycard/mcman/src/main.c)
  includes exact format version, three flag bits, FAT addressing, 1.1
  allocation arithmetic compatibility and backup-erase behavior.
  [License](https://github.com/ps2dev/ps2sdk/blob/88b94d2e9f33ac94eaa78cff827dcd7b7502bb8c/LICENSE):
  Academic Free License 2.0. Only factual layout behavior referenced, not
  vendored or linked. The pinned SHA was already recorded in W8; raw pinned
  source access succeeded via web. A separate unauthenticated API metadata
  request hit GitHub's explicit rate-limit response; no need to bypass it.

The original research and two primary source implementations agree on
little-endian fields at 0x28 (page size), 0x2A (pages per cluster), 0x2C
(pages per erase block), 0x30 (total clusters), 0x34 (allocation absolute
start), 0x38 (allocation relative exclusive limit), 0x3C (relative root),
0x40/0x44 (backup block indices), 0x50 (indirect index), 0xD0
(bad blocks) and 0x150/0x151 (card type/physical flags).

## Conservative acceptance and bounds

- Exact raw length required before any probe; no PS1 or larger cards, compressed
  or framed container, appended wrapper/trailer, custom geometry, or filename
  extension inference. Only canonical null-padded version 1.2.0.0 accepted;
  earlier versions (including 1.1 with differing allocation conventions) are
  explicitly rejected rather than normalized.
- Geometry is exactly 8192 clusters x 2 data pages x 512 bytes; 16 pages per
  erase block, 1024 blocks. Magic/type must match. Physical stride is selected
  solely by the exact corresponding image length, not by flags: mymc uses
  the same flag value in its both physical transports. Presence of spare
  bytes does not imply valid ECC. Raw flags are returned as uninterpreted
  metadata except bit 4 (erase-zero behavior) used for backup-state check;
  no unknown flag behavior is assumed.
- Root relative cluster 0; exposed root absolute index is the allocation start.
  The two distinct in-range backup blocks must follow allocation metadata and
  the full declared allocation interval. Require enough pre-allocation
  clusters for the indirect index and 32 FAT pointers outside block zero.
  Noncontiguous/reordered pointer addresses are supported; the code does
  not assume magic fixed metadata addresses.
- Reject malformed/out-of-range/duplicated bad-block indices; even a valid
  nonempty defect list is explicitly unsupported until remapping is implemented.
  Single IFC pointer is supported for standard geometry. First 32 entries of
  its index cluster must identify distinct allowable metadata clusters
  outside block zero, different from the IFC itself and before allocation.
  Unexpected extra IFC or FAT index entries fail closed; unused pointers
  may be either zero or the all-ones sentinel. No FAT cluster data or file
  directory data is read.
- Backup block 2 is checked as 16 logical data pages for the erase-state
  pattern (0x00 when flag bit 4 is set, 0xFF otherwise). Non-erased data is
  rejected as RECOVERY_REQUIRED. This deliberately narrow gate performs
  no recovery. It is not a spare-area/physical page validation.
- Successful inspection reads exactly 340 + 1024 + 8192 = 9556 data bytes,
  19 reads. One fixed header read followed by only two IFC pages and
  16 backup pages; each individual request at most 512 bytes, and every
  offset/range checked against the exact fixed transport. No full input
  hash in CLI: the read budget is intentionally strict.
- CLI opens read-only at OS level, refuses directory, hardlink, symlink,
  junction/reparse ancestry, compares opened descriptor identity/size/mtime
  with path pre/post stats, and ctime with itself within each API. Rejects
  detected mutation; does not assert immunity against a malicious concurrent
  writer restoring metadata. No source rewrite, backup, save import, or
  content export. No user filenames are returned in JSON errors.

Usage on a separately known authorized local card:

    python -B tools/inspect_memory_card.py <image-file>

Exit 0 is reserved for PASS_METADATA_ONLY; structural and unsupported cases
exit 1 with stable REJECTED code/detail. No successful save-specific status.

## Actual verification (Windows laptop, Python 3.14.7)

Command:

    python -B -m unittest discover -s tests -p test_memory_card.py -v

First run (15 cases): 13 passed, 1 skipped, 1 error, exit 1, 0.309s.
A Windows path stat/descriptor fstat mismatch was real: the same synthetic
file had equal dev/ino/size/mtime/link count, but different ctime values
across APIs, causing an erroneous SOURCE_CHANGED. Corrected the comparison
to use ctime within each API and file identity/mtime/size across APIs, not
to disable mutation checks. Second run 14 passed + one skip, exit 0, 1.799s.
Final after additional reparse-attribute and OS read-only-flag check:

- 16 tests total, 15 passed, 1 skipped, exit 0, 1.819s.
- Symlink test skip exactly: symlink privilege unavailable errno=22.
  The hardlink test passed, and a separate mock verified the reparse
  attribute guard. Physical junction creation was not performed.
- Independent read audit: both strides, relocated and noncontiguous IFC/FAT
  index locations, all tracked offsets and 9556-byte budget. No read of
  any FAT entries or file payload pages; synthetic spare bytes are chosen
  arbitrarily to prove no ECC validity claim.
- Negative tests for under-/oversized and non-integer input length,
  magic/version/card type, each geometry field, root/alloc boundaries,
  mismatched backups, bad-list, extra and repeated IFC/FAT pointers,
  pending recovery at first and last backup page, and truncation in
  every metadata phase. Actual subprocess CLI success/exit-1 diagnostics,
  exact file content hash and size/mtime checks, observed external mtime
  mutation rejected, and explicit no write/create/truncate/append OS-open
  flags tested.
- Two separate synthetic scratch-file checks produced these observed
  SHA-256 values, matching complete read-through hashes before AND after
  the bounded inspection:

| Original authored fixture | Length | SHA-256 | Metadata read | Unchanged |
| --- | ---: | --- | ---: | --- |
| Data only | 8388608 | 51f655d167fca7573900950e03bcbb303b0160305e99f093c3535704fead3efe | 9556 | yes |
| Spare-inclusive, arbitrary spare bytes | 8650752 | 80290ba051f2aadf64a42adeae723991b456695299b7a7b1bd1725859ba3a036 | 9556 | yes |

The independently authored sparse fixtures are intentionally minimal header,
index and erased-backup metadata, not formatted filesystems or save backups.
No actual card data is included. Whole scratch-file SHA-256 is an independent
test-only observation, not the production probe's data consumption.

Final source identities (actual laptop bytes):
- tools/inspect_memory_card.py: 11495 bytes,
  SHA-256 3b63981e652d48422300f3f97679e51928198e482e70d9271bb315d10308ac82.
- tests/test_memory_card.py: 15809 bytes,
  SHA-256 611b8a97a378361f5872ce60f9e92b8806399150762e1f6599b21c6e463f1dda.

## Next independent acceptance gates

Use primary format facts and a physically validated author-created card oracle:
implement and verify page ECC checks (never silently repair originals),
bad-block map and backup recovery, strict allocation/FAT chain validation
(loop/out-of-range/crosslink/free vs allocated), directory/root records and
entry lengths; apply finite file/cluster/recursion budgets. Then export one
synthetic save to the existing normalized PSU or folder-v1 representation
without altering original image, independently verify exact payloads and
metadata, including backup/restore failure rollback. Only after actual
authorized data and title runtime verification may any claim of a particular
game save, region compatibility or completion be made.
