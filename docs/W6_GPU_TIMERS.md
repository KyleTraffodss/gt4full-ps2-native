# W6 A5 - optional real elapsed GPU timing and bounded diagnostic draw requests

## Scope / actual meaning

This is still the original GLES scene/blit diagnostic from W5, not a PS2
Graphics Synthesizer, emulator, game workload, GT4 playback or GT4 FPS.
The W5 device advertised GL_EXT_disjoint_timer_query; that advertisement
alone did not measure GPU execution. W6 adds optional native query calls
to the existing ps2kit library (no new permission, dependency, APK build
configuration or device setting). Code is generic and uses no commercial
game data or assets.

Official specification:
https://registry.khronos.org/OpenGL/extensions/EXT/EXT_disjoint_timer_query.txt
(version 9, 2020-11-20, sections 5.3 and 6.1.9; timer results are in
nanoseconds, disjoint events invalidate results, zero counter width
means no usable information; availability prevents requesting a result
that is not ready). Entry points use NDK r28c GLES2/gl2ext.h declarations
and EGL eglGetProcAddress; no Java approximation of GPU duration.

## Implementation and measurement boundaries

- GpuDiagnosticView owns GpuTimer on the GLSurfaceView renderer thread.
  Java and native GL context must independently advertise the exact
  extension token; EGL context, all seven EXT entry pointers, elapsed
  counter width (30..64 bits), unused current elapsed target and eight
  distinct nonzero query IDs must pass before enabling. The native helper
  rejects GL errors and exposes explicit NOT_MEASURED reasons through Java.
  A missing JNI link disables optional timing, not the original renderer.
- Each measured frame brackets only scene+blit GL submission with
  glBeginQueryEXT/glEndQueryEXT using GL_TIME_ELAPSED_EXT. The returned
  elapsed duration from EXT is distinct from the separately sampled CPU
  wall time of drawing/submitting scene+blit. Counter precision and tiler
  implementation are driver-dependent. It does not measure swap,
  compositor/display presentation, scanout or game FPS; no rate derived
  from GPU elapsed is presented as FPS.
- Native state is fixed-size renderer-thread-local, no application heap
  handle and no retained query allocation on thread exit. Exactly eight
  pending names are reused only after QUERY_RESULT_AVAILABLE_EXT confirms
  completion; at most eight probes per poll, with early exit on oldest
  not-ready. QUERY_RESULT_EXT is fetched using unsigned 64-bit API only
  when available. A full ring skips new timings instead of waiting.
  No glFinish, busy polling, synchronous result wait or unbounded queue.
  Known unsupported entry points/counter widths/errors fail closed.
- GPU_DISJOINT_EXT is checked before and after polling. Disjoint clears
  the rolling metrics window and invalidates all pending and newly
  retrieved samples conservatively. Invalid pending names remain in
  the bounded queue until actually available; they are not reused early.
  Saturating/possibly overflowing results on a narrower counter are
  rejected using enqueue-to-retrieval CPU age and raw range; signed Java
  long overflow is also rejected. Failed scene submissions are discarded.
  Driver-defined zero durations are allowed rather than fabricated.
- Rolling GPU metrics store at most 240 returned nanosecond values;
  report median, nearest-rank p95/p99, sample count, ring-full skips,
  discards and disjoint count. With zero valid results or unsupported
  path, status explicitly says NOT_MEASURED. Reset on context, logical
  resolution, surface size, active mode or requested cap change; prior
  pending samples are invalidated. Lost contexts abandon their old names
  without deleting those in a new context; inactive rendering may delete
  names in their owning context; otherwise non-preserved EGL context
  destruction releases GL resources. JNI owner state resets on recreation.
- CPU callback-arrival intervals/work metrics remain separate. CPU
  submission timing is taken inside the query pair but excludes timer
  initialization, polling, begin and end API overhead. Callback intervals
  naturally include Android/driver scheduling and pacing. Query creation,
  error checks and readiness checks may have driver overhead; no absolute
  non-stall or identical CPU-performance claim is made.
- To reduce unnecessary load, the view remains RENDERMODE_WHEN_DIRTY.
  One request-owned main-handler callback schedules the next request no
  sooner than the monotonic callback-arrival deadline for the requested
  cap, using a ceiling millisecond delay. It is canceled on explicit
  request changes or terminal rendering failure; no sleep on GL/main
  thread, busy loop, forced refresh rate or permanent worker. External
  surface/lifecycle-triggered draws and Android scheduling can affect
  observed rate, so cap is requested rather than claimed achieved.
  Default 30, public UI-thread setTargetFps(30 or 60). Active mode, size
  and cap changes reset measurement windows. MainActivity/A6 handles
  thermal state and stopping the visible diagnostic at SEVERE; no
  thermal or OS settings altered by A5.
- Build script includes gpu_timer.cpp and gpu_timer_ring.h in required
  files/source SHA256 manifest, and passes the .cpp to the existing
  NDK ARM64 compile. Existing EGL/GLESv2 link, debug-only APK, final
  reproducibility source hash gate and all other steps preserved.

## Lightweight verification on Windows (not device proof)

Executed in project workspace, isolated build-tools output:
W6-gpu-check-ed695eb0cb8948df84a6cec695cf4e8b

- NDK clang++ --target=aarch64-linux-android28 -std=c++17 -Wall -Wextra
  -Werror -fsyntax-only android/native/gpu_timer.cpp: exit 0.
- Host llvm-mingw clang++ -std=c++17 -Wall -Wextra -Werror -static
  tests/gpu_timer_ring_test.cpp: compile exit 0; test exit 0.
  Synthetic ring assertions include single active, full capacity skip,
  reuse only after pop, invalidation retaining slots, invalidated old
  pending results and new valid query after invalidation.
- Host Java GpuTimerStatsTest: compile and run exit 0. Synthetic
  metrics only (bounded wrap, reset, zero and negative samples).
- Existing GpuFrameStatsTest: run exit 0; callback/work metrics unchanged.
- Targeted Java8 javac against installed SDK35 android.jar for
  GpuTimer, GpuFrameStats and GpuDiagnosticView: exit 0, four Java8
  compiler option warnings, no source errors.
- PowerShell build script parser: PASS, no parse errors.
- No full APK build, Git action, phone access, GPU timer result, observed
  display/presentation FPS or actual GT4 execution by A5. Parent/QA
  must build exact integrated revision and perform any physical acceptance
  only when the user authorizes another device session. In particular,
  no further access to phone during/after the stopped thermal test.

## Future physical acceptance (not performed)

After an authorized installation on the actual device, verify exact new
build/version and show original diagnostics at selected sizes. Confirm
cap settings and FBO actual dimensions. Capture status with either genuine
valid returned EXT durations/sample count or explicit NOT_MEASURED
reason. Check a resolution/cap/mode/context reset does not preserve stale
samples and that Canvas remains separate. Record hardware identity and
thermal conditions separately; never infer query result or retail-game
performance from extension advertisement. Honor the thermal guard and
stop on severe, without claiming the incomplete test passed.