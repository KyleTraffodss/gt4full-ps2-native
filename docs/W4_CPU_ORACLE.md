# W4 A2 - independent integer AOT fixtures

Scope: independently authored synthetic guest programs, based on generic scalar MIPS instruction semantics. This suite has no retail executable, asset, BIOS or save. None of the results proves compatibility with a commercial title. Parent performs native ARM64 compile/execute; the independent checker must consume the actual runner's JSON, never the hand-derived expectations themselves.

## Contract and scope

The 64-bit register bit patterns are the fixture model's low scalar GPR lanes; no 128-bit EE lane, CP0, exception vectors, cycle timing, VU/IOP/GS or hardware equivalence is claimed. Signed 32-bit trapping arithmetic uses valid sign-extended word operands only. Overflow is the fixture diagnostic stop, status fault, fault OVERFLOW, fault_pc exactly the attempted instruction's address. Prior committed effects remain, the faulting destination is not written (including aliased source/destination and r0), later instructions do not execute. In a delay slot, the diagnostic identifies the delay instruction rather than an emulated architectural EPC/BD state. JAL has already produced its link. Translation-time rejection is not an emulated reserved-instruction exception; it prevents any fixture instruction running.

Semantic references: MIPS Technologies, *MIPS64 Architecture For Programmers, Volume II-A: The MIPS64 Instruction Set*, revision 3.02 ([author manual hosted at KFUPM](https://faculty.kfupm.edu.sa/COE/mudawar/coe501/tools_manuals/MIPS64_Vol2.pdf), instruction entries ADD/ADDI/SUB, DADD/DADDI/DSUB, DADDIU/DADDU/DSUBU, DSLL/DSRL/DSRA and variable/32 variants). Reference is generic instruction behavior, not a promise of PS2 hardware integration. No third-party source or binary copied.

The independent encoding constructor used for authored literals was R format (rs<<21) OR (rt<<16) OR (rd<<11) OR (sa<<6) OR fn, I format (op<<26) OR (rs<<21) OR (rt<<16) OR (imm&0xffff), J format (op<<26) OR ((target>>2)&0x03ffffff). Instruction function values: ADD 0x20, SUB 0x22, DADD 0x2c, DADDU 0x2d, DSUB 0x2e, DSUBU 0x2f; DSLL/DSRL/DSRA 0x38/0x3a/0x3b; DSLL32/DSRL32/DSRA32 0x3c/0x3e/0x3f; DSLLV/DSRLV/DSRAV 0x14/0x16/0x17; I-format ADDI/DADDI/DADDIU 0x08/0x18/0x19. Hand-derived literal results are checked in, not computed by the production translator or imported from its implementation.

## New cases (26 total)

| ID family | Evidence |
|---|---|
| A14 | DADDIU/DADDU/DSUBU wrap modulo 2^64, sign-extended -32768 immediate; max+1 -> 0x8000000000000000, all-ones+1 -> 0, zero-1 -> all-ones, 0x00000000ffffffff+1 -> 0x0000000100000000. No 32-bit truncation; r0 remains 0. 14 steps. |
| A15 | DSLL/DSRL/DSRA and +32 forms; input 0x8000000000000001, shifts 0/31/32/63. Arithmetic right by 31 = 0xffffffff00000000, by 32 = 0xffffffff80000000, by 63 = all-ones; logical right by 63 = 1. Positive sign and r0 checked. 17 steps. |
| A16 | DSLLV/DSRLV/DSRAV low-six-bit count mask: 0xffffffffffffffc0 (0), 0xffffffffffffffdf (31), 0x0000000100000020 (32), all-ones (63), 65 (1); count high bits ignored. With input 0x8000000000000001 and count 65, outputs 2, 0x4000000000000000, 0xc000000000000000. r0 checked. 18 steps. |
| A17 | Successful ADD/ADDI/SUB for canonical signed word operands: max-1+1 -> max; min+1+(-1) -> sign-extended min; min-(-1) -> min+1; zero-max -> -max; r0 checked. 11 steps. |
| A18 | Corresponding successful DADD/DADDI/DSUB using full signed doubleword limits, positive and negative boundary values, immediate sign extension. 11 steps. |
| A19-A24 | Individual positive and negative traps for ADD/ADDI/SUB and DADD/DADDI/DSUB: max+1 or min-1; max-(-1) or min-1 for subtraction. Sentinel destination includes distinct 64-bit pattern; source/destination alias cases also checked. 12 distinct fixtures, 3 steps each; prefix ADDIU and byte store remain, suffix never executes. |
| A25 | Overflow even when requested destination r0, in both word and doubleword forms. 2 fixtures, 3 steps each. |
| A26 | Overflow in normal taken/untaken branch delay slots and JAL delay slot. 3 fixtures, 4 steps each; fault_pc 0x0010000c, JAL link remains 0x00100010. No fall-through or target instruction runs. |
| A27-A28 | Noncanonical reserved-field encodings (nonzero rs for plain immediate DSLL, nonzero sa for DSLLV/ADD/DSUB) are explicit translation rejections, not successful operations. 4 fixtures, 0 steps, fault_pc 0x00100004; preceding encoded ADDIU never runs. |

All new runtime-fault fixtures initialize mapped memory as 10 20 30 40, execute a prior byte store at offset 1 resulting in 10 a5 30 40, and must leave the remainder of the whole 4096-byte page unchanged. r2 changes to 7 in the successful prefix; post-fault r3/r4 remain zero. Runtime normal and fault states are compared over all 32 low-64 GPRs and all 4096 bytes, rather than checking only changed registers. The 26 new fixtures yield 5 ok, 17 fault, 4 rejected. Together with 17 unchanged W3 cases, the required actual suite is 43 results: 14 ok, 22 fault, 7 rejected. Thus 36 fixtures translated and 7 rejected is the expected source-generation shape, not execution proof.

## Independent checker and evidence

Extended tests/test_aot_fixtures.py retains the exact baseline 17 ID whitelist and existing baseline oracles. New cases add required exact integer steps. Additional hand-checked machine-word anchors, literal state anchors, and mutational checks distinguish wrong fault code/PC, omitted or changed steps, incorrect destination, incorrect prior link, executed suffix, and lost prior memory effect. The oracle does not import production decoder/runtime or access generated native output until an actual --result is passed.

Actual lightweight test on the checkout: python -B -m unittest discover -s tests -p test_aot_fixtures.py -v; 5/5 passed in 0.460s, exit code 0. This is checker/corpus verification only, including deliberately mutated fake reports, not native execution. Git diff shows no tracked legacy fixture modifications. W4 fixture-set SHA-256 2a36400594a7f3795d8298efd326e5aa58fe2645c167993172e6248d76284f49 (sorted new filenames ASCII + NUL + exact file bytes + NUL concatenated). Oracle source SHA-256 7b7939f9f9750aa611bfcbf9738037cb8329fa59c4809f53c4bde5e2c35b00ac at source freeze.

Parent native acceptance: build the exact authored fixture set and collect actual runner/app JSON, then:

    python -B tests/test_aot_fixtures.py --result <actual-json-report>

A complete accepted run must state 43 actual fixture states matched independent expected outcomes. Any omitted case, mismatching status, register, memory, fault PC or W4 steps must fail before claiming fixture-level native semantic success. Separate actual hardware/install/lifecycle/renderer/performance evidence remains required. No native run was attempted by this specialist.
