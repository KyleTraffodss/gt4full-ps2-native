# W8 A6 — bounded synthetic GIF packet inspection

## Scope and provenance

Standalone original C++17 metadata parser, not a GS implementation. It accepts
only an exact EOP-terminated byte span supplied by a trusted synthetic fixture
caller. The parser does not create a GPU context, process DMA/VIF/path
arbitration, run games, alter GS state, convert vertex/texture formats, perform
VRAM transfers, generate interrupts, or render. There is no integration into
the Android app or CPU AOT runtime in W8 A6. No retail images, code, assets or
saved games were accessed.

Public, primary implementation references were verified on 2026-12-29 (HTTP
200, immutable revisions; implementation/SDK evidence, not a silicon
measurement):

- PS2SDK 88b94d2e9f33ac94eaa78cff827dcd7b7502bb8c:
  [GIF tag/descriptor layout](https://github.com/ps2dev/ps2sdk/blob/88b94d2e9f33ac94eaa78cff827dcd7b7502bb8c/common/include/gif_tags.h),
  [GS address identities](https://github.com/ps2dev/ps2sdk/blob/88b94d2e9f33ac94eaa78cff827dcd7b7502bb8c/common/include/gs_gp.h),
  [PACKED and REGLIST construction](https://github.com/ps2dev/ps2sdk/blob/88b94d2e9f33ac94eaa78cff827dcd7b7502bb8c/ee/draw/src/draw3d.c),
  and [IMAGE construction](https://github.com/ps2dev/ps2sdk/blob/88b94d2e9f33ac94eaa78cff827dcd7b7502bb8c/ee/draw/src/draw.c).
  The upstream [license](https://github.com/ps2dev/ps2sdk/blob/88b94d2e9f33ac94eaa78cff827dcd7b7502bb8c/LICENSE)
  is Academic Free License 2.0. Public definitions and packet sizing behavior
  were used for factual hardware-format reference.
- PCSX2 1ea747fccc0cda0cf609b26b0ece8639674e0eee:
  [GSRegs.h](https://github.com/PCSX2/pcsx2/blob/1ea747fccc0cda0cf609b26b0ece8639674e0eee/pcsx2/GS/GSRegs.h)
  provides an independent implementation witness for the zero-loop short
  circuit, effective sixteen-register encoding, reserved descriptor and raw
  A+D layout. [GSState.cpp](https://github.com/PCSX2/pcsx2/blob/1ea747fccc0cda0cf609b26b0ece8639674e0eee/pcsx2/GS/GSState.cpp)
  corroborates PRE only for PACKED and separate REGLIST/IMAGE paths. Its
  source header is GPL-3.0-or-later. The project did not import or link these
  sources or any third-party binary; the parser, tests and strict subset
  control flow are original.

## Contract

API: runtime/graphics/gif_packet.hpp, implementation:
runtime/graphics/gif_packet.cpp, namespace compat::gif. Result contains status,
error offset, consumed bytes, raw tag metadata and raw payload records. Caller
owns a valid readable input span. Host pointer need not be aligned; bytes are
decoded explicitly as little-endian. Whole span must consist of 16-byte units.
Input is not modified. A success consumes the entire span through EOP;
multiple primitive tags before EOP are supported. Any failure returns
consumed=0 and no tags or records, including a failure in a later primitive.
Allocation failure returns a distinct error rather than exposing partial
state.

GIFtag layout, from public SDK definitions:

| Low word bits | Field |
|---|---|
| 0–14 | NLOOP |
| 15 | EOP |
| 16–45 | unused in this parser's strict active-tag profile |
| 46 | PRE |
| 47–57 | PRIM |
| 58–59 | FLG |
| 60–63 | NREG |
| High 64 bits | Ordered four-bit register descriptors; low nibble first |

NLOOP=0 consumes only its header; all fields except EOP are ignored regardless
of raw FLG, PRE or descriptor bits. Effective format is empty, and raw bits
remain visible as metadata.

Nonempty tags:

| FLG | Record count | Payload bytes |
|---|---:|---:|
| 0 PACKED | NLOOP × effective NREG | records × 16 |
| 1 REGLIST | NLOOP × effective NREG | ceil(records / 2) × 16 |
| 2 IMAGE | NLOOP | records × 16 |
| 3 | explicitly unsupported for this subset | rejected |

NREG zero expands to 16 only for PACKED and REGLIST. Odd REGLIST payloads
include a final unused 8-byte alignment half; it is consumed but not a record.
IMAGE ignores NREG, descriptor nibbles and PRE; its 128-bit raw words are
labeled with nominal HWREG (0x54) identity without actual VRAM access.
PRE/PRIM are effective request metadata only for active PACKED; they are not
applied to state.

The descriptor identities 0x0–0xa, 0xc and 0xd are accepted in PACKED and
REGLIST. Descriptor 0xf is a no-operation slot; it consumes its payload and
retains raw bytes but provides no GS address. PACKED 0xe is A+D with raw value
in the first 64 bits and one-byte register address in the second. REGLIST A+D
and active descriptor 0xb are unsupported. Unused descriptor nibbles beyond
NREG are ignored. The GS address whitelist uses known general-purpose register
identities, including primitive, texture, testing, frame/Z and transfer
control metadata plus documented A+D NOP 0x7f. Arbitrary external/unknown
addresses are rejected.

The names/numbers are **nominal identities**, not decoded GS writes. PACKED
RGBA/STQ and vertex/ADC-dependent drawing behavior, for example, would require
a later actual conversion/state stage. An A+D event for a known address does
not imply hardware-safe register values or implemented rendering. No
register-field semantic validation beyond tag and address structure is
claimed.

Canonical policy distinction: this subset requires active tag unused bits
16–45 and A+D high word bits 8–63 to be zero. Those fields can be discarded
by real hardware/other implementations, so this is a fail-closed inspection
profile rather than a universal GIF validator. The code recognizes PS2SDK's
A+D NOP address 0x7f; PCSX2 also exposes 0x0f as a no-op identity. The 0x0f
A+D alias is deliberately unsupported here until its behavior is established;
the separate GIF descriptor 0xf is supported. FLG 3/IMAGE2 is also explicitly
unsupported for nonempty tags.

Bounds: hard 1 MiB byte span, 4,096 tags and 65,536 output records per packet.
Optional caller limits can only lower these. The largest architectural
NLOOP*NREG is 32,767*16=524,272, so even maximum unbounded PACKED size fits
32-bit arithmetic (8,388,352 bytes). Actual record budget and input remaining
length are checked before payload reads; 16-byte aligned progression ensures a
complete header. The output vectors are bounded by record/tag count plus
allocator implementation overhead. Oversized caller limits, null/empty input,
partial quadwords, reserved active fields, unsupported mode/descriptor/address,
missing payload/EOP, trailing qwords and allocation errors have explicit
status identities. A payload error offset identifies the rejected payload
start/address; a descriptor error identifies the descriptor word. Budget
errors identify the responsible tag or byte-budget start. Partial-qword
errors report the first incomplete qword offset.

## Actual W8 A6 verification

Revision baseline 9a43c31430bb818ac889a8ef16a178d2c77f59d7, three new source/test
files (A6 ownership). Isolated Windows x86_64 host test with the already pinned
LLVM-MinGW environment (no SDK download, phone or full project build). From
project root, the actual invocation was equivalent to:

    & toolchains/host-only/llvm-mingw-20261020-ucrt-x86_64/bin/x86_64-w64-mingw32-clang++.exe -std=c++17 -O2 -Wall -Wextra -Wpedantic -Werror -static runtime/graphics/gif_packet.cpp tests/gif_packet_test.cpp -o <fresh-ignored-output>/gif-packet-test.exe
    & <fresh-ignored-output>/gif-packet-test.exe
    & <fresh-ignored-output>/gif-packet-test.exe

Compile exit 0, native run 1 exit 0, native run 2 exit 0. Identical stdout:

    PASS 6699/6699 synthetic GIF assertions (2048 deterministic malformed-span trials)

Coverage: hardcoded PACKED golden header and register order, raw data
identity, PRE/PACKED-only, unaligned host pointer, odd/even REGLIST
padding, mixed REGLIST/IMAGE framing, image raw data, zero-loop ignored
fields, NREG=0, all 16 descriptors in both active register formats, A+D
address restrictions, truncated payloads/each byte-length prefix of a fixture,
later-tag failure atomicity, max NLOOP, exact/exceeded byte, tag and record
limits, malformed-span deterministic fuzz with input immutability and no
partial output checks. The assertion count includes checks within 2,048
fixed-seed trials, not 6,699 independent game or hardware tests.

Artifact (ignored local, not distributed): build-tools/w8-a6-gif-20261229-185524-069/gif-packet-test.exe, 1,548,288 bytes.
SHA256 f40aae96354520fa3bea524f8808803c38f8684cd56a305f5affafa888e7d8e0.

Source SHA256:
- runtime/graphics/gif_packet.hpp f270a347ddc611b67e2f28c78657a36a1083029851a9bf9ecca9ccf3d78229aa
- runtime/graphics/gif_packet.cpp 0181f64c36343a78155aa0595a4a8c180bdf5283b59ff39d3e9c9ce2b36cc6b4
- tests/gif_packet_test.cpp 76d2f633712875d763981fcad1d11c38a73f1a219973ece5c5cd830a210b55e1

Result: **PASS** standalone x86_64 native synthetic packet inspection and
adversarial structural checks. ARM64 execution, sanitizer instrumentation,
actual PS2 GS behavior and integration are **NOT RUN**. Retail game boot,
graphics rendering, performance/thermal and compatibility remain unverified.
