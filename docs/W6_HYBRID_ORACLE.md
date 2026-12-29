# W6: independent hybrid media metadata oracle

**Scope:** synthetic read-only metadata fixtures only. This is not UDF filesystem parsing, PS2 media emulation, native GT4 execution, or compatibility validation for a commercial title.

## Authoritative layout references

- [ECMA-119, 5th edition (December 2024)](https://ecma-international.org/wp-content/uploads/ECMA-119_5th_edition_december_2024.pdf), §§9.3, 9.4 and directory records: logical sector 16 starts the recorded descriptor sequence; CD001 descriptors, both-byte-order volume-space size, set/sequence, logical block size and directory extents.
- [ECMA-167, 3rd edition (June 1997)](https://ecma-international.org/wp-content/uploads/ECMA-167_3rd_edition_june_1997.pdf), Part 2 §9.1–9.3, Part 3 §§7.1–7.2, 8.4.2, 10.2: descriptor IDs and structure version; 16-byte tags; byte checksum and CRC-ITU-T; byte-length/sector-location extent pairs; anchor positions and 512-byte AVDP body. The standard's CRC example 70 6A 77 yields 3299 hex.
- [ECMA TR/71, UDF Bridge](https://ecma-international.org/publications-and-standards/technical-reports/ecma-tr-71/): profile restrictions for main/reserve volume descriptor sequence extents; this project uses a narrow envelope-validation subset, not a complete conformance checker.

## Fixture and oracle

`tests/test_hybrid_iso.py` constructs every byte independently of the inspector's packing and checksum helpers. Primary size 64 × 2048 bytes; physical size 640 × 2048 bytes in the larger cases. ISO root/config/subdirectory/program-header-only synthetic ELF live at LBAs 40–43. The only authored executable word is zero; all identifiers are fictional. AVDP envelopes use LBAs 256, 383 and 639; synthetic main and reserve extent pairs are 280 and 300, each 16 blocks. VRS occupies 18–20, using BEA01 / NSR02 or NSR03 / TEA01. The VDS extents remain zero; a valid AVDP envelope is deliberately **not** a valid UDF filesystem.

| Test class | Independently expected result |
|---|---|
| Equal physical and declared size, no hints | Strict accepts bounded primary; explicit mode remains primary-only |
| Physical > declared, no hints | Strict rejects; explicit mode validates only primary metadata |
| Declared > physical | Both modes reject |
| Complete known VRS, absent AVDP | Strict rejects; explicit recognizes hints but filesystem remains unresolved |
| Unknown NSR, incomplete / malformed VRS | Strict rejects known hybrid hints; explicit diagnostic incomplete/unresolved |
| Canonical AVDP with known VRS | Validated tag/envelope; UDF filesystem still unresolved |
| Canonical AVDP alone | Strict rejects even if primary and image sizes match; explicit remains unresolved |
| Corrupt checksum/CRC or semantically wrong tag/extent | Invalid anchor diagnostic, not full UDF validity |
| Primary directory/config/boot extent outside primary but inside image | Reject, even explicit |
| Multi-volume/session, bad endian/descriptor, short/nonblock image | Reject |
| Bounded read trace | No VDS traversal; only recognized fixed anchor-sector reads outside primary |
| File/CLI | Strict default exit 2, opt-in exit 0 only for bounded metadata; source unchanged, hash includes physical bytes |

All metadata is constructed from the official layout, not copied from a game or actual media. A documented valid tag or recognized UDF sequence is not a finding of valid UDF partitions, file entries, physical layer/session geometry or content completeness. The explicit mode is an opt-in diagnostic and must not broaden available gameplay claims.

## Reproduction

From the project root: `python -B -m unittest discover -s tests -p test_hybrid_iso.py -v`. Observed on the Windows project workspace after A1 parser integration: 17 tests, 1.797 s unittest runtime, exit code 0 (PASS). The test-file SHA-256 at execution was `9b9e118046292c94d2d84fb0236fb2b435602bede3b6b41c16c26f87deb90350`. No device or commercial inputs were used. Later edits require a new run.
