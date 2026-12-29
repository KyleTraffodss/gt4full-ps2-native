# W11 interactive synthetic program

Use the CPU page on an authorized cool device. Draw runs the default axis
at 12. Left and Right step through 0..24. Save writes one private demo slot.
Move again, then Load to replay the saved input and compare the pixels.
The worker publishes a compact digest and nearest-neighbor preview. These
actions each compute one 32x20 frame. No continuous gameplay loop is implied.
Recreation keeps the selected axis. A cold launch requires an explicit Load
to read saved state. This slot never edits any external save or card.

## Execution boundary

The authored A65 ELF uses the same generated native function as partition
2 and the interactive bridge. The harness injects the selected X axis into
a fresh synthetic HLE Runtime. Guest service 0xf120 reads input into data
offset 64. LW and SLLV compute fixed-point X and SH updates four XYZ2
coordinates in a 208-byte GIF packet at offset 128. The new marker
0x03fffecd uses r4 for its address and r5 for its length. As with W9 this
is an explicit synthetic BREAK opt-in only, prohibited in delay slots.
The frame marker returns status zero and the number of accepted writes
in r2 and r3 on success. Invalid spans and invalid frames fault. Only
normal guest return with a complete image releases pixels to the caller.
The external frame entry requires exactly one translated program using
the marker and an exact 2560-byte destination. No guest decoding at runtime.

SLLV masks the variable count to five bits, shifts the low word and sign
extends the result. A66 covers a count of 63 and a reserved encoding.
This is a scalar subset. No vector, commercial ABI or syscall claim.
All source in this path is toolkit code. The isolated upstream GPL runtime,
its generated programs and reference implementations remain excluded.

## Verification

The committed host build checks all three reports. It requires explicit
exit 2 on a full run at 195 rows and checks the frozen W9/W10 byte digest
of the first 192. The host option --frame X returns raw top-left RGBA.
For every legal X, the test calculates independent scanlines and checks
every channel of every pixel. Invalid positions must fail without output.
frames.json in the ignored build directory contains one digest per axis.

The 70-byte AOTF v1 slot stores magic, version, X, SHA-256 of RGBA, and
SHA-256 of the first 38 bytes. This detects corruption, without providing
authentication. Load compares the entire slot with a freshly encoded
render before committing the new UI position. This is a synthetic replay
test. Existing SAF savegame, folder-v1 and restricted PSU features remain
separate. A full device acceptance run requires fresh partition receipts,
host digest equivalence and matching frame digests after save and replay.
