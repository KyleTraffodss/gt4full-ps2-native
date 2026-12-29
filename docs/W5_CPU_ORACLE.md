# W5 A2 - Independent load/store, signed branch and JALR fixture oracles

## Scope and source

Independently authored synthetic programs only. No commercial executable, BIOS, asset, soundtrack, save, or third-party code is included. All words are generated from independently encoded scalar MIPS instructions and checked-in literal expected state; the oracle does not import the production decoder, runtime, or generated C++.

Generic instruction reference: MIPS Technologies, *MIPS64 Architecture For Programmers Volume II-A: The MIPS64 Instruction Set*, revision 3.02, the LD, SD, BLEZ, BGTZ, BLTZ, BGEZ and JALR instruction entries ([author manual mirror](https://faculty.kfupm.edu.sa/COE/mudawar/coe501/tools_manuals/MIPS64_Vol2.pdf), [JALR p.179](https://faculty.kfupm.edu.sa/COE/mudawar/coe501/tools_manuals/MIPS64_Vol2.pdf#page=179)). No reference text or file reproduced. The independently encoded R format is rs<<21 | rt<<16 | rd<<11 | sa<<6 | fn; I format is op<<26 | rs<<21 | rt<<16 | (imm & 0xffff). LD/SD opcodes 0x37/0x3f; BLEZ/BGTZ 0x06/0x07 with rt=0; BLTZ/BGEZ REGIMM op=0x01 with rt=0/1; JALR SPECIAL fn=0x09 with rt=sa=0 in the defined subset.

This is a bounded, scalar synthetic model: low 64-bit GPR values, one 4096-byte mapped data page at 0x00200000, authored RX text at 0x00100000, full64 linear effective addresses rather than any actual EE MMU/TLB, address aliases, cache, or high-GPR-lane behavior. Accepted test data addresses are canonical zero-extended addresses; no hardware-wide memory claim. Alignment is checked before mapping under the fixture contract. The faulting instruction contributes one diagnostic step, but does not commit register or memory writes. Prior successful instructions remain. Branch and link execution count includes one normal delay-slot instruction; branch conditions and indirect target are captured before that delay. The link goes to rd with PC+8 and is visible to a subsequent delay operation. An aliased JALR rd=rs is architecturally undefined and is deliberately rejected at translation time instead of claiming a deterministic result. Nonzero reserved fields and unsupported REGIMM forms also reject. No architectural exception vectors, EPC/BD emulation or actual memory-system behavior are inferred from diagnostic status. The existing JR-only synthetic return sentinel is not a valid JALR target.

## Fixture families (41 additional, 84 total)

| Family | Independent expected evidence |
|---|---|
| A29 | LD of negative displacement and high-sign-bit 64-bit data; SD writes all eight little-endian bytes; reload equals full store; SD r0 clears eight bytes and LD into r0 cannot mutate r0. Exact first 24 bytes: 1100ffeeddccbbaa00000000000000001122334455667788. 10 steps. |
| A30 | Both aligned page edges. Last valid doubleword starts at offset 4088; final page start is 1032547698badcfe, final eight bytes 8877665544332211; all intervening bytes untouched. 9 steps. |
| A31 | Misaligned LD, SD, LD with discarded destination r0, SD crossing mapped page end at unaligned offset 4092. 4 cases, exact ALIGNMENT stop at 0x00100008 after three diagnostic steps. |
| A32 | Aligned LD and SD at page end +0 and eight bytes below page; misaligned LD and SD one byte below page prove ALIGNMENT precedes MAPPING. 6 cases, three steps each. |
| A33-A36 | BLEZ/BGTZ/BLTZ/BGEZ for independently chosen negative, zero and positive GPR bit patterns; negative 0x8000000000000001 has positive low32 and positive 0x0000000080000000 has negative low32, detecting erroneous word comparison. Delay sets predicate register to a value giving the opposite decision. Taken paths five steps; untaken paths seven steps including fallthrough markers. All 12 cases cover zero inclusion/exclusion. |
| A36 backward | BGEZ with negative immediate -2, loop source 2 -> 1 -> 0 -> -1; three delay increments; final r8 all-ones/r9=3. 13 steps from seven encoded words, exact loop count. |
| A37 | JALR custom link r16=0x00100008, copied by delay into r9; target reaches leaf and returns via r16; caller r31 sentinel unchanged; return delay writes marker. Eight steps. |
| A38-A39 | Captured target remains mapped when ordinary delay zeroes rs; r0 link destination discards link yet control flow is right. Five steps each. |
| A40 | Three invalid JALR targets: mapped-RX absence, misalignment, and the fixture's JR-only return sentinel. Synthetic fault INDIRECT_TARGET_UNMAPPED at branch PC 0x00100000 after link and delay (two steps); no suffix executes. |
| A41 | Misaligned LD in JALR delay fails at 0x00100004, two steps; previously written link remains, old LD destination unchanged, no target instruction runs. |
| A42 | JALR undefined rd=rs and reserved rt/sa encodings are rejected before any encoded prefix is executed. 3 cases, zero steps, precise reject PC. |
| A43 | BLEZ/BGTZ reserved rt, unsupported REGIMM branch-likely encoding. 3 cases, zero steps. |
| A44 | Out-of-text static target rejected even for an untaken condition; missing delay slot; new control transfer embedded in delay. 3 translation rejections, zero steps, expected diagnostics and exact PCs. |

The 10 data-memory fault cases execute a known prefix ADDIU then SB at mapped byte 1 before their failing access. The expected entire page includes only that prefix store (first bytes 10 a5 30 40 ...); invalid SD cannot partially modify adjacent or page-tail bytes. The old destination of invalid LD holds 0x123456789abcdef0 except discarded r0. The 41 new cases require 18 ok, 14 intentional runtime faults, nine explicit translation rejections. Including the 43 unchanged W4 cases, exactly 84 outputs are required: 32 ok, 36 fault, 16 rejected; 68 translated and 16 rejected is expected generation shape, not native execution evidence.

## Actual checker evidence

tests/test_aot_fixtures.py extends exact corpus-family/count, W5 status-count, word/byte/step/branch anchors and hostile report perturbations. The checker compares every fixture ID, every one of the 32 represented GPR scalars, all 4096 mapped bytes, diagnostic status, fault reason and PC, and exact W4/W5 step counts. It catches mutated fault type/PC, incorrect branch destination, lost or wrong JALR link/delay capture, wrong zero register, wrong prior data effect, corrupted last-page byte and wrong loop count. The expected backward-loop step count is allowed to exceed the static word count but is explicitly literal and bounded. Legacy W1-W4 fixture files are unchanged.

Observed lightweight test on the checkout:

    python -B -m unittest discover -s tests -p test_aot_fixtures.py -v

7/7 tests passed, 1.627 seconds, exit 0. These tests validate independent expected-state construction and the checker against deliberate fake-report perturbations; they do not validate an actual native execution. New fixture aggregate SHA-256 8b38a81c0a6df0e2c73bd8e230052545d9288859174fdf476c5658d4270b5636 (41 files totaling 23562 bytes; sorted ASCII filename + NUL + bytes + NUL concatenation). Oracle source SHA-256 1e1947c657d0fb654d053f484abb0ccc2b4a364bf440e47df2f604a7f29880b8 at freeze.

Parent-owned native acceptance: generate and compile the exact checked-in authored corpus and use actual returned runner/app report bytes:

    python -B tests/test_aot_fixtures.py --result <actual-json-report>

Expected acceptance message only after actual run: PASS: 84 actual fixture states matched independent expected outcomes. No native build, Android install, playback, performance or title execution occurred in A2. Prior W4 acceptance is distinct and cannot establish W5 behavior. No proof of complete EE, PS2 platform, real GT4 save or title compatibility is claimed.
