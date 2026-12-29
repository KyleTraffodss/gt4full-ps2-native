# W8 A4 - independent R5900 nonlink branch-likely oracle

Baseline: verified W7 checkpoint 9a43c31430bb818ac889a8ef16a178d2c77f59d7. All inputs are independently authored synthetic scalar instruction words, register literals and memory bytes. No real-title input, executable, BIOS, audio, save or third-party source has been incorporated. No dependency added.

## Primary reference evidence (read, not vendored)

- MIPS Technologies, [MIPS64 Architecture For Programmers Volume II, revision 2.50, MD00087-2B](https://0x04.net/~mwk/doc/mips/MD00087-2B-MIPS64BIS-AFP-02.50.pdf), printed pages 65, 71, 74, 77, 83, 86 (BEQL, BGEZL, BGTZL, BLEZL, BLTZL, BNEL). The architectural condition is evaluated before the delay instruction; the taken path executes it and transfers to PC+4+4*signed16(offset), the other advances to PC+8 without executing the slot. This also specifies restricted control transfers in delay slots. The fixture design paraphrases architecture facts, not code or text from that document.
- Independently published PS2 hardware experiments: [unknownbrackets/ps2autotests README](https://github.com/unknownbrackets/ps2autotests/blob/97469ffbed8631277b94e28d01dabd702aa97ef3/README.md), pinned public [branch.cpp](https://raw.githubusercontent.com/unknownbrackets/ps2autotests/97469ffbed8631277b94e28d01dabd702aa97ef3/tests/cpu/ee/branch.cpp) and [branch.expected](https://raw.githubusercontent.com/unknownbrackets/ps2autotests/97469ffbed8631277b94e28d01dabd702aa97ef3/tests/cpu/ee/branch.expected) (ISC source repository). The recorded results for all six forms validate delay-slot annulment only on untaken paths, nonlink behavior, zero boundaries, and the observed signed wide-operand distinctions. These are published measurements, not independent physical PS2 runs by this project. No upstream source/result bytes were stored or copied.
- Low 64-bit representation is the existing scalar EE fixture contract, not whole 128-bit EE register/exception/cycle emulation. Tests deliberately distinguish upper and lower 32-bit portions and use the true zero register. The six nonlink forms are BEQL=0x14, BNEL=0x15, BLEZL=0x16, BGTZL=0x17, and REGIMM primary 1 / rt 2 (BLTZL) or 3 (BGEZL); the signed zero comparisons use signed 64-bit values. BLEZL/BGTZL require rt=0. Nonlink forms leave the initial return register untouched. Branch-and-link likely is outside this work.

## Fixture design and exact boundary

| Family | New cases | Expected behavior |
|---|---:|---|
| A53 | 6 | Taken/untaken BEQL and BNEL including equal low64, differing high32 with equal low32, and literal r0 comparisons. Non-idempotent 64-bit increment in the slot detects accidental duplication or execution when annulled. |
| A54 | 12 | BLEZL/BGTZL/BLTZL/BGEZL each with negative sign64 but low32 positive, architectural zero, and positive high32 but low32 zero. Independent manual outcome and distinct target/fall-through registers. |
| A55 | 8 | Taken vs annulled SD, misaligned LD, aligned unmapped LD and signed DADDI overflow. Taken store little-endian bytes at offset8; both paths keep the earlier SB at offset1. Faulting delay reports slot address and attempted instruction count, preserves destination and earlier state. Untaken counterpart executes neither store nor fault. |
| A56 | 2 | Taken equality and sign comparisons still transfer to the original target after the delay changes the source predicate to false. |
| A57 | 3 | Backward conditional loop (3 branches, last false, 2 increments); two distinct 100000-instruction budget boundaries, next attempted instruction faulting at branch vs delay address. |
| A58 | 1 | Mapped static target with unmapped false fall-through; cancelled slot has no tick/effect. |
| A59 | 8 | Reserved rt in BLEZL/BGTZL, unsupported BLTZALL/BGEZALL, ordinary jump in untaken likely slot, likely inside ordinary slot, invalid static destination even when untaken, and missing delay slot. |

All 40 cases use the existing report schema. The hand-authored condition outcomes in A53/A54 are also independently recomputed by pure Python signed64/equality checks of the raw instruction fields; no production translator, generated C++, or runtime report is consulted by that computation. Each fixture expects complete state (all represented 32 GPRs and 4096 mapped bytes through the existing independent checker), exact status, diagnostic, fault PC and W8 attempted-retirement/step count. The oracle does not assert hidden HI/LO, upper64 register lanes, PS2 hardware exception cause/BD/EPC, cycle timing or retail compatibility. The project-specific policy decodes the entire authored program fail-closed, even unreachable invalid words; it rejects any detected control in a delay slot regardless of predicate, validates fixed branch destinations statically, and stops after 100000 attempted steps (fault recorded on attempt 100001 before mutation). These diagnostic labels and synthetic bounds are runtime policy, not an assertion about hardware traps.

Loop derivation: for A57_backward_finite, initial r8=3; subtract once, test positive, increment r9 only on taken. The two taken iterations each execute three instructions, the last false executes two, JR+NOP executes two: 10 steps, r8=0/r9=2. A57_limit_branch has 50000 completed branch+slot pairs; attempt 100001 faults at 0x00100000 with r12=50000. A57_limit_delay has one prefix, then 49999 completed pairs; branch uses tick100000, slot attempt100001 faults at 0x00100008 with r12=49999. Neither budget case assumes cycle timing.

## Intentional A43 milestone migration

One old rejection must become executable because W8 explicitly adds BLTZL. The former fixture A43_regimm_unsupported_likely (SHA256 a542fa0779b870807485b54fd1f08c28a91dd9a52e1ba21e56d9f603afa9afb8) is renamed A43_bltzl_positive_annul. Its words, initial register values, data and provenance are unchanged; its prior translation rejection expectation is replaced with the new exact supported outcome. At 0x00100000 addiu sets r2=7; raw 0x05020001 at 0x00100004 tests positive r8=0x0010000c, so the next NOP is annulled; JR+NOP then returns, 4 total steps. All other 138 W7 fixture files remain byte-identical. Unsupported link-likely semantics are still explicit A59 separate reject cases; no arbitrary rejection was softened.

Count: original W7 139 rows; A43 migration changes one rejected to one ok; 40 new rows: 26 ok, 6 runtime faults, 8 explicit rejections. Final expected rows 179 (93 ok, 43 runtime faults, 43 translation rejections), corresponding to 136 translated and 43 rejected. Count remains below the shared 192 limit and unchanged 2 MiB report bound.

## Laptop checker evidence

Executed exactly:

    python -B -m unittest discover -s tests -p test_aot_fixtures.py -v

Observed **13/13 tests PASS, exit 0, 24.655 s**. Existing W4/W5/W7 independent checks retained; W5 corpus counts updated only for A43, W7 subset remains 55. W8 adds 18 independent predicate checks, literal path/state/fault anchors for advanced cases, and 29 hostile mocked report mutations of delay side effects, bad condition selection, memory preservation, prior execution and step/fault status. Mock report corruption tests validate the checker, not runtime execution.

SHA-256 aggregates (sorted basename + NUL + exact disk bytes + NUL):
- Original 139 W7 fixture files before migration: 532f0d5bec7a723024c2eea190cad550d575d605d62081e32996eae38b71cffe.
- Preserved 138 files (exclude old A43), before and after: a9db968802f9bf81400901a0b1d6a9554442840c9279b444918f40a25cdee330.
- Migrated A43 raw file SHA256 0ed7598379d0f12b1443ab11cfa604a4c83e31c70d700b687d6edf0ebdcc5d48.
- New 40 files / 23432 bytes: 0b0bcb45e67ff5d4ae49da8b2a42a1fb8e61aaee646db10fe65ec9b9bd109f8f.
- All 179 fixture files: d8c778d1675e7664e802d94221650a9fd23a4e8c571dd6095f68b70cd9082788.
- Independent checker raw-file SHA256 d67696e05fb129fce6dff7cd311cc7bb6b68e25f99461146a61bab7daf0e71d5.

## Parent-owned integrated acceptance

Fresh native host/Android build and actual full report must independently match the 179 expected rows:

    python -B tests/test_aot_fixtures.py --result <actual-json-report>

A4 performed no native build, Android/ADB access, game input access or gameplay/performance tests. A W8 source check is evidence of the oracle contract, not proof of an actual successful translator/native run. Actual physical ARM64 W8, full EE instruction/runtime compatibility, GT4 boot, 1080p/30 FPS and real game save behavior remain unverified by these fixtures.
