# Wave 9 A6: stock upstream GS VRAM memory component

Baseline verified project revision `484aff1eeb8e9ff405a544f593e7d9c04b0bae06`. This advances W8's source-only upstream build with a **different** real device-runtime component, the original GS memory implementation; it does not duplicate the translator/decoder result.

- **PASS (bounded Windows x86_64 native component)**: unmodified upstream `ps2_gs_memory.cpp` linked to independently authored deterministic synthetic oracle. All 13 represented valid pixel formats exercised: 1,146,379/1,146,379 assertions, exit 0 in two separate byte-identical raw-output processes.
- **FAIL (independent-reference compatibility, unaligned depth base)**: four depth-mode cases at block base 8 disagree with pinned PCSX2 final-address XOR interpretation; actual stock offset and first byte written both 8192, reference 4096, separate comparison exit 3. Page-aligned depth cases pass. This is a software-reference discrepancy, not a verified PS2 hardware fault diagnosis.
- **PASS (ARM64 build-only)**: the same unmodified component and same final harness link as an Android AArch64 ELF; symbols and actual native write instructions are present. No Android execution.
- **NOT RUN**: full upstream runtime, device/IRQ/DMA scheduling or rasterization/presentation, any commercial title, handset and frame-rate measurement.

## Source and license closure

