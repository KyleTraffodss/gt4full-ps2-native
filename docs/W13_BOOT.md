# W13 synthetic disc startup

## What runs

The CPU page action **Boot synthetic disc** invokes a single compiled entry
through JNI. The host equivalent is --boot. Both use ps2_aot_boot and the
same generated function as fixture A67 in the third partition. The
standalone report has one fixture. Its raw bytes and fresh run receipt are
stored privately as boot-results.json and boot-results.json.sha256.json.
A successful write only proves persistence. Compare the actual register,
memory, step and fault state with the pinned host oracle before accepting it.

The new fixture profile is separate from the existing fixed-address test
ELF schema. tools/synthetic_boot.py emits a little-endian MIPS ELF32 and
a minimal 32-sector ISO9660 test image. The builder forbids preset guest
registers and the W9 host-service marker mode for this profile. The
translator checks ELF layout, image digest and byte identity against a
regeneration, including when a changed image has an updated digest.
It statically translates the RX instructions with the authored base PC.
The generated program embeds the image and expected RX words, never
the oracle results. No interpreter, JIT, BIOS or vendor runtime is linked.

At runtime the loader checks the primary descriptor, terminator, both
byte orders, record lengths, unique root names and sector ownership.
It reads SYSTEM.CNF and resolves its BOOT2 path to DEMO.ELF;1, skipping
the earlier decoy. It validates the ELF header, executable entry, RX and RW
program headers and compares every code word with the AOT binding. A
failure leaves the destination page and entry untouched. On success it
zeros the page, copies the eight initialized bytes and returns e_entry.
The emitted indirect-target dispatch transfers control to that guest PC.

## Startup oracle

The RX base is 0x00120000, with entry at 0x00120008. Starting at the
first instruction would fault on an unmapped read. The program initializes
gp to 0x00200000 and reserves a 16-byte stack frame below 0x00201000.
It saves the harness return address, calls a function at 0x00120038,
loads 24 in the call delay slot, adds 17 and increments in the return
delay slot. It stores 42, observes zero in BSS, restores the stack and
returns to the fixture sentinel. Expected count is 16 guest steps.
The oracle checks all 32 register values and the complete 4096-byte page.
The page starts poisoned before mapping so missing zero-fill is visible.

## Scope

Only one generated volume, root-only names, a strict one-line BOOT2
grammar, and a single bound ELF with two fixed PT_LOAD positions are
supported. This fixture is not a physical disc master. The loader has
no route to external storage. It cannot translate a different executable
at runtime. No hybrid UDF reader, retail boot chain, EE kernel, general
memory map or full device scheduler is implied. The next useful gate is
support for variable load layouts and multiple disjoint segments with
permissions, followed by calls across separately compiled functions.

## Physical acceptance

Use the W12 battery and thermal gates before installation and each test.
Verify the installed APK SHA-256 against CHECKPOINT.md. On the CPU page
select Boot synthetic disc. Check that the new receipt differs from any
previous run, index is zero, total is one, byte count matches and SHA-256
of boot-results.json equals both the receipt and the pinned standalone
host report. Compare all three fresh CPU partitions with the pinned host
and verify all 196 states. Repeat the standalone action after restarting
the application. Keep receipts, device logs and any identifiers private.

### W13 physical verification after reconnect

No subagents. Installed the same signed W13 build over the prior debug
package and confirmed its on-device APK SHA-256. Both the initial boot
and a fresh boot after stopping and relaunching this app produced the
host's exact 8919 bytes, including 16 steps, return 42 and restored stack.
All three partition receipts and both boot receipts had distinct run IDs.
The first driver run stopped on window focus loss after two partitions
(exit 1). The resumed driver rechecked them and completed the full
196-state oracle and 46 HLE assertions (exit 0). One PSS reading was
70604 KiB. Cold restart and private slot replay at X=11 passed (exit 0).
Battery samples across the commands ranged from 39.6 to 40.2 C
(113 readings). No retail media or sustained rendering tested.
