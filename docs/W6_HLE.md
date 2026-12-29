# Wave 6: synthetic HLE service fixture

Scope: isolated portable C++17 runtime and native host runner. This demonstrates an authored virtual-data service boundary, an injected monotonic clock, bounded timer tokens and input snapshots. The service numbers are **fixture-only**. They do not correspond to PS2 syscalls, BIOS, IOP, GS, storage, controller or real operating-system interfaces. No commercial executable, game asset, ISO, BIOS, save or soundtrack is loaded; no emulator is wrapped. AOT guest integration, real PS2 service semantics and Android/device integration are not implemented by this fixture.

## Contract

The trusted fixture harness supplies at most four immutable authored byte blobs, each at most 4096 bytes and combined at most 8192 bytes, copied after whole-mount validation. Names are case-sensitive ASCII identifiers of at most 32 characters, never beginning with a dot or containing consecutive dots. Only letters, digits, hyphen, underscore and dot are accepted. No filesystem APIs, paths, write services or arbitrary host input exist. Mount is once per runtime. Each open handle has its own position. At most eight live handles, eight live timers and 1024 bytes per read are supported. Count must not exceed the explicitly declared destination capacity. The C++ caller must provide a real writable span of that capacity; this is not an arbitrary guest-pointer validation layer. A future guest adapter must validate guest memory before invoking. EOF returns a short or zero length successful read, with position advanced by bytes copied. Absolute seek may target EOF but not beyond it. Unknown services, invalid/stale handles, missing names and invalid values are explicit errors; errors return zero outputs and rejected read/seek does not mutate position or destination. Closed IDs are never reused; exhaustion is explicit. There is no dynamic allocation or native clock/device dependency in the runtime.

- 0xf101 open: name -> handle plus blob size; 0xf102 read: handle, destination/capacity/count -> bytes transferred and position; 0xf103 seek: handle, absolute value -> position; 0xf104 close: handle.
- 0xf110 clock_now -> ticks; 0xf111 clock_inject: value -> new ticks. The trusted harness supplies unsigned 64-bit ticks, no wall clock or sleep semantics. Non-decreasing only, equal accepted.
- 0xf112 timer_create: delay -> token, checked deadline, immediate-ready when delay zero; 0xf113 timer_poll: token -> signaled plus remaining ticks (zero if expired); 0xf114 timer_cancel: token. Expiration remains latched until cancellation. Overflow, stale IDs and pool exhaustion fail explicitly.
- 0xf120 input_read -> snapshot and present flag; 0xf121 input_inject: snapshot from trusted harness. Snapshot has positive increasing sequence, timestamp equal to current injected clock, 16 button bits, and symmetric x/y limits [-32767,32767]. Initially absent and all-zero; invalid injection preserves prior snapshot. No direct hardware read.

Unused request fields are ignored; all requests are typed fixture-host calls, not a wire format or a guest syscall ABI. The runtime is single-thread-owned; guest scheduling, concurrency, external devices and interrupt/timing fidelity are outside this scope.

## Native runner

From project root, using the documented pinned host toolchain:

```powershell
& '.\toolchains\host-only\llvm-mingw-20261020-ucrt-x86_64\bin\clang++.exe' -std=c++17 -O2 -Wall -Wextra -Werror -pedantic -static runtime/hle/services.cpp tests/hle_runner.cpp -o build-tools/hle-w6-runner-static.exe
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& '.\build-tools\hle-w6-runner-static.exe'
exit $LASTEXITCODE
```

The runner independently checks authored bytes (including zero and high bytes), mount rollback, validation and capacities, cursor independence, EOF, destination sentinels, closed tokens, timer boundary/overflow, monotonic clock regression, invalid input snapshots and independent deterministic replays against a literal expected vector. A nonzero exit indicates failure. Host and device results must be reported separately; native x86-64 success is not Android ARM64 or PS2/game compatibility evidence.

## Observed Windows host evidence

Compiler: pinned LLVM-MinGW clang 23.1.4, target x86_64-w64-windows-gnu, version exit 0.
- Initial nonstatic build: compile_exit=0, 90624-byte executable SHA-256 3864BAC971B183BA55F83BD85DB93F7E1FBDCE7002A62868B76113DC87E42F1B. Runtime exit was exactly runner_exit=-1073741515 (0xC0000135), also when the toolchain bin was included in the process-local PATH. PE import inspection exit 0 identified libc++.dll and libunwind.dll along with standard Windows CRT/kernel imports; the exact dependency responsible for the load failure was not identified.
- Static command above: static_compile_exit=0. Executable 1470464 bytes, SHA-256 48FBFBB2BB6BE86A9E2FFC8ECF80360FF4CC528F85FB17CD43A3CD6F0B2D9D21.
- Actual stdout: SYNTHETIC_HLE checks=102 passed=102 failed=0
- runner_exit=0.

Result: PASS for the isolated native synthetic host fixture, including independent runtime replay. This is not binary reproducibility proof (the reported executable is one build), AOT integration proof, Android/ARM64 device evidence, or an assertion about GT4/PS2 service compatibility.
