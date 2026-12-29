# W7 A4 - Independent scalar HI/LO multiply/divide fixture oracle

## Evidence and scope

This corpus is authored from instruction encoding and independent literal arithmetic, with no game, BIOS, game save, third-party source file, or generated translator output included. No fixture imports production decode, runtime or generated C++.

Primary external behavioral evidence: the public homebrew hardware test repository unknownbrackets/ps2autotests, pinned to commit 97469ffbed8631277b94e28d01dabd702aa97ef3. Its [README](https://github.com/unknownbrackets/ps2autotests/blob/97469ffbed8631277b94e28d01dabd702aa97ef3/README.md) identifies its expected files as results obtained from PS2 tests; see [muldiv.cpp](https://github.com/unknownbrackets/ps2autotests/blob/97469ffbed8631277b94e28d01dabd702aa97ef3/tests/cpu/ee/muldiv.cpp) and [muldiv.expected](https://github.com/unknownbrackets/ps2autotests/blob/97469ffbed8631277b94e28d01dabd702aa97ef3/tests/cpu/ee/muldiv.expected). The test emits raw divide instructions without assembler-inserted zero checks. The published results support low-word operand selection, sign-extension of both result halves (including unsigned operations), explicit multiply GPR destination, signed divide overflow, and zero-divisor handling. We did not run those upstream tests ourselves or import their files. Public PCSX2 [v2.0.2 R5900 implementation](https://github.com/PCSX2/pcsx2/blob/v2.0.2/pcsx2/R5900OpcodeImpl.cpp) independently corroborates the scalar values and move directions. The fixture operands and instruction streams here are independently chosen; third-party observations are cited as reference facts only, not vendored implementation or copied output. No dependency has been added.

Bounded project contract, not an entire R5900: one modeled low-64-bit HI/LO pair, zero-initialized per fixture; no secondary HI1/LO1, 128-bit lanes, MMI, 64-bit multiply/divide, cycle or pipeline timing, real PS2 exception machinery, MMU or game execution. Initial HI/LO zero and static rejection reason strings/PCs are fixture-runtime decisions, not hardware claims. Results are observed through MFHI/MFLO GPR transfers, so no fixture/report schema changes. The fixture checker compares all 32 represented GPRs plus all 4096 mapped bytes, status/fault/PC and exact W7 diagnostic steps. It does not inspect unrepresented HI/LO lanes or prove direct final HI/LO state where no observer instruction executes.

Encoding is independently assembled as rs<<21 | rt<<16 | rd<<11 | sa<<6 | fn (SPECIAL opcode 0). MFHI/MFLO 0x10/0x12 require rs=rt=sa=0; MTHI/MTLO 0x11/0x13 require rt=rd=sa=0. MULT/MULTU 0x18/0x19 require sa=0, allow any rd; DIV/DIVU 0x1a/0x1b require rd=sa=0. Arithmetic selects the low 32 operand bits; both HI/LO halves sign-extend to 64. Multiply writes the same result as LO to nonzero rd, and writes targeting architectural r0 are discarded without suppressing HI/LO side effects. Operand reads precede result assignment even when rd aliases rs or rt. Moves preserve all low 64 bits of the source.

Signed division truncates toward zero; the remainder follows the dividend sign. The public PS2 test observes deterministic special cases: signed min-word divided by -1 produces the min-word LO and zero HI, divisor zero leaves the dividend low-word sign-extended in HI, signed negative-word zero division gives LO=1 and signed nonnegative/unsigned zero division gives LO all-ones. These edge behaviors are explicitly tested; they are not exception or cycle-accuracy claims, and have not been measured on our own PS2 hardware.

## New independent fixtures

| Family | Cases | Expected evidence |
|---|---:|---|
| A45 | 3 | Initial zero; full-width HI/LO moves with independent overwrite; MFHI/MFLO to r0; MTHI/MTLO from r0 clearing only the selected bank. |
| A46 | 8 | Signed products: positive low-half sign bit; negative high and low halves; min/max squares; aliases rs and rt; low32 ignores junk upper bits; zero destination and zero factor, with both HI/LO pre-seeded. |
| A47 | 6 | Unsigned max-square and high-bit halves; sign-extension of LO and HI despite unsigned operation; rd alias rt; r0 destination/operand. |
| A48 | 9 | All four ordinary signed sign combinations, low32 operand selection, min/-1 overflow, divisor zero for positive/negative/zero dividend, with seeded HI/LO. |
| A49 | 5 | High-bit unsigned quotient and remainder, arbitrary upper input bits ignored, zero divisor with negative-looking dividend or nonzero upper half. |
| A50 | 4 | Mixed MULT-to-rd-to-DIV and independent HI write; taken branch with MULT delay; untaken branch with DIV delay; prior HI/LO observers remain visible when misaligned LD faults, destination and memory unchanged. |
| A51 | 18 | Each nonzero reserved field tested independently for the eight supported instructions. Static rejection RESERVED_ENCODING at 0x00100004 with zero steps, no encoded prefix committed. |
| A52 | 2 | Wider DMULT rejects with UNSUPPORTED_SPECIAL; secondary MULT1 rejects with UNSUPPORTED_OPCODE, both at 0x00100004, zero steps. |

New 55 source fixtures: 34 expected ok, 1 expected runtime fault, 20 intentional translation rejections. Combined with 84 unchanged earlier fixtures, the corpus expects exactly 139 outputs: 66 ok, 37 faults, 36 rejected. Generation shape should be 103 translated and 36 rejected, not itself execution proof.

## Verified checker evidence (laptop, source freeze)

Command:

    python -B -m unittest discover -s tests -p test_aot_fixtures.py -v

Observed 10/10 tests, exit 0, 4.938 s. Tests cover corpus counts, old and new encoding anchors, 28 independent Python integer recomputations of hand-written simple arithmetic literal states, and mocked hostile report perturbations to sign-extension, zero register, aliasing, remainder, overflow, divisor zero, delay retirement, fault/rejection type/PC, and prior effects. This validates the independent expected state and checker, not a runtime fixture execution.

Aggregate SHA-256 (sorted filename + NUL + literal file bytes + NUL):
- Original 84 fixture files, identical before and after writing W7: c682f6130568d9c0df86130973050d898dc69cf813a863feaa0b703f79e267fb.
- Initial W7 new 55 fixture files, 32488 bytes: 38fb0b6a12c2a5724e0c3a31c3d0bb9ee12325aa37ea7b36382aecb268819348.
- Initial checker SHA-256: dd1526d3e41de371247b470f082bdb782e1193944ff707deb6d513a10f72e1b6.
- Corrected W7 new corpus, 32489 bytes: c329506c9fa6bbee8d6798751bdc2f62e7becc67aa8a0e68efdfc5674d66e85b.
- Corrected checker SHA-256: 5e5b49abe84ff3fe17a4b34c3b5fe574fa26678828aa781253dd0d9b853d14c9.

## Host report integration correction

The first real host checker run identified one exact mismatch:

    FAIL: A52_unsupported_dmult: fault 'UNSUPPORTED_SPECIAL' != 'UNSUPPORTED_OPCODE'

This is an oracle diagnostic classification error, not an arithmetic or runtime rejection failure. DMULT encoding 0x0109001c has primary opcode 0 (SPECIAL) and function 0x1c; frozen host snapshot tools/aot_translate.py:101 rejects unimplemented SPECIAL functions using UNSUPPORTED_SPECIAL. Conversely, MULT1 encoding 0x71095018 has primary opcode 0x1c, not SPECIAL; line 129 reports UNSUPPORTED_OPCODE. Both are intentionally unsupported. The host report confirms both reject at 0x00100004, zero steps and unchanged complete GPR and memory state. A complete independent field-by-field comparison of the 139 rows found exactly that one wrong expected diagnostic. Corrected precisely the DMULT expected label and its literal anchor, retaining exact rejection semantics and all other assertions; no runtime change.

The corrected lightweight suite passed 10/10, 10.503 s, exit 0. The existing actual Windows native report (build-tools/host-20261229-184508-776-8ff117d9/native-report.json, SHA-256 4f6635e040ea1a7320a90d94ea8cb84a8ddd114dc10ad944091bbe642a123ee0) then matched all 139 corrected oracle states, exit 0. That report was generated from the pre-correction snapshot and is not a fresh final-source build acceptance. The 84 pre-W7 fixtures remain byte-identical.

## Pending parent-owned final native acceptance

Compile/run the generated authored corpus and check the actual report bytes on Windows and Android ARM64 separately, using:

    python -B tests/test_aot_fixtures.py --result <actual-json-report>

Expected acceptance message only after correctly matching the actual states: PASS: 139 actual fixture states matched independent expected outcomes. A4 did not perform native build, phone/ADB, retail ISO access, gameplay, FPS benchmarking or external upload. None of the fixture evidence establishes commercial-title compatibility, full EE support, or actual GT4 performance.
