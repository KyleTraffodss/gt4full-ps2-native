# W6 A1 - Bounded ISO9660 primary metadata and UDF bridge probe

## Scope and decision

The W5 private inspection observed a mismatch between physical image size and
the ISO9660 primary declared volume, plus a UDF recognition marker. The old
strict parser properly rejected that layout. Do not equate a validated primary
BOOT2 path or ELF metadata with support for the complete disc.

The reusable `tools.inspect_iso.inspect_stream(stream, size, expected_serial=None,
expected_region=None, *, primary_only=False)` accepts a seek/read stream of
known length. The existing local `inspect()` and CLI retain strict mode by
default. Only the explicit `--primary-metadata-only` opt-in permits a smaller
primary declared size; a declared size outside the physical image, malformed
descriptor sequence, out-of-volume primary directory, invalid BOOT2 path, or
invalid ELF header/program table still fails. The output distinguishes
`image_size_bytes`, `primary_volume_size_bytes`, `metadata_scope`, and
`udf.filesystem_support`. The region is inferred from a serial, not authenticated.

The primary tree traversal, directory data, configuration and ELF header/program
table reads are bounded to the declared primary volume. Existing per-object
bounds remain (16 MiB directory, 64 KiB config, 16 path levels, 128 program
headers). Aggregate stream metadata reads are limited to 64 MiB. Dot-directory
records are checked for a valid extent and self-directory consistency. No boot
segment payload, asset, or soundtrack is extracted. Local full-file SHA-256 is
still a separate existing explicit option; it does not establish authenticity.

## Recognition and anchor diagnostics

A bounded scan of the 15 sectors after the ISO descriptor terminator checks
the volume recognition headers. Recognized sequence requires the ordered
BEA01, NSR02/NSR03 and TEA01 structure identifiers, valid type/version, and zero
reserved fields; the bounded subset also allows intervening BOOT2 descriptors.
A missing, unknown or malformed subset is reported as incomplete, never UDF
validated. Candidate anchors are at 256, N-256 and N (N = last complete block)
if these locations fit the image.

The fixed 512-byte AVDP probe verifies descriptor tag ID, supported structure
version, reserved field, modulo-256 tag checksum, location and exact CRC length
496; CRC-16/CCITT polynomial 0x1021 with initial value zero is applied to the
body. Reserved bytes must be zero. Both main/reserve sequence extents must be
aligned, at least sixteen logical sectors long, within the image and disjoint,
and must not include the anchor itself. Each anchor is labeled
absent/valid/invalid, with diagnostic details. Matching extent pointers and a
canonical DVD anchor pair are recorded separately, not treated as proof of
equivalent descriptor sequences.

This does **not** traverse either sequence, resolve partitions, validate file
sets, resolve UDF allocation descriptors, interpret layer breaks/sessions, mount
a UDF filesystem, read arbitrary disc files, or establish image authenticity.
An absent marker is only absence in the bounded probe, not a universal proof of
no UDF. Recognized markers or candidate anchor tags keep the strict default
fail-closed. A valid primary-only result remains metadata-only, including when
UDF diagnostics are invalid. Full hybrid compatibility is **BLOCKED / not
implemented** pending filesystem/layout support; it is not implied by successful
metadata parsing.

## Optional phone transport

`tools/inspect_phone_iso.py` requires the exact user-authorized direct-child
ISO path under `/storage/emulated/0/gt4-native/game/` and one connected,
authorized ADB device (optionally match an explicitly provided device ID).
It does not search for other files, change the phone, transfer a complete ISO,
hash it, or extract its payload. It uses read-only file stat before and after
inspection, a shell-quoted exact filename and bounded sector-based dd requests,
with no output destination on phone. Each request is at most 128 sectors, with
a hard aggregate transport-byte budget of 64 MiB and 512 requests. Sector
alignment may cause a bounded read of adjacent bytes; no raw sector data are
stored or returned. A failed read, unexpected byte count, changed stat metadata
or exhausted budget fails closed. The returned JSON excludes the input path,
device identifier and raw sectors. No actual private image hash, paths or
device data are in this repository.

Example (placeholder must be replaced locally with an authorized exact name):

```powershell
python -B tools/inspect_iso.py --iso C:\path\to\synthetic.iso --primary-metadata-only
python -B tools/inspect_phone_iso.py --path "/storage/emulated/0/gt4-native/game/authorized.iso" --primary-metadata-only
```

The second command is for a later explicitly authorized test after the device
is available and thermally safe; W6 A1 did not execute it.

## Evidence

All following runs used synthetic local data on the project laptop; no phone or
game contents were accessed by W6 A1.

- `python -B -m unittest discover -s tests -p test_inspect_iso.py -v`:
  PASS 9/9, 1.101 s, exit 0 (existing strict regressions).
- `python -B -m unittest discover -s tests -p test_phone_iso_adapter.py -v`:
  PASS 6/6, 0.336 s, exit 0 (mock-only commands, exact path quoting and rejection,
  one authorized device, explicit hybrid mode, short-read/mutation detection,
  aligned request splitting, hard budgets).
- Independent W6 A2 oracle reported PASS 17/17, 1.797 s, exit 0. See A2's
  independent tests/evidence; A1 did not execute that run.
- A1 mock smoke via Fake ADB runner: 18 sector read requests / 36,864 bytes.
  No subprocess contacted a handset.

Physical-device adapter and real-image primary-limited output: **UNVERIFIED**.
Full hybrid filesystem, title boot, game compatibility, and title performance:
**UNVERIFIED / BLOCKED**; no claim of actual game execution.

## Primary sources (read for structure rules, no external implementation copied)

- [ECMA-167, 3rd edition, June 1997](https://ecma-international.org/publications-and-standards/standards/ecma-167/):
  [official PDF](https://www.ecma-international.org/wp-content/uploads/ECMA-167_3rd_edition_june_1997.pdf),
  Part 2 volume recognition, Part 3 §§7.1, 7.2, 8.4.2, 10.2 extent, descriptor tag,
  anchor rules and fixed structure.
- [ECMA TR/71, February 1998](https://dev.ecma-international.org/publications-and-standards/technical-reports/ecma-tr-71/):
  [official PDF](https://www.ecma-international.org/wp-content/uploads/ECMA_TR-71_1st_edition_february_1998.pdf),
  §§2.4-2.6 for DVD read-only UDF Bridge recognition and anchor/sequence checks.
- [ECMA TR/112, December 2023](https://ecma-international.org/publications-and-standards/technical-reports/ecma-tr-112/),
  reissued UDF specifications; Part 7 (revision 1.02) and Part 2 (revision 2.60)
  for descriptor tag CRC requirements and anchor placement. This probe is not
  a complete implementation of either revision.

All source code is independently written using Python standard-library modules.
