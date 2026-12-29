# W5 A5 — native Android OpenGL ES diagnostic

## Scope and integration contract

This original shader/triangle fixture is a real GPU API submission path via Android
GLSurfaceView and GLES20. It is **not** the PS2 Graphics Synthesizer, game rendering,
GT4, an emulator, or a GPU benchmark comparable to a retail workload. It does not
use a commercial executable, texture, model, sound, or other game asset. The AOT CPU
fixture and Java Canvas diagnostics remain separate.

- New files: android/app/src/main/java/org/dot/ps2kit/GpuDiagnosticView.java,
  GpuFrameStats.java, and tests/GpuFrameStatsTest.java.
- MainActivity integration is owned by A3: construct lazily using
  new GpuDiagnosticView(context, status -> showStatus(status)). The view starts
  inactive (dirty render mode); setLogicalHeight accepts 480/540/720/1080
  (default 480). setActive(true) then onResume only when GPU mode is visible
  in the foreground. setActive(false) then onPause on exit or Activity pause,
  once per lifecycle transition. Keep the separate Canvas loop stopped in GPU
  mode; do not pause/resume the same GL view redundantly. getStatus returns the
  latest bounded text; the listener runs on the main/UI thread. Actual worker
  reports are guarded against stale mode/size results. No app-wide setting,
  wake lock, refresh-rate change, or shared storage permission added by A5.
- No GPU session is claimed from properties or Java compilation alone. Actual
  hardware GL context, visible rendering, lifecycle and driver identity need
  W5 install and real device observation. The framework itself negotiates the
  requested GLES2 context/EGL configuration; renderer-level shader, texture,
  framebuffer, viewport and GL errors stop continuous rendering with explicit
  error status. An asynchronous framework context-creation failure is not
  intercepted by this View; the separate Canvas path remains available for
  normal mode selection. Do not infer a successful fallback from a failed
  context creation.

## Actual render path implemented

The scene uses original GLSL ES attribute/uniform/varying shaders and direct
client FloatBuffers: three colored vertices, a continuously rotated triangle on
a solid background. The 16:9-like FBO logical sizes are precisely 854x480,
960x540, 1280x720, and 1920x1080. For the selected dimensions the renderer checks
GL_MAX_TEXTURE_SIZE and GL_MAX_VIEWPORT_DIMS, allocates an RGBA / UNSIGNED_BYTE
2D texture (linear sampling, clamp-to-edge), attaches it to a non-default
framebuffer, checks allocation errors and GL_FRAMEBUFFER_COMPLETE, sets and
reads back the exact logical viewport, and submits the original triangle.
It then unbinds the FBO and samples its texture into a quad on the actual
GLSurfaceView default framebuffer with aspect-preserving letterbox/pillarbox.
No fallback to a smaller target is labeled as the requested resolution.
This is a simple color-only attachment without depth/stencil; nominal
RGBA8 allocation estimate at 1920x1080 is 8,294,400 bytes, not measured GPU
memory/PSS. The renderer does not sample its color target while it is attached
for scene rendering. FBO texture/framebuffer are reallocated on logical size
change, with GL deletion of the prior owned resources. New EGL context resets
object names instead of deleting names belonging to a lost context; paused
GLSurfaceView does not preserve the EGL context. Shader compilation/link
status and attribute/uniform locations are checked; errors are surfaced instead
of silently claiming a successful render.

Once actual context queried and scene/blit submissions succeed the status
reports:

- actual GL_VENDOR, GL_RENDERER, GL_VERSION, GL_SHADING_LANGUAGE_VERSION;
- requested/verified logical framebuffer dimensions and COMPLETE status,
  actual surface dimensions, output letterbox dimensions and GL limits;
- number of successful CPU-side submissions, shader/FBO allocation setup time
  when allocation was needed in the current timing window (0 when no new setup);
- recent CPU wall intervals between successful onDrawFrame callback arrivals
  and CPU wall elapsed time spent submitting scene/blit GL commands;
- whether the exact GL_EXT_disjoint_timer_query token is advertised.
  The Java GLES20 API does not provide a verified EXT timer-query path here;
  no timer query operation was performed and GPU elapsed timing is explicitly
  NOT MEASURED even if advertised. Extension advertisement is not a tested
  query result.

## Timing limitations and measurements

SystemClock.elapsedRealtimeNanos() supplies monotonic wall timestamps.
GpuFrameStats stores at most the latest 240 intervals and 240 work samples
(3,840 bytes of long-array payload, excluding Java object overhead) and
resets on mode/size/surface/context changes to avoid counting paused gaps.
The first successful frame has no arrival delta. Arrival summary uses median,
nearest-rank p95/p99, 1000/median-ms callback invocation rate and 1000/mean of
slowest ceil(1%) interval-ms invocation rate. These are **CPU callback calls/s,
not presentation or GT4 FPS**. CPU work summary uses median and nearest-rank
p95/p99; zero work measurements are permitted due clock resolution. None
indicates GPU execution latency. No per-frame metric sorting: live UI is
updated roughly once per second from bounded samples. Callbacks are skipped
if their owner mode/size changed. Timing excludes initial allocation and
framework eglSwapBuffers, which occurs after onDrawFrame returns; work may
include CPU scheduling waits, driver submission blocking and GL error checks.
No glFinish, timer-query result, SurfaceFlinger timestamps, or presentation
timestamp inference. Actual screenshot/video/driver tests remain independent.
The existing Canvas 15-minute profiler remains separate and is not a GPU
profiler. There is no GPU raw JSON profile/15-minute acceptance in this W5
view, only live app-local diagnostic status.

## Verified lightweight tests

On the actual Windows project workspace:
- Pure Java GpuFrameStatsTest compiled with local JDK and ran exit 0:
  PASS bounded rolling callback/work metrics, null/zero handling, rates,
  reset, monotonic guard; synthetic clocks only.
- Targeted javac -source 8 -target 8 against installed Android SDK35
  android.jar compiled final GpuFrameStats.java and GpuDiagnosticView.java,
  8 class files, exit 0; four Java 8 option warnings, no compilation error.
  This was only standalone Java compilation, not actual APK/full app build.
- No ADB, phone access, full Android build, GPU context, device driver
  measurement, render output, FPS measurement or actual GT4 run by A5.

Reproduce the host metric test in PowerShell from project root:

    $out = Join-Path 'build-tools' ('gpu-metric-test-'+[Guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $out | Out-Null
    javac -encoding UTF-8 -d $out android/app/src/main/java/org/dot/ps2kit/GpuFrameStats.java tests/GpuFrameStatsTest.java
    if ($LASTEXITCODE -ne 0) { throw 'javac failed' }
    java -cp $out org.dot.ps2kit.GpuFrameStatsTest
    if ($LASTEXITCODE -ne 0) { throw 'host metric test failed' }

## Next physical acceptance (parent/QA)

After exact W5 source builds and updated app is installed on the authorized
device, select Render / GPU mode, observe original rotating colored triangle
and status. Verify actual GL identity strings (retain device specifics in
private evidence), choose all four logical sizes and verify complete target
dimensions, aspect viewport, and visible animation with no unexpected blank
frames. Leaving GPU mode or pausing/resuming must stop/resume owned rendering
without starting two simultaneous diagnostics. Report captured CPU callback
interval/work numbers only under this diagnostic and label unsupported or
unavailable measurements. Keep formal Canvas profiling and isolated AOT/save
proof distinct; no GT4 performance or GS compatibility claim.
