# Wave 8: bounded synthetic guest-memory HLE ABI

## Scope and ownership

This original fixture adapter links a byte-addressed guest-memory window to the
existing W6 isolated HLE Runtime. It is not a PS2 BIOS, EE/IOP syscall table,
game loader, device driver, actual AOT instruction dispatch, or Android JNI
integration. It opens only immutable, previously mounted authored virtual blobs;
it has no host file/path API, real clock, external controller, ISO, save, or
commercial-title input. Existing services and Android application sources are
unchanged.

The trusted caller supplies GuestMemory(data, size, base) backed by a real
writable byte span disjoint from the Runtime and any host state. It is owned by
one thread; concurrent mutation and untrusted host pointer inputs are outside
this ABI. The window is at most 4096 bytes, matching the current synthetic AOT
fixture data window size, but the adapter deliberately does not integrate or
depend on AOT internals. A zero-size window may have null data. The endpoint
base+size must be representable in unsigned 64-bit; the subtraction-based
range check never forms a pointer to an unvalidated address. Empty payloads
must still have an address in [base, base+size] inclusive. Nonempty extents
must fit entirely in [base, base+size). Byte serialization supports unaligned
packet/payload offsets; no C++ struct layout, host endian, or host address is
exposed by the wire format.

## Request frame (40 bytes, little-endian)

| Offset | Width | Field |
|---:|---:|---|
| 0 | 4 | Service ID (W6 fixture numbering) |
| 4 | 4 | Reserved, required zero |
| 8 | 8 | Handle/token |
| 16 | 8 | Value |
| 24 | 8 | Payload address |
| 32 | 8 | Payload length |

Argument addresses and request/reply addresses supplied to invoke_guest are
unsigned 64-bit guest addresses, never guest-controlled native addresses.
All unused fields are required zero. For blob open, handle/value must be zero;
payload is exactly 1..32 name bytes (not terminated). The adapter snapshots
the name and delegates its ASCII identifier validation and case-sensitive
lookup to Runtime. For read, value must be zero; payload is a writable span
of count 0..1024 bytes. For seek, handle+absolute value; for close, handle.
For timer_create, delay value; timer_poll/timer_cancel take token in handle.
Clock_now and input_read have no arguments. Clock_inject and input_inject
are host-only; guest requests for these IDs are rejected. Unknown IDs are
rejected. The trusted host may still inject deterministic monotonic ticks and
control snapshots via the existing typed Runtime API.

## Reply frame (64 bytes, little-endian)

| Offset | Width | Field |
|---:|---:|---|
| 0 | 8 | Returned handle/token |
| 8 | 8 | Returned value |
| 16 | 8 | Bytes transferred |
| 24 | 4 | Signaled (0/1) |
| 28 | 4 | Reserved zero |
| 32 | 8 | Input sequence |
| 40 | 8 | Input captured_at |
| 48 | 4 | Input button bits |
| 52 | 4 | Input x (signed 32-bit two's-complement wire bits) |
| 56 | 4 | Input y (signed 32-bit two's-complement wire bits) |
| 60 | 4 | Reserved zero |

The reply is written only on success. Its fields are exactly the typed
Runtime Response data, all unused fields zero. GuestResult.code is a separate
synthetic register result with the fixed uint32 codes below. GuestResult's
service_status carries the existing typed Status only when code=service_error;
otherwise it is Status::ok. The wrapper does not alter any actual CPU register.

| Code | Meaning |
|---:|---|
| 0 | ok |
| 1 | bad_memory |
| 2 | bad_request |
| 3 | bad_reply |
| 4 | invalid_packet |
| 5 | unsupported_service |
| 6 | host_only_service |
| 7 | bad_payload |
| 8 | overlapping_output |
| 9 | service_error |

Error precedence is deliberately deterministic: window validity, request
extent, reply extent, reserved field, service allowlist, unused argument
fields, payload length/mapping, output overlap, existing Runtime validation.
An unrecognized or host-only ID is rejected without interpreting its payload.
Consequently malformed guest I/O can fail before Runtime's not_ready or
invalid_handle. The adapter guarantees no guest memory mutation on ANY
error. Runtime already guarantees no state changes on its service errors;
no invalid guest call reaches it before all output spans are checked.

Packet values and name bytes are snapshotted before invocation: the reply may
alias the request or the open name; a read's destination may alias the request.
The adapter rejects overlap of the nonempty **declared** read destination
span and reply frame before invoking Runtime, even if EOF would transfer
nothing or produce a shorter write. Immediately adjacent outputs and
empty spans are valid. A fixed 1024-byte stack staging buffer receives
virtual bytes; successful read copies only the actual transferred length,
leaving the tail untouched. The 64-byte fixed reply is then serialized.
There is no heap allocation, pointer from guest data, or path resolution.

## Actual native focused test

From the project root with the existing pinned LLVM-MinGW clang toolchain:

```powershell
$compiler='toolchains/host-only/llvm-mingw-20261020-ucrt-x86_64/bin/clang++.exe'
& $compiler -std=c++17 -O2 -Wall -Wextra -Werror -pedantic -static runtime/hle/services.cpp runtime/hle/guest_bridge.cpp tests/guest_hle_test.cpp -o build-tools/w8-guest-hle-host.exe
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& '.\build-tools\w8-guest-hle-host.exe'
exit $LASTEXITCODE
```

- compile_exit=0, actual Windows x86_64 executable (1,467,904 bytes).
- SHA256 953d09fa19c951c9cd54498977a5bbe9d46588c516a224712e986700b0dc3361.
- Run 1 stdout: SYNTHETIC_GUEST_HLE checks=84 passed=84 failed=0; exit 0.
- Run 2 same stdout; exit 0.
- Test includes exact full-memory comparisons, bad memory mapping/overflow
  (including high 64-bit guest base), malformed packets, service-specific
  precedence, virtual name restrictions, short/max/zero reads, aliasing,
  immutable authored data, cursor nonmutation on failed operations, stale
  handles/timers, trusted-only injections, deterministic clock/timer results,
  and independently literal LE input snapshot/negative-axis bytes.
- SHA256 guest_bridge.hpp bd93a8341ebc9098b80b00ad555cedcb38c22312b79f93916049fba618ddfe36
- SHA256 guest_bridge.cpp 7e33b25d7931bac870ac6efd022cb5824c58785a4fe5992dd6202b16a88a7ee1
- SHA256 guest_hle_test.cpp 9d1a3c43ac5130b7d14f8477190571a54ee4bf4ebca6907b59b29d9f26a12a52

This is PASS for the independent host-native bridge fixture. It is not a
binary-reproducibility assertion (one build was executed twice). ARM64,
Android integration, an AOT guest making these calls, genuine PS2 service
compatibility and retail-title FPS/boot are NOT RUN. The handset was not
accessed.
