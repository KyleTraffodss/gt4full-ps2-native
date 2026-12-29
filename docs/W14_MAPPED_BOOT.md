# W14 segmented startup

The CPU page in debug build 0.14.0 offers **Boot mapped ELF**. It uses
the same asynchronous worker, one-shot battery guard and private report
path as W13. The two actions use separate filenames. Only authored discs
embedded at build time can enter either action.

## What runs

The synthetic-disc-v2 builder emits four ELF32 PT_LOAD headers sorted
by virtual address. File offsets are independent of this order. The
translator validates the disc against its ELF, decodes code at its actual
guest addresses and generates C++ labels. A missing delay instruction
across a gap rejects translation. A direct jump into data also rejects
translation. Indirect jumps dispatch only to compiled instruction PCs,
with the harness return sentinel reserved for JR.

The C++ loader follows the authored BOOT2 record and validates address
order, file slots, flags, extent bounds, entry and both code bindings
before publishing the mapping. The two RX spans and constant span borrow
immutable bytes from the embedded disc. The RW page starts with file
bytes followed by zero-filled BSS. Scalar reads check the entire width
within one span. Stores to protected spans fault before mutation.

| A68 role | Virtual address | File offset | Bytes in file | Bytes in memory |
|---|---|---|---|---|
| RX startup | 0x140000 | 4096 | 56 | 56 |
| RX helper | 0x180000 | 2048 | 20 | 20 |
| R constants | 0x1a0000 | 7168 | 4 | 4 |
| RW data and stack | 0x240000 | 10240 | 4 | 4096 |

Entry 0x140008 skips a trap. JAL saves a link across the gap and its
delay slot reads 24. The helper reads 17 from the constant span, adds
it and increments the result in the JR delay slot. The caller restores
the original return address from the stack, observes zero-filled memory
and returns 42 after 17 steps. The saved link to the harness remains at
RW offset 4088. A69 also starts in the second code span with RW below
both code spans, reads an instruction as data and returns its value plus
one. Five other A69 cases check stores into RX and R, an eight-byte read
from four bytes, a gap read and an indirect jump into RW.

## Reproduction and acceptance

Run the serial checks in [BUILD.md](../BUILD.md). The host checks 203
states in three partitions. Both standalone actions must match their
partition rows on two invocations. The first mapped fixture in manifest
order is the standalone target. The W13 report and original 192-state
report remain pinned by hash.

On the authorized test handset verify the installed debug APK hash.
Sample battery temperature before and throughout each short test. Stop
above 45 C, on missing telemetry or at Android CRITICAL or higher.
Keep sustained rendering paused during SEVERE. Select both boot actions,
then each CPU partition and the HLE self-test. Check fresh private
receipts, index, count, byte length and SHA-256, compare raw reports to
the pinned host and run the independent state oracle. Restart the app
and repeat both startup actions. Load the existing private synthetic slot
and verify the saved bytes and resulting frame. Keep device logs local.

## Limits

Only two code spans, one constant span and one writable page fit this
profile. Addresses are page aligned in the bounded test arena. The
serialized state contains the writable page. The constant and code bytes
are checked through loader tests and guest reads. There are no dynamic
relocations, general EE memory map, kernel, IOP scheduler, external media
execution or retail boot claim. Both code spans currently share one
generated C++ function. A useful next test would put caller and callee
in independent translation units while preserving register state, delay
slots, fault PCs and the common instruction budget.

## Measured outcome

Source a928c3d160316c60776bd50bdf32f4dcf6548a9f passed both host
and physical ARM64 checks including app restart. The mapped report was
8924 bytes in every run. The initial and restarted processes produced
distinct receipts. See [checkpoint](../CHECKPOINT.md) for all report
hashes, monitored temperature range, regression skips and scope.
