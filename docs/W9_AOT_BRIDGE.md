# Wave 9: opt-in synthetic AOT to guest HLE and GIF bridge

## Boundary

This is a test-harness integration of W6/W8 original, isolated modules with
the existing authored synthetic AOT executor. It is **not** emulation of the
PS2 BREAK exception, a BIOS/EE/IOP syscall ABI, a device driver, a commercial
title loader, or GS rendering. No retail input, ISO, save, game assets, network
or host file API is used by the bridge. No phone, install, or FPS measurement
is part of this checkpoint.

The fixture builder accepts the optional, exact case-sensitive field
`"bridge_mode":"synthetic-host-services-v1"`. The mode is copied to that
entry in the fixture manifest, and the translator propagates it to the
translation manifest. Absence means disabled; explicit null, another type,
another string, or an unknown field is an error. Required manifest fields
and digest/initial-register formats are validated; stale derived products
are invalidated before attempting a build/translation as before. The
manifest is local generated metadata, not an authenticated claim about an
ELF or game image. The bridge is never inferred from an ELF word; enabled
mode must be explicit in the input manifest. Only canonical limited synthetic
ELFs are accepted by this pipeline.

## Fixture-only dispatch contract

Two original harness marker words are mapped to fixed emitted C++ calls
only when this mode is present:

| Marker word | Emitted operation | Inputs | Results |
| --- | --- | --- | --- |
| `0x03fffe0d` | HARNESS_HLE | r4 = request guest address; r5 = reply guest address | r2 = GuestCode; r3 = service Status |
| `0x03fffe4d` | HARNESS_GIF | r4 = packet guest address; r5 = byte length | r2 = GIF Status; r3 = record count on success, otherwise zero |

These exact words have a BREAK function encoding, but their opted-in
meaning is deliberately nonarchitectural. Without mode both words are
`UNSUPPORTED_SPECIAL`, exactly like other unsupported SPECIAL functions.
Every other BREAK word and syscall remains unsupported in either mode.
No existing instructions' decoder or emitter semantics change.

Each translated enabled fixture creates one fresh W6 Runtime before its
first instruction. It mounts exactly one immutable virtual blob,
`fixture.bin`, with bytes `41 4f 54 09`; the clock starts at zero and input is
uninitialized. This state survives all bridge calls in the same fixture and
is not shared across fixtures. Mount/enable internal failures are explicit
harness faults. Legacy fixtures and static rejections never construct or
mount a service Runtime.

The HLE adapter invokes W8's `invoke_guest` on the actual 4096-byte State
memory at guest base 0x00200000. It uses the W8 40-byte LE request and 64-byte
LE reply. It does not cast a guest address to a native host pointer or allow
host file paths. The underlying transactional bounds, canonical argument,
overlap and service status checks remain unchanged. Successful HLE writes
to guest memory are visible to later translated CPU loads; failures do not
mutate memory and return both numeric statuses for guest code to inspect.
Host-only clock/input injection remains unavailable to guest calls.

GIF dispatch validates the full unsigned 64-bit guest span before doing
pointer arithmetic, with no scalar load alignment requirement. A guest
span outside the mapped window, including unsigned overflow/oversize, returns
r2=0x100 and r3=0 without invoking the parser. Empty spans at the inclusive
mapped endpoint are valid extents; the parser returns its own empty status.
Valid spans are passed to the W8 read-only strict GIF parser. r2 is the
parser Status enum ordinal and r3 is its record count only on success.
No bytes, GS state, geometry, DMA, VRAM, or rendering are generated/changed.

Both markers are charged one ordinary instruction tick before the call.
They are forbidden in any static control-transfer delay slot, including a
likely branch whose condition would annul the slot. Fault reason
`HARNESS_IN_DELAY_SLOT` is attached to the slot PC with zero executed steps,
no initialized service Runtime and no changed guest state. Untaken likely
branches with ordinary instructions still retain the exact W8 behavior.

## Verification

- Targeted Python source/adversarial suite:
  `python -B -m unittest discover -s tests -p test_aot_adversarial.py -k bridge -v`
  executed 3/3 tests PASS, exit 0, 14.895 seconds. Verified exact opt-in
  words, negative BREAK/syscall words, emission order and per-fixture setup,
  regular and likely delay restrictions, manifest/digest schema mutations,
  null/bool/array/unknown mode and misspelled keys, stale artifact invalidation.
- Independent baseline comparison loaded the prior committed translator
  `484aff1eeb8e9ff405a544f593e7d9c04b0bae06` and its 179 fixture JSONs via
  read-only Git objects, deriving only input registers/memory/words (not
  expected outputs). For each index and ID, old/new direct emit function
  body and manifest entry matched exactly: 179/179, including 136 translated
  and 43 rejected, exit 0. The shared runtime preamble changes; this equality
  is not a substitute for a fresh native oracle.
- The pinned host x86_64 compiler ran C++17 `-fsyntax-only -I runtime` on a
  tiny generated one-fixture source containing both harness markers and a JR
  exit. Exit 0. This is a syntax/type check only, not link or execution.
- After the independent W9 fixture corpus was frozen, the full adversarial
  suite `python -B -m unittest discover -s tests -p test_aot_adversarial.py -v`
  executed 12/12 tests PASS, exit 0, 28.224 seconds. This includes the exact
  192 fixture generator/manifest count boundary and the 193-entry rejection.
- Independently checked all 192 current authored inputs against actual
  translator static outcomes: 145 translated, 47 rejected with matching
  diagnostic/PC; mode absent 136 translated / 45 rejected; mode present 9
  translated / 2 rejected. Mount source appears once per enabled translated
  function only, never in rejected or legacy functions. Exit 0. Runtime
  states are not established by these static checks.
- Full actual generated native/Android execution remains orchestrator-owned.
  Host and Android builds must link original W8 guest_bridge, services, and
  gif_packet implementation and include their headers; the old report schema
  and maximum 192 fixtures remain unchanged, preserving the 2 MiB report cap.
