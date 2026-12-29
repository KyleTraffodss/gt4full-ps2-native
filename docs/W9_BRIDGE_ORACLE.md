# W9 A2 — independent synthetic AOT bridge oracle

Baseline: 484aff1eeb8e9ff405a544f593e7d9c04b0bae06. Ownership:
13 original authored synthetic JSON fixtures A60–A64 and
tests/test_aot_fixtures.py. All 179 existing JSON fixtures are unchanged
byte-for-byte (aggregate verified below). No commercial content, real saves,
retail ISO, actual PS2 services, or third-party assets used.

## Frozen nonarchitectural contract and derivation

This wave opts authored fixtures into a deliberately nonarchitectural host
service harness. The exact JSON opt-in is
`"bridge_mode": "synthetic-host-services-v1"`; neither marker is supported
without opt-in. Marker words 0x03fffe0d (HLE) and 0x03fffe4d (GIF) are
reserved BREAK encodings used only as fixture-specific synthetic hooks.
They do not emulate architectural BREAK exceptions or a PS2 BIOS/IOP syscall
ABI. An enabled marker executes as one ordinary attempted instruction.
Either marker in a delay slot is statically rejected with
HARNESS_IN_DELAY_SLOT, even if a likely branch would annul the slot.
Whole-program rejection executes zero instructions and changes no initial
state. The rejection PC identifies the offending slot/word, not architectural
exception metadata.

The HLE hook passes r4=request address, r5=reply address and the actual
4096-byte mapped guest memory ([0x200000, 0x201000)) to the W8 guest bridge;
r2 returns GuestCode and r3 returns typed service Status (zero outside
service_error). All failures preserve memory. The fixture-only runtime is
mounted independently for each enabled fixture, with a single immutable
blob fixture.bin (hex 414f5409), initial clock 0 and first allocation ID 1.
The exact 40-byte LE request layout, 64-byte LE reply layout, error order
and code numbers are documented in [W8 guest HLE](W8_GUEST_HLE.md).
The oracle independently constructs requests and literal replies from that
contract, not production translation/runtime output.

The GIF hook passes r4=guest packet address, r5=byte length. On a mapped
extent r2 is parser status ordinal and r3 is total parsed record count on
success, zero otherwise. The fixture adapter returns r2=0x100, r3=0 for
out-of-window spans, with no pointer/length wrapping. Exactly one-past-end
with zero length reaches the parser and returns empty_input=3. The input
remains unchanged. The W8 parsed metadata contract is documented in
[W8 GIF packet inspection](W8_GIF_PACKET.md); this W9 oracle checks parser
status/count, not rendering, register conversion, DMA, VRAM, hardware timing
or GS state effects.

## Thirteen independent fixtures

