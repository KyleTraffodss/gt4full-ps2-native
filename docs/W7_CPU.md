# W7 A3 — scalar pipeline-0 HI/LO synthetic coverage

Baseline: W6 checkpoint dcfe0e9173d3014c146b0efb8bb8027847d214fa, with W5's 84 synthetic native-oracle fixtures. This change adds only the low-64-bit scalar pipeline-0 state and eight SPECIAL (primary opcode 0) operations. No game disc, executable, BIOS, music, asset, or external executable was used. Source edits are independent of the separately authored A4 fixtures.

## Exact contract

| Function | Instruction | Decoder restrictions / synthetic operation |
| --- | --- | --- |
| 0x10 / 0x12 | MFHI / MFLO | rs=rt=sh=0; copy full represented 64-bit HI/LO to rd (r0 discards). |
| 0x11 / 0x13 | MTHI / MTLO | rt=rd=sh=0; copy full represented 64-bit rs to HI/LO respectively; other register remains unchanged. |
| 0x18 / 0x19 | MULT / MULTU | sh=0; accept any rd (including rs/rt aliases and r0); multiply low32 operands signed/unsigned, store sign-extended high32/low32 in HI/LO, respectively; assign LO to rd after reading inputs. |
| 0x1a / 0x1b | DIV / DIVU | rd=sh=0; low32 inputs; quotient to LO, remainder to HI, sign-extended to 64 in both forms; no GPR destination. |

Nonzero reserved fields listed above reject at translation with RESERVED_ENCODING, before runtime side effects. Each fixture initializes its own HI/LO to zero as a synthetic state choice, not a hardware power-on guarantee. The existing JSON schema is unchanged: explicit MFHI/MFLO instructions transfer HI/LO into observed GPRs. Normal and delay-slot instructions use the existing scalar AOT path. No hardware latency, exceptions/interrupt timing, upper 64 GPR bits, MMI, second multiply/divide pipeline, accumulator variants or 64-bit multiplication/division instruction families are modeled.

Raw divide behavior follows the cited EE hardware-test results, not a generic assembler pseudo-op trap:
- Signed divide truncates toward zero; remainder sign follows dividend.
- Divisor zero: HI receives sign-extended dividend word; LO is +1 for signed negative dividend, otherwise all 64 bits one. Unsigned division by zero always produces LO all ones.
- Signed INT32_MIN / -1: HI=0, LO=0xffffffff80000000, with no synthetic fault.
- Even unsigned products and quotients/remainders sign-extend each 32-bit result to the represented 64-bit registers. E.g. unsigned (2^32−1)^2 has HI=0xfffffffffffffffe, LO=1. Unsigned 0xffffffff / 1 has HI=0, LO=0xffffffffffffffff.

Runtime uses unsigned 64-bit modular multiplication of sign-extended or zero-extended operands, and unsigned 32-bit division of nonnegative magnitudes with explicit zero/min-overflow branches. Thus there is no host signed arithmetic overflow, negative-to-signed implementation-dependent conversion, or division by zero. No host opcode decoding is introduced; the generated C++ calls fixed operations chosen by the translator.

## Primary public sources and limits

