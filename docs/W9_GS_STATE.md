# W9 A4 - transactional GS primitive assembly (synthetic subset)

## Result

PASS (isolated Windows x86_64 native implementation and tests). This is an
original, packet-local primitive assembler taking the successful parsed
metadata/records from the W8 GIF parser. It is not a complete GS, GS driver,
rasterizer, EE/VU runtime, or a replacement for the renderer. No retail image,
game asset, game save, Android device or ADB was opened. Existing GIF parser
files are unchanged; W9 A4 is not linked into the APK or AOT pipeline.

## Reference basis

Public primary implementation references were checked at immutable
PS2SDK revision 88b94d2e9f33ac94eaa78cff827dcd7b7502bb8c on 2026-12-29:

- [GS general-purpose register definitions](https://github.com/ps2dev/ps2sdk/blob/88b94d2e9f33ac94eaa78cff827dcd7b7502bb8c/common/include/gs_gp.h)
  and [libgs register structures](https://github.com/ps2dev/ps2sdk/blob/88b94d2e9f33ac94eaa78cff827dcd7b7502bb8c/ee/libgs/include/libgs.h)
  independently establish the packed bit positions of PRIM, RGBAQ and XYZ.
- [Primitive definitions](https://github.com/ps2dev/ps2sdk/blob/88b94d2e9f33ac94eaa78cff827dcd7b7502bb8c/ee/draw/include/draw_primitives.h)
  establish IDs for point, line, triangle and other explicitly excluded types.
  [Draw packet construction](https://github.com/ps2dev/ps2sdk/blob/88b94d2e9f33ac94eaa78cff827dcd7b7502bb8c/ee/draw/src/draw3d.c),
  [REGLIST definitions](https://github.com/ps2dev/ps2sdk/blob/88b94d2e9f33ac94eaa78cff827dcd7b7502bb8c/ee/draw/include/draw3d.h)
  and the [cube example](https://github.com/ps2dev/ps2sdk/blob/88b94d2e9f33ac94eaa78cff827dcd7b7502bb8c/ee/draw/samples/cube/cube.c)
  demonstrate canonical PRIM/RGBAQ writes followed by ordered RGBAQ/XYZ2
  vertex records. [License](https://github.com/ps2dev/ps2sdk/blob/88b94d2e9f33ac94eaa78cff827dcd7b7502bb8c/LICENSE):
  Academic Free License 2.0.
- [Sony Computer Entertainment Europe developer note, Mark Breugelmans
  (2001-2004), examples on pages 2 and 5](https://ps2-linux.tensioncore.com/download/p2lsd/32bit_colour_channel_shifting.pdf)
  shows direct GS XYZ2 coordinate writes expressed in sixteenth-pixel units
  and RGBAQ bit-pattern usage. Copyright SCEE/author retained, reference
  facts only; no text, diagrams, implementation, or code copied.
- Independent public emulator implementation witness at pinned PCSX2 revision
  1ea747fccc0cda0cf609b26b0ece8639674e0eee:
  [GSRegs.h](https://github.com/PCSX2/pcsx2/blob/1ea747fccc0cda0cf609b26b0ece8639674e0eee/pcsx2/GS/GSRegs.h)
  and [GSState.cpp](https://github.com/PCSX2/pcsx2/blob/1ea747fccc0cda0cf609b26b0ece8639674e0eee/pcsx2/GS/GSState.cpp)
  distinguish direct PACKED register handlers from canonical A+D and
  REGLIST writes; source headers GPL-3.0-or-later. No source, binaries or
  implementation fragments were imported or linked.

This is evidence from public development documentation and primary source,
not a physical GS behavior measurement. The stricter policies below are
deliberate synthetic fixture contracts, not claims about hardware treating
reserved bits or incomplete queues identically.

## Supported profile

API: `runtime/graphics/gs_state.hpp`, `compat::gs::assemble(const gif::Result&,
Limits)`. Accepts one complete EOP-terminated result of `gif::parse_packet`.
A caller must supply an immutable valid C++ result object. Metadata shape is
independently checked, including active raw tag fields, exact ordered
offsets/ranges, expected record and payload sizes, descriptor/record-kind
agreement, high word, A+D address, NREG=0 expansion, EOP and final consumption.
This is consistency checking; the object is not a cryptographic proof of
where its raw field values originated. Caller does not supply raw host
pointers for writes.

Supported register writes are canonical 64-bit A+D (PACKED descriptor 0xe)
and REGLIST words:

| Register address | Accepted bits / interpretation |
|---|---|
| 0x00 PRIM | primitive ID 0-2, shading flag IIP bit 3; bits 4-10 must be zero (untextured, unfogged, unblended, no alternate context or other flags); bits 11-63 rejected |
| 0x01 RGBAQ | R 0-7, G 8-15, B 16-23, A 24-31, Q raw 32-63 |
| 0x05 XYZ2 | X 0-15, Y 16-31, Z 32-63; full unsigned coordinate bits retained |
| 0x7f A+D NOP | data ignored; register identity must still be canonical |

Active PACKED PRE supplies a PRIM write before that tag's records, subject to
the same primitive validation. GIF descriptor 0xf NOP is accepted and ignores
payload values. Empty tags and odd REGLIST padding have no register effects.
The packet-local latches persist across its tags. PRIM and RGBAQ must both
have been explicitly written before any XYZ2. There is no assumed reset
color, no persistent state between `assemble()` calls, and no PRMODE/override
state; direct PRIM control is the only supported profile.

Every accepted XYZ2 captures the currently latched RGBAQ and generates a
raw vertex in input order. No FP conversion of Q (including arbitrary NaN
payloads), perspective divide, viewport offset, normalized color/alpha,
clipping, culling, interpolation or depth operation occurs.

Only complete point (ID 0, one vertex), line list (ID 1, two vertices per
line), and triangle list (ID 3, three vertices per triangle) are supported.
Completed primitives consume their respective list entries, retain the
exact PRIM word and IIP bit as metadata, and zero all unused vertex slots.
Both flat and Gouraud flag values are retained without actual shading.
Repeated PRIM writes are accepted at complete list boundaries. A PRIM write
with a partial primitive in progress, or ending at EOP with an incomplete
primitive, fails rather than claiming to reproduce real GS queue-reset
behavior. Line strips, triangle strips/fans, sprites, type 7, non-profile
PRIM flags, packed register lane conversion/ADC, XYZ3/XYZF2, unsupported
registers, IMAGE and VRAM transfers all fail closed.

## Bounds and atomicity

Hard maximums are the GIF parser's 1 MiB consumed span, 4096 tags, 65536
records, plus 12288 captured vertices and 4096 completed primitives. Optional
limits may only lower these. Zero limits reject the first corresponding
operation or oversized input; no multiplication is based on unchecked
metadata. Tag NLOOP is 15 bits, effective NREG at most 16, with record count
at most 524272 before the stricter parser-result budgets. All size/offset
additions use bounded cursor/remaining checks and those architectural caps.

A result rejected by W8 reports INPUT_REJECTED and its upstream error offset.
Malformed result-object shape and invalid record metadata have separate
failure codes; unsupported format, GS register, primitive mode or flags,
missing latches, incomplete list, over-budget work and allocation errors
are distinguished. The assembler validates limits and packet envelope,
then walks tags and records in packet order. No input is changed. A failure,
even after previously completed primitives, returns no primitive list,
zero vertex count and default latches. The error offset is the failing
tag/record position or the packet end for a final incomplete list. Memory
allocation failure is a separate error and does not leak partial state.

## Native test evidence

Base revision: 484aff1eeb8e9ff405a544f593e7d9c04b0bae06. Actual Windows
x86_64 compiler: pinned LLVM-MinGW 20261020 UCRT clang 23.1.4 (LLVM commit
7a941dfb2877a0b8cf30323fefa85ad019e0b0f5), target x86_64-w64-windows-gnu.

Reproducible targeted command, from the project root (output path must
be in the ignored build-tools directory):

```powershell
$compiler = 'toolchains/host-only/llvm-mingw-20261020-ucrt-x86_64/bin/x86_64-w64-mingw32-clang++.exe'
& $compiler -std=c++17 -O2 -Wall -Wextra -Wpedantic -Werror -static '-Wl,--no-insert-timestamp' -o '<ignored build-tools output>/gs-state-test.exe' runtime/graphics/gif_packet.cpp runtime/graphics/gs_state.cpp tests/gs_state_test.cpp
& '<ignored build-tools output>/gs-state-test.exe'
```

Final isolated compile exit 0; llvm-readobj header verification exit 0,
Arch x86_64 and IMAGE_FILE_MACHINE_AMD64 (0x8664). Executable 1,583,104 bytes,
SHA256 8eb39f618736d5201c4a81d97796062645bfb22960c1dc60453fdb50e62dfc8b.
Two actual independent invocations exit 0 each, identical output:

```
W9 GS synthetic primitive assembly: 2734/2734 PASS
```

This counts individual assertions, not individual test programs. Cases cover:
golden raw 64-bit register words and decoded fields, arbitrary Q bits and
extreme XYZ ranges, exact multi-primitive and per-vertex order, A+D and
REGLIST interop, PRE, NOP, zero-loop, NREG=0, record padding, same-mode lists,
mode changes, packet-local state, unsupported modes/flags/registers,
forged tag/record offsets/counts/descriptors/kinds, malformed complete packet,
later error atomicity, incomplete primitives, zero/lowered/excessive budgets,
actual hard primitive and vertex-limit sizes plus one beyond each, and 128
deterministically authored multi-list test streams. All cases use original
synthetic words, not real game content.

Evidence retained locally in ignored
`build-tools/w9-a4-gs-20261229-191355-152/evidence.txt` and its compiled
test executable. The initial narrower native test pass was 2703/2703 twice;
final expanded suite is the 2734/2734 result above.

File identities from disk after final native testing (SHA256, file bytes):

- `runtime/graphics/gs_state.hpp`: 6b4c582c159e684dbc08f736734d51a90850ca55195584e4c436ffb38f236994 (2483)
- `runtime/graphics/gs_state.cpp`: 3094f7349267413022e04a10010946241ed406f93359f16e54ab99029cdfb96c (10603)
- `tests/gs_state_test.cpp`: 0cfcab6a42f175c11e85fcf5a6274adb26e58460b526a769c9d0682bf8c70d47 (19739)

ARM64 execution, Android integration, real GS rendering, runtime graphics
behavior, GT4 compatibility and FPS: NOT RUN / not established.