| ID | Expected status / exact outcome |
|---|---|
| A60_hle_opt_in_required | REJECTED; UNSUPPORTED_SPECIAL at 0x100004, 0 steps; earlier valid DADDIU does not execute. |
| A60_gif_opt_in_required | REJECTED; same policy independently tests the other marker. |
| A61_hle_clock_alias | OK, 3 steps, r2/r3=0/0; unaligned request at offset13 aliases its 64-byte reply, clock=0 and all reply fields zero, surrounding 0xcc unchanged. |
| A61_hle_open_read_roundtrip | OK, 9 steps; real emitted guest LD r8,128(r16) and SD r8,264(r16) carry the returned handle into a second request. Open reply handle=1, value=4. Read asks for eight bytes, receives four and cursor=4; reply count=4. Guest LD r10,400(r16) observes 0xcccccccc09544f41; four unread sentinel bytes retained. r4/r5 final offsets256/320, r2/r3=0/0, r8=1. |
| A61_hle_missing_blob | OK execution, 3 steps, r2/r3=9/7 (service_error/not_found); request and sentinel reply unchanged. |
| A61_hle_host_only_clock | OK execution, 3 steps, r2/r3=6/0 (host_only_service); no clock injection or reply write. |
| A62_hle_request_oob | OK execution, 3 steps, r2/r3=2/0; 40-byte request begins at DATA+4096−39, exactly one byte too long; reply UINT64_MAX also invalid, request error takes precedence. Full memory unchanged. |
| A62_hle_reply_oob | OK execution, 3 steps, r2/r3=3/0; valid clock request and 64-byte reply beginning DATA+4096−63, exactly one byte too long. Full memory unchanged. |
| A63_gif_mixed_packet | OK, 3 steps; unaligned offset3 and length80. PACKED NLOOP=1,NREG=2,A+D plus RGBAQ; REGLIST EOP NLOOP=1,NREG=1,XYZ2 with unused padding. r2/r3=0/3 (2+1 records, not padding), all bytes unchanged. |
| A63_gif_truncated_later_tag | OK execution, 3 steps, r2/r3=13/0 (truncated_payload). First valid tag does not leak a partial count when later tag declares two records but provides one. Full memory unchanged. |
| A63_gif_span_bounds | OK, 8 steps. Mapped address DATA+1 with UINT64_MAX length fails without wrap; ordinary DADDU guest code saves r2/r3 in r8/r9=0x100/0. Then DATA+4096 and length0 reach parser; final r2/r3=3/0; untouched bytes. |
| A64_hle_in_delay_slot | REJECTED; HARNESS_IN_DELAY_SLOT at 0x100008, 0 steps; earlier valid DADDIU does not execute. |
| A64_gif_in_annulled_slot | REJECTED; same slot PC and zero steps even though BEQL r8,r0 would be false (r8=1). |

Nine successful fixture executions (successful or typed-error host service
results) and four explicit static rejections. The existing 179 fixtures
remain exactly 93 OK, 43 intentional faults, 43 explicit rejections.
The full 192-case corpus is therefore 102 OK / 43 intentional faults /
47 explicit translation rejections, or 145 translated + 47 rejected
expected. This reaches the current maximum of 192 fixtures, not a new
unbounded allowance. All 32 represented 64-bit registers and all 4096 mapped
bytes, exact status, fault, fault_pc and attempted instruction count remain
checked by verify_result. No report schema changes.

## Actual isolated oracle verification

From the repository root, without running a native compiler, generated
translator, Android or device test:

    python -B -m unittest discover -s tests -p test_aot_fixtures.py -v

Observed 15/15 tests PASS, exit 0, 20.768 seconds. New independent literal
checks validate both marker policy, wire frame layouts and actual guest
instruction fields, the open/read sequence, typed errors and memory
nonmutation, mixed GIF tag sizes/count, later failure, range boundaries and
annulled static rejection. A further 35 deliberate mocked report mutations
(15 register, 6 status/fault/PC/step, 14 memory) were all rejected.
Mocked report mutation tests establish checker behavior only.

Raw SHA-256 aggregates (sorted ASCII basename + NUL + exact disk bytes +
NUL):
- Preserved 179 files / 107145 bytes:
  d8c778d1675e7664e802d94221650a9fd23a4e8c571dd6095f68b70cd9082788
  (matches W8 recorded aggregate).
- New 13 files / 28229 bytes:
  9de46cb89d3f2fe102a229dabdff41117661cbe5438fa5d2212cf9717f8c3f54.
- All 192 files / 135374 bytes:
  bd8e1046b7b5e065861880cc2ac1157267706eee9c56d49cbf69e01011d9ef0f.
- Independent checker 42946 bytes:
  4b524f9095574863f5dd6d335a6c48df5b1a98a992b6cf2986636379c81bb309.

## Integration acceptance (parent-owned)

Run the actual compiled native suite with all 192 authored fixtures, then
verify the genuine output rather than mock results:

    python -B tests/test_aot_fixtures.py --result <actual-json-report>

Required success: 192 actual fixture states matched independent expected
outcomes. This is not established by the isolated A2 checker tests alone.
The parent owns exact-source integration and native compilation. No device,
ADB, game asset/save, Git commit or push was accessed/performed by A2.
Actual physical ARM64 execution, complete PS2 runtime, GT4 boot, gameplay,
FPS and real custom-save compatibility are not verified by A2.
