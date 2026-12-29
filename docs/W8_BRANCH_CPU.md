# W8 A3 - non-link scalar branch-likely translation

Baseline: 9a43c31430bb818ac889a8ef16a178d2c77f59d7. Scope: six canonical scalar EE branch-likely forms for the authored synthetic executable subset, not a commercial title. No game ISO, executable, BIOS, assets, music, phone or ADB was accessed.

| Instruction | Primary opcode | rt field | Low-64 predicate |
| --- | --- | --- | --- |
| BEQL | 0x14 | any GPR | rs == rt |
| BNEL | 0x15 | any GPR | rs != rt |
| BLEZL | 0x16 | 0 only | signed rs <= 0 |
| BGTZL | 0x17 | 0 only | signed rs > 0 |
| BLTZL | 0x01 (REGIMM) | 2 | signed rs < 0 |
| BGEZL | 0x01 (REGIMM) | 3 | signed rs >= 0 |

For all six, target = branch PC + 4 + 4 * sign_extend16(offset). Compare only the represented scalar low64, not upper GPR bits or merely low32; signed comparisons reuse the existing unsigned-bit signed ordering helper. Compute the predicate before any delay-slot mutation. Taken branches tick and execute the slot once in delay context, then enter their static target. Untaken branches jump straight to branch PC + 8, skipping the delay operation and even its step tick, including any alignment, mapping, arithmetic fault or memory side effect it would otherwise produce. A mapped target at the slot address executes that instruction again in ordinary target context. Non-link operations have no implicit write to r31.

The emitted native C++ now has an explicit if(!taken) guard before slot tick and body, and reuses the existing taken target jump/fallthrough logic. No runtime opcode decode and no changes to runtime/aot/runtime_preamble.inc, JSON schema, instruction budget, static address model or other instructions. LIMIT still counts attempted instructions, not hardware cycles; its first failing tick is 100001. Untaken annulled slot is not an attempted instruction.

Fail-closed static policy unchanged: all mapped words are decoded ahead of execution; a reserved BLEZL/BGTZL rt encoding rejects with RESERVED_ENCODING; missing delay word with MISSING_DELAY_SLOT; control instruction in any slot with CONTROL_IN_DELAY_SLOT; unmapped static target even of an untaken branch with STATIC_TARGET_UNMAPPED. Unsupported slot instructions and unsupported REGIMM link/likely-link variants reject translation rather than modeling conditional unsupported execution. If a mapped branch at the end annuls its final slot, unmapped fallthrough raises FALLTHROUGH_UNMAPPED from the next PC without ticking its annulled slot. These diagnostics are deliberately synthetic harness semantics, not authentic EE exception/EPC/BD or MMU behavior.

## Primary source verification

- [MIPS Technologies, MIPS64 Architecture for Programmers Volume II, revision 2.50, MD00087-2B](https://0x04.net/~mwk/doc/mips/MD00087-2B-MIPS64BIS-AFP-02.50.pdf), printed pages 65 (BEQL), 71 (BGEZL), 74 (BGTZL), 77 (BLEZL), 83 (BLTZL), 86 (BNEL), primary published instruction specification. All six match the encodings, predicates, signed PC-relative offset and annul behavior in the table. Control transfers in a delay slot are outside defined ordinary behavior; this harness intentionally rejects them.
- [unknownbrackets/ps2autotests README](https://github.com/unknownbrackets/ps2autotests/blob/97469ffbed8631277b94e28d01dabd702aa97ef3/README.md), [branch.cpp](https://github.com/unknownbrackets/ps2autotests/blob/97469ffbed8631277b94e28d01dabd702aa97ef3/tests/cpu/ee/branch.cpp), [branch.expected](https://github.com/unknownbrackets/ps2autotests/blob/97469ffbed8631277b94e28d01dabd702aa97ef3/tests/cpu/ee/branch.expected), pinned ISC-licensed independent experiment reporting actual PS2 outcomes. Direct HTTP reads of source and text result only; no ELF downloaded or source copied. Independently counted 106 matching hardware experiment rows with the declared taken/annulled slot result and unchanged link state: BEQL 12/7, BNEL 7/12, BLEZL 9/8, BGTZL 8/9, BLTZL 7/10, BGEZL 10/7 (taken/annulled). The recorded signed-64 and other register cases corroborate applicability to EE. This is published third-party hardware evidence, not our own physical PS2 test.

## Verified source and tests (Windows laptop)

- PASS exit 0, 5 targeted Python tests in 0.165 s; 10,880 canonical branch-likely decoder cases (all rs and valid rt fields, five signed-16 offsets); 1,984 reserved-rT rejections with exact diagnostic and PC/word; four unsupported REGIMM link forms; exact six predicates and emitted C++ guard/tick/delay/target sequence; 31 static rejection checks; backward/final and self-slot target, ordinary branch, indirect dispatch, checked store paths.
- PASS exit 0, independent in-memory comparison to baseline translator source for all 139 baseline fixture inputs. Emitted C++ and manifest were identical for 138/139. Only intentional transition: previous A43_regimm_unsupported_likely BLTZL now translates, previously rejected. A4 independently migrated that fixture to preserve its original instruction words and state while expecting the now-supported behavior; A3 did not change fixture files.
- PASS exit 0, python -B tests/test_aot_adversarial.py -v, 9/9 in 23.283 s on the final 179-fixture corpus, including actual Python generator/translations and count bound rejection above 192, stale manifest invalidation and baseline regressions. This is source/generator validation, not native execution.
- Final SHA-256: tools/aot_translate.py 2f95224ff6a6b53904797e713530cd7aebc35d787e0bae5d56b32d8533bae5cb; tests/test_aot_adversarial.py fa5dd278fa628302282e2f8d860c99fef2e0306f9c26fdbd5a2f59e361042ba4; unchanged runtime/aot/runtime_preamble.inc babd9dc0a2079778ae7dad09a115a3a1147eb5ffbbd8a14f8677256501ab25f4.
- Independent A4 literal fixtures and parent-controlled serial native host/ARM64 build execution remain runtime gates. Not claimed: authentic exception handling, branch-and-link likely, COP condition branches, full 128-bit GPRs, real game boot, device FPS.