- [unknownbrackets/ps2autotests, pinned repository (ISC license)](https://github.com/unknownbrackets/ps2autotests/tree/97469ffbed8631277b94e28d01dabd702aa97ef3), [README](https://github.com/unknownbrackets/ps2autotests/blob/97469ffbed8631277b94e28d01dabd702aa97ef3/README.md) establishes that this independently authored suite records tests run on a PS2. The exact pinned [muldiv.cpp](https://github.com/unknownbrackets/ps2autotests/blob/97469ffbed8631277b94e28d01dabd702aa97ef3/tests/cpu/ee/muldiv.cpp), [muldiv.expected](https://github.com/unknownbrackets/ps2autotests/blob/97469ffbed8631277b94e28d01dabd702aa97ef3/tests/cpu/ee/muldiv.expected), and [shared.h](https://github.com/unknownbrackets/ps2autotests/blob/97469ffbed8631277b94e28d01dabd702aa97ef3/tests/cpu/ee/shared.h) were inspected as primary published experiment data. They demonstrate all eight operation families in the table, including canonical low64 moves, 3-register MULT(U), ignored upper input word bits in hardware samples, separate pipeline state, signed and unsigned result extension, raw division via encoded instructions, and the pathological division cases. These are third-party published measurements, not our own EE hardware run. We consulted only source and text results (no binaries were fetched or incorporated).
- [Jürgen Urban’s GNU Binutils R5900 patch discussion, 2012](https://sourceware.org/legacy-ml/binutils/2012-12/msg00240.html) independently corroborates the SPECIAL instruction function encodings, three-operand multiply forms, and separate pipeline encodings. Encoding recognition is limited to this project’s canonical field policy.
- [GCC MIPS author patch, 2026](https://gcc.gnu.org/pipermail/gcc-patches/2026-November/739037.html) corroborates R5900 three-operand widening multiply writes to both the designated GPR and HI/LO. No code was copied from these sources; the local procedural implementation is newly authored.

## A3 observed source validation (Windows laptop, 2026-12-29)

- PASS exit 0: direct Python parse/compile and 194 positive decoder mappings across all rd variants / rs moving variants.
- PASS exit 0: 566 malformed reserved field and excluded-secondary-pipeline tests, verifying exact diagnostic/PC/word for malformed canonical encodings.
- PASS exit 0: two generated-code checks prove branch condition/pre-delay and JR captured target ordering around multiply/HI move.
- PASS exit 0: 84 original A01–A44 fixtures retranslated in memory: 68 translated, 16 rejected with expected rejection fault and PC. This proves backward translation disposition only.
- Exact file SHA-256: translator 29695cf095097b7a0151faee8deb598909243bf0ff1b11be2a385a222d4163ed; preamble babd9dc0a2079778ae7dad09a115a3a1147eb5ffbbd8a14f8677256501ab25f4.
- The separate A4 hand-derived corpus and parent-orchestrated serial Windows/ARM64 native builds/tests remain the runtime acceptance gate. No native build, phone test, gameplay, game compatibility, or 1080p performance claim is made by A3.


## W7 expanded fixture count correction (A3)

The independent W7 corpus is now 139 authored synthetic fixtures, exceeding the earlier 128-entry builder bound. The single shared Python count limit in tools/build_aot_fixture.py is now 192; tools/aot_translate.py imports and uses the same constant. All data, ELF, input JSON, and total/per-fixture instruction budgets remain unchanged. The separate Android summary gate also needs the value 192; its implementation/test are owned by the Android integration specialist, not A3.

A conservative row budget with 64-character legal ID, 32 full hex registers, 8,192 memory hex characters, maximum unsigned 32-bit fault PC, 64-character diagnostic allowance (longer than the existing diagnostics), and maximum 100001 steps serialized in the existing compact JSON layout yields 9,030 bytes per row and 1,733,966 bytes for 192 rows plus JSON framing. This is under the existing 2,097,152-byte device report cap, which is unchanged.

- PASS exit 0 (final exact source, 5.019 seconds): python -B tests/test_aot_adversarial.py Adversarial.test_fixture_count_bound_accepts_current_corpus_and_rejects_excess -v. The test generated all 139 actual synthetic fixture ELFs and translated all 139 in an isolated temporary directory. Both builder and translator rejected a 193-entry input with their existing exact bounded-count diagnostics (ValueError: invalid fixture count / ValueError: bad fixture manifest); stale output manifests/source were invalidated and no new ELF from the excess input appeared. No native compile/run is claimed.
- Final builder SHA-256: 36c2ccc0dc04e092f3260e281349eb21c80cdf3003e4d4cf2887e1c032990078.
- Final tests/test_aot_adversarial.py SHA-256: 8b2541347b50994290801a6a5b4190326edc03b9d9914daa0faf23c7fee52df1.
- Translator and preamble SHA-256 remain as recorded above. App acceptance and full native 139-fixture host/ARM64 oracle remain parent-controlled verification gates.
