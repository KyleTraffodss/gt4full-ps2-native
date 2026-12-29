# W4 A1 - integer arithmetic and shifts

## Scope and semantics

This is an incremental, independently implemented extension of the synthetic
static AOT decoder and its native C++ support functions. It does not change
the fixture schema, execution/output API, memory mapping, step limit,
static/indirect branch policy, or unsupported-instruction behavior. The
represented GPR state is the low 64 bits only, not the full 128-bit EE register
file. This is not an EE compatibility claim for any commercial program.

- Existing DADDIU, DADDU, DSUBU are still nontrapping modulo-2^64 expressions.
  DADDIU sign-extends the 16-bit immediate. W4 A2 independently authors explicit
  coverage for these older implemented operations.
- New DSLL, DSRL and DSRA accept encoded sa 0..31; DSLL32, DSRL32 and DSRA32
  use sa+32. DSLLV, DSRLV, DSRAV mask the low six bits of the shift register.
  The source and destination are low-64-bit GPR values. The right logical
  shift uses unsigned arithmetic. The arithmetic right shift uses an unsigned
  right shift plus explicit sign-fill and handles count zero before any
  width-sized shift. Fixed shifts require rs=0; variable shifts require sa=0.
- New ADD, ADDI, SUB trap on signed 32-bit overflow. The inputs are low
  32-bit patterns, the immediate sign-extends from 16 bits, and normal
  results sign-extend into the represented 64-bit GPR. New DADD, DADDI, DSUB
  trap at the 64-bit signed range instead. Register arithmetic requires sa=0.
  No signed C++ overflow, implementation-defined signed right shift, wider
  host integer extension or processor intrinsic is used.
- The width and add/subtract choice are constants in emitted native code.
  Unsigned modular arithmetic computes the candidate result before checking
  operand and result sign bits. If overflowing, no destination is written
  (including an otherwise discarded r0 destination); the runner stops with
  status fault and fault OVERFLOW. Otherwise a single checked register write
  occurs. Prior retired effects remain, including a link written before a
  faulting delay slot. fault_pc is the address of the attempted instruction,
  including a delay-slot instruction, and steps counts the attempt. These are
  synthetic-runner diagnostics, not implemented CP0 Cause/BD/EPC or an
  architectural exception handler. Unknown/reserved instructions still reject.
- VU/MMI, upper 64-bit data lanes, IOP, GS/GPU, MMU/TLB and complete PS2
  exception/interrupt semantics remain unsupported or outside this narrow
  fixture scope.

Cross-check references (implementation independently authored, no source
copied or incorporated):
- PCSX2 R5900 decode tables (primary project source):
  https://github.com/PCSX2/pcsx2/blob/master/pcsx2/R5900OpcodeTables.cpp
- PCSX2 documented R5900 arithmetic and shift implementation behavior:
  https://github.com/PCSX2/pcsx2/blob/master/pcsx2/R5900OpcodeImpl.cpp
- MIPS64 Architecture for Programmers, Volume I-A, revision 5.04,
  encoding tables and integer ALU behavior:
  https://s3-eu-west-1.amazonaws.com/downloads-mips/documents/MD00083-2B-MIPS64INT-AFP-05.04.pdf

External reference implementations are not bundled. No ISO, save, firmware,
game executable, assets, or device data used.

## Actual A1 evidence

- Lightweight Python inline decode/source check: 18 opcode mappings (3
  existing + 15 new), 13 reserved-encoding rejection checks and 6
  source guard checks, exit 0. Checks include sa+32, count masking,
  r0 overflow-check emission and delay-slot check placement before branch
  continuation. This does not execute compiled native semantics.
- Existing Python command:
  python -B -m unittest discover -s tests -p test_aot_adversarial.py -v
  Exit 0; five tests passed in 4.759 seconds.
- A1 did not compile native code, execute the independent fixture oracle,
  or access ADB. Those are separate parent integration gates. A2 owns the
  independent hand-derived full-state fixture corpus.