Official repository: [PS2Recomp immutable pin](https://github.com/ran-j/PS2Recomp/tree/d21b8ac6cdb50e76e9f5417619cc07d5b4b4dac9). Only five text blobs needed by this one translation unit, including the root [GPL v3 LICENSE](https://github.com/ran-j/PS2Recomp/blob/d21b8ac6cdb50e76e9f5417619cc07d5b4b4dac9/LICENSE). One downloaded directly at the fixed raw URL, four recovered from previously checked W8 pin. Every blob verified against exact existing Git tree size and SHA-1 using the Git blob header; disk SHA-256 independently calculated. Manifest `source-manifest.json` 1,578 bytes, SHA-256 `0f99aad9bee4100ebb599b3b4f3c9a8e2102460d738ec38d9c1a0eb5a2148931`. Existing pinned tree SHA-256 `69519e2954b273f3156b26bf93ff714a32195a694b6363d4158aa0ca0392cbca`. Post-host and post-ARM64 verification passed on all five files (83,693 total bytes), exit 0. No changes to stock source.

| Exact upstream path | Bytes | Git blob SHA-1 | SHA-256 |
|---|---:|---|---|
| LICENSE | 34903 | d2b23397c559f3bc9b86f916a365706a85f85a9b | 831e92808eb553250066261a1387a9323cbf300d4559a41f2c71fd3712bdb44a |
| ps2xRuntime/include/types.h | 781 | f4a2e60819247ceb4cb7be35a361262c1a76b20d | 10f700d3a794b629aadde9e5af8eb04f2038c2c66b94a065971369621d9aa1d0 |
| ps2xRuntime/include/runtime/gs/ps2_gs_memory.h | 16322 | b27b099475ec660036793f6a17a585d6ca1fd56f | 159b1db71300c1e455071a52f05e109235084430266d5cb70da3adbc6bbaef6f |
| ps2xRuntime/include/runtime/gs/gs_texture_page_cache.h | 7729 | 7397a14e65a39e488230f4330564881e730efdc4 | a8cce092206c55d6bd599e92bc37edd46a66ed3a549ae09c5f14fa13f19d25dc |
| ps2xRuntime/src/lib/gs/ps2_gs_memory.cpp | 23958 | e69e2f0e72c279e972a3a30dadb811c6fb7ac6c8 | 52877ddd16c5273208b7afd82a71703067c431c7a2a03231dff6dbc6c6d69e60 |

The one new acquisition was [official raw GS memory implementation](https://raw.githubusercontent.com/ran-j/PS2Recomp/d21b8ac6cdb50e76e9f5417619cc07d5b4b4dac9/ps2xRuntime/src/lib/gs/ps2_gs_memory.cpp). The source closure is only standard library headers and the three stock headers above. All acquired text, test harness, complete command arguments, logs and executable files remain in project-local ignored `toolchains/upstream-lab/w9/`. Do not distribute compiled GPL-covered combined binaries without applicable source/notices review. No game-derived symbol database, precompiled game component, ISO, BIOS, commercial executable/audio, title save, external asset or device was accessed. This authored report is A6's only public allowlist file.

## Fixture/oracle and coverage

The local harness uses independently authored bit-permutation address arithmetic and bit-wise little-endian reads/writes, not calls to upstream address APIs to generate expected bytes. Format facts were cross-checked against a distinct primary software reference, [PCSX2 pinned GSTables.cpp swizzles](https://github.com/PCSX2/pcsx2/blob/1ea747fccc0cda0cf609b26b0ece8639674e0eee/pcsx2/GS/GSTables.cpp) and [GSLocalMemory.h address XOR](https://github.com/PCSX2/pcsx2/blob/1ea747fccc0cda0cf609b26b0ece8639674e0eee/pcsx2/GS/GSLocalMemory.h). Its GPL-3.0-or-later source is consulted as a primary implementation, not compiled/linked here. No table/code copied from PCSX2 into the tracked toolkit. The bit-level oracle is an original local test and software-reference comparison, not independent physical hardware validation.

For each format, the 4 MiB byte buffer is initialized with a reproducible authored pattern; separate expected array receives each independently addressed write. Per-format tests cover every pixel in a page in three configurations: base 0, base 31 (unaligned non-depth) / base 32 (depth), base 16352 (last aligned page). Width 4 (64-pixel units); each includes adjacent/cross-page coordinates and wrap cases, raw complete 4 MiB byte comparison after phases, 64-byte prefix/suffix guards, direct reader, cached read and pre-resolved fetcher; target offsets checked for eight drawable color/depth modes. Quad fetch tests exercise neighbors within a page, block boundary, page boundary and noncontiguous coordinates, compare all four independent values and exact read tracking. 24-bit writes preserve alpha, 4-bit writes preserve other nibble, high indexed formats preserve unaffected color bits. Separate cache tests cover live read, snapshot-before-write, stale versus current data, restoring live cache, wraparound copy-on-miss ranges, and unknown PSM behavior. Tests deliberately use valid mapped host memory and bounded coordinates; no claim of robustness to arbitrary pointers or untrusted runtime calls.

| Valid format | Host assertions per run |
|---|---:|
| CT32 | 49445 |
| CT24 | 49445 |
| CT16 | 98597 |
| CT16S | 98597 |
| T8 | 147701 |
| T4 | 295157 |
| T8H | 37109 |
| T4HL | 37109 |
| T4HH | 37109 |
| Z32 (aligned base) | 49445 |
| Z24 (aligned base) | 49445 |
| Z16 (aligned base) | 98597 |
| Z16S (aligned base) | 98597 |
| Additional cache / unknown-format checks | 26 |
| **Total** | **1146379** |

Observed stock unknown PSM 3 returns zero from generic single/quad read dispatch, a null target offset; validity helper rejects it. These zeros are not validated format support. A higher-level integration must validate format/address bounds before dispatch and must not equate fallback zero with successful operation. No rasterizer, VRAM upload engine or GS presentation is linked. This verifies only memory addressing, storage and selected cache behavior using source-level, CPU device emulation.

## Actual native host build and test

LLVM-MinGW UCRT x86_64 clang 23.1.4, command (paths relative to ignored staging): `x86_64-w64-mingw32-clang++ -std=c++20 -O2 -Wall -Wextra -static -Wl,--no-insert-timestamp -I src/ps2xRuntime/include src/ps2xRuntime/src/lib/gs/ps2_gs_memory.cpp gs_memory_harness.cpp -o gs_memory_host_final.exe`. Actual build exit 0, warnings in stock header/source (unsupported enum branches and unused variables/parameters), no compilation errors. The first runner compiled exit 0 but failed an erroneous harness expectation: exact diagnostic `FAIL check=16474 quad last page differs`, exit 1, independently rerun old executable with same failure. The cache tracks a **byte-addressed page base**, not a page index (Resolve calculates pageBase and passes it to NoteRead). Corrected only oracle units, retaining exact page assertion, and removed an unused harness helper. Source never changed. The first raw failure stderr SHA-256 `08de21c73fa609f8b0b0964839f3ebe60034429f669e361777c6116ca9569d30`.

Final original harness: 11,757 bytes SHA-256 `5a71be1a196ed1263dc5382331b4a6665e7153e9a89a46309f345353c186724a`. Final host executable 1,495,552 bytes SHA-256 `6301972fbb028cb9fab9b15182af9013f478e64826ce5db40654b6571a6e57fe`, PE/COFF AMD64 (`llvm-readobj --file-headers` exit 0); `llvm-nm -C` exit 0, native text symbols including InitLookupTables 0x140001470, ReadTexture 0x140001a20, TextureQuadFetcher 0x140002570, WriteCT32 0x140005d30, ReadCT32 0x140006290.

Two independently started final host processes (and one preceding interactive run) exited 0 and printed `PASS 1146379/1146379 checks`. Two captured raw stdout files byte-identical, 336 bytes each SHA-256 `43c9d84c4d34acb3bdacc75a196ba143ae416814f802a79d062cdc7f25e156b2`; both stderr 0 bytes. Deliberately flipping one expected CT32 bit in a separate negative oracle run produced actual 1256521891, expected 1256521890, exact `FAIL check=1 deliberately mutated oracle`, exit 1 (106 stderr bytes SHA-256 `da15ce111e9213fe98fe821891a712970bb315783f291e396121e7d0e5bf8d8d`). This shows the test rejects mismatched state without substituting a return-success stub. Host evidence JSON 1627 bytes SHA-256 `b87530eae3042262c9470085e19c77c753dc9221440efdd270c52503719ae2cc`.

## Explicit reference discrepancy: unaligned depth-base

The stock memory header calculates pixel address by adding the base-block offset and selected pre-swizzled depth block. The implementation defines depth tables whose local color-block IDs differ by XOR 24. In contrast, the pinned PCSX2 GSOffset helper applies XOR to the **final** block/pixel address after adding the base. The approaches agree for page-aligned base (base multiple of 32), but not necessarily arbitrary depth texture base. For a fixed block base 8, width 2, x=0, y=0, independently calculated final-XOR reference block is (8 + 0) XOR 24 = 16, byte 4096; stock local-XOR interpretation yields block 8 + 24 = 32, byte 8192.

Separate explicit `--depth-crosscheck` host process reports all four mismatches, including an actual memory write to a zero-filled buffer. Each Z32, Z24, Z16 and Z16S reports stock offset 8192 and first changed byte 8192 against final-XOR reference 4096. Final literal `depth comparison failures=4/4`, process exit 3, stdout 416 bytes SHA-256 `ba2c44281efeccfd63c9336f4216126ece0fa3bef680c4a9c478911f9f4e5650`. This is a real failed crosscheck, not included in the 1,146,379 passing bounded tests. It does not prove which implementation matches hardware for all legal uses. Require actual legal hardware-compatible format/reference investigation for nonaligned depth textures before claiming those paths supported. Keep stock sources unmodified and don't use this result as a stock/runtime correctness guarantee. Core A6 task (stock component native execution evidence) completed notwithstanding this specific unresolved compatibility gate.

## Android ARM64 cross-build only

Same exact source manifest and harness hash compiled with project NDK r28c clang 19.0.1: `clang++ --target=aarch64-linux-android28 -std=c++20 -O2 -fPIE -pie -static-libstdc++ -Wl,-z,max-page-size=16384 -I src/ps2xRuntime/include src/ps2xRuntime/src/lib/gs/ps2_gs_memory.cpp gs_memory_harness.cpp -o gs_memory_arm64`. Actual compile/link exit 0; warnings retained, no errors. ELF is 5,794,424 bytes SHA-256 `a47fd757fed11af8a65987117b6e5b38aa7697a9c162343b761ca3914deb8a51`. `llvm-readelf -h -l -d` exit 0: ELF64 little-endian AArch64, DYN PIE, entry 0x3f9a0, Android linker64 interpreter, dependencies libm.so/libdl.so/libc.so. `llvm-nm -C` exit 0 shows actual native text symbols InitLookupTables 0x3faa0, ReadTexture 0x3fe74, TextureQuadFetcher 0x40700, WriteCT32 0x435f4, ReadCT32 0x43994. `llvm-objdump -d --disassemble-symbols=_ZN5GSMem9WriteCT32EPhjjjjj` exit 0, actual AArch64 native instructions include the final store and return, not an interpreter path for this component.

Local evidence hashes: ARM64 headers `2d5b98ac607ac1fd48767f3c344f7b83db465dd663134a2e427fda61beaea511`, symbol report `5bdc66e337503267fc4fb3ded9a47678cc1e3358728d7fb00120a77cee87f98f`, selected native disassembly `68279f8d3ebd49381949ee0c2003494566a0e45027b8203a765f7c1c55068b2d`. All source files rehashed after this cross-build. This is a local standalone ELF, not an APK, never run or installed on a handset. No FPS/thermal/retail compatibility conclusion. Next meaningful gate: authorized ARM64 run of the bounded test and independently resolve the unaligned depth-base discrepancy; integrate an actual GS state/raster/device path with independently generated pixels separately. The full upstream runtime is not built or executed in W9 A6.
