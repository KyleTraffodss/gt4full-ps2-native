# W10 partitions and raster

The generated selector indexes existing translated functions in corpus order.
Copy the returned ASCII JSON before another report call on the same thread.
The C ABI returns null for invalid indices and for full runs over 192.
The host defaults to full mode. Use --shard-count and --shard INDEX for
zero-based partitions of up to 96 rows, at most four. Invalid CLI calls
exit 2 with no stdout. All reports retain the 2097152 byte ceiling.
The host build runs each partition twice and records SHA-256 in shards.json.
The oracle rejects reordered, missing, duplicated, oversized or changed
rows and checks the rejoined bytes against the legacy stream where available.
Run tests/check_shard_abi.py with the pinned clang++ executable to exercise
the selector with instrumented rows at 192, 193 and 384.

Android offers numbered partitions and legacy mode where supported.
A single worker verifies bounded JSON and readback. Each successful partition
writes files/fixture-results-shard-N.json and a .sha256.json sidecar last.
Require a fresh run ID and matching length, index, count and digest before
accepting device evidence. A missing or stale sidecar invalidates that pair.
Existing fixture-results.json remains separate. Explicit export uses the
last verified report during the session. Only counts and digest are shown.
Physical testing requires NONE or LIGHT and an unlatched guard.

## Software pixels

Build tests/soft_raster_test.cpp in C++17 with runtime/graphics/gif_packet.cpp,
gs_state.cpp and soft_raster.cpp. Pass an output path to save 256 bytes of RGBA.
The packet path assembles untextured points, lines and triangles. Coordinates
use four fractional bits, with floor for points, inclusive integer lines,
center samples and a top-left edge rule for triangles. Bounds limit the entire
frame before drawing. Interpolated colors use integer rounding. The oracle
checks clipped scanlines, overlap, shared edges, winding, shading, malformed
state and truncation. There is no depth, texture, blending or GS timing model.

## Depth investigation

The pinned [parallel-gs shader](https://github.com/Arntzen-Software/parallel-gs/blob/e687f142dfdbe5ce43539528a45496023f74fa2d/gs/shaders/swizzle_utils.h#L352-L477)
adds base before XOR 24 for Z32, Z24, Z16 and Z16S. This agrees with the
[PCSX2 reference](https://github.com/PCSX2/pcsx2/blob/1ea747fccc0cda0cf609b26b0ece8639674e0eee/pcsx2/GS/GSLocalMemory.h)
from W9. Neither implementation establishes PS2 hardware behavior.

Rehashed W9 stock sources at d21b8ac6cdb50e76e9f5417619cc07d5b4b4dac9.
An ignored C++ harness invoked stock offset and write functions for all
four modes at base blocks 0..63, width 2, every block in a page, first and
last pixels and first pixel shifted one page in each axis. Writes matched
the stock address. Against the independent final-XOR bit oracle 18432 of
24576 differed (exit 3). Aligned bases 0 and 32 matched 768/768.
Per format at base 1, 8, 16, 24 and 31 differences were respectively
12, 96, 96, 96 and 12 of 96. Keep these paths unsupported pending hardware
evidence. No vendor patches, source or binaries are included.
