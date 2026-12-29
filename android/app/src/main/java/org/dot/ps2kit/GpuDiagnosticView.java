package org.dot.ps2kit;

import android.content.Context;
import android.opengl.GLES20;
import android.opengl.GLSurfaceView;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;

import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.FloatBuffer;
import java.util.Locale;

import javax.microedition.khronos.egl.EGLConfig;
import javax.microedition.khronos.opengles.GL10;

/**
 * A real original GLES2 diagnostic, separate from PS2 emulation and Java Canvas diagnostics.
 * Draws to an RGBA texture-backed framebuffer at the selected logical size, then letterboxes
 * that texture to the actual surface. CPU-side onDrawFrame timings are not GPU/present timings.
 */
public final class GpuDiagnosticView extends GLSurfaceView {
    public interface Listener {
        /** Called on the Android main thread, at most ~1 Hz during steady rendering. */
        void onGpuStatus(String status);
    }

    private final Handler ui = new Handler(Looper.getMainLooper());
    private final Listener listener;
    private final Object statusLock = new Object();
    private volatile Request request = new Request(false, 480, 30);
    private Request scheduledOwner;
    private final Runnable nextFrame = () -> {
        synchronized (statusLock) {
            if (scheduledOwner != request || !request.active) return;
            scheduledOwner = null;
            requestRender();
        }
    };
    private volatile String status = "GPU diagnostic inactive (no GL capability or frame measurement yet).";

    private static final class Request {
        final boolean active;
        final int height, targetFps;
        Request(boolean active, int height, int targetFps) {
            this.active = active; this.height = height; this.targetFps = targetFps;
        }
    }

    public GpuDiagnosticView(Context context, Listener listener) {
        super(context);
        this.listener = listener;
        // API 28+; use the framework's standard compatible EGL config chooser.
        setEGLContextClientVersion(2);
        setPreserveEGLContextOnPause(false);
        setRenderer(new SceneRenderer());
        setRenderMode(RENDERMODE_WHEN_DIRTY);
    }

    /** Must be called on the UI thread. Supported logical heights: 480/540/720/1080. */
    public void setLogicalHeight(int height) {
        requireMainThread();
        logicalWidth(height); // validate before changing any state
        Request old = request;
        if (old.height == height) return;
        applyRequest(new Request(old.active, height, old.targetFps));
    }

    /**
     * UI-thread mode switch. Initially inactive. Pair entering the visible foreground GPU mode
     * with onResume(), and leaving/pausing with onPause(), once per lifecycle transition.
     */
    public void setActive(boolean active) {
        requireMainThread();
        Request old = request;
        if (old.active == active) return;
        applyRequest(new Request(active, old.height, old.targetFps));
    }

    /** UI-thread requested GL draw cap. Does not change the display refresh rate. */
    public void setTargetFps(int targetFps) {
        requireMainThread();
        if (targetFps != 30 && targetFps != 60) throw new IllegalArgumentException("Expected 30 or 60 FPS cap");
        Request old = request;
        if (old.targetFps == targetFps) return;
        applyRequest(new Request(old.active, old.height, targetFps));
    }

    public String getStatus() { return status; }

    private static void requireMainThread() {
        if (Looper.myLooper() != Looper.getMainLooper())
            throw new IllegalStateException("GPU diagnostic mode/size changes require UI thread");
    }

    private void applyRequest(Request next) {
        synchronized (statusLock) {
            request = next;
            scheduledOwner = null;
            ui.removeCallbacks(nextFrame);
            status = next.active
                    ? "Requested " + logicalWidth(next.height) + "x" + next.height
                        + " logical GLES2 target; waiting for actual framebuffer verification."
                    : "GPU diagnostic inactive; timing window stopped.";
        }
        // Keep WHEN_DIRTY even while active. Only successful frames schedule the next request.
        requestRender();
        if (listener != null && next.active) listener.onGpuStatus(status);
    }

    private void scheduleFrame(Request owner, long arrivalNs) {
        final long intervalNs = (1_000_000_000L + owner.targetFps - 1) / owner.targetFps;
        final long remaining = Math.max(0, intervalNs -
                (SystemClock.elapsedRealtimeNanos() - arrivalNs));
        final long delayMs = (remaining + 999_999L) / 1_000_000L;
        synchronized (statusLock) {
            if (request != owner || !owner.active) return;
            ui.removeCallbacks(nextFrame);
            scheduledOwner = owner;
            ui.postDelayed(nextFrame, delayMs);
        }
    }

    private static int logicalWidth(int height) {
        switch (height) {
            case 480: return 854;
            case 540: return 960;
            case 720: return 1280;
            case 1080: return 1920;
            default: throw new IllegalArgumentException("Unsupported GPU logical height: " + height);
        }
    }

    private void publish(Request owner, String message, boolean failed) {
        synchronized (statusLock) {
            if (request != owner || !owner.active) return;
            status = message;
            if (failed) {
                scheduledOwner = null;
                ui.removeCallbacks(nextFrame);
            }
        }
        ui.post(() -> {
            if (request != owner || !owner.active || !status.equals(message)) return;
            // Terminal error stops the controlled request loop until explicit mode/size change.
            // scheduleFrame is called only after successful rendering.
            if (listener != null) listener.onGpuStatus(message);
        });
    }

    private static final String SCENE_VS =
            "attribute vec2 aPosition;\n" +
            "attribute vec3 aColor;\n" +
            "uniform vec2 uRotation;\n" +
            "uniform float uAspect;\n" +
            "varying vec3 vColor;\n" +
            "void main(){\n" +
            "  vec2 p=vec2(uRotation.x*aPosition.x-uRotation.y*aPosition.y,\n" +
            "              uRotation.y*aPosition.x+uRotation.x*aPosition.y);\n" +
            "  gl_Position=vec4(p.x*uAspect,p.y,0.0,1.0);\n" +
            "  vColor=aColor;\n" +
            "}\n";
    private static final String SCENE_FS =
            "precision mediump float;\n" +
            "varying vec3 vColor;\n" +
            "void main(){ gl_FragColor=vec4(vColor,1.0); }\n";
    private static final String BLIT_VS =
            "attribute vec2 aPosition;\n" +
            "attribute vec2 aUv;\n" +
            "varying vec2 vUv;\n" +
            "void main(){ gl_Position=vec4(aPosition,0.0,1.0); vUv=aUv; }\n";
    private static final String BLIT_FS =
            "precision mediump float;\n" +
            "uniform sampler2D uTexture;\n" +
            "varying vec2 vUv;\n" +
            "void main(){ gl_FragColor=texture2D(uTexture,vUv); }\n";

    private static FloatBuffer floats(float... values) {
        FloatBuffer f = ByteBuffer.allocateDirect(values.length * 4)
                .order(ByteOrder.nativeOrder()).asFloatBuffer();
        f.put(values).position(0);
        return f;
    }

    private final class SceneRenderer implements Renderer {
        private final FloatBuffer triangle = floats(
                0.0f, 0.77f, 1f, 0.20f, 0.13f,
                -0.71f, -0.52f, 0.15f, 0.95f, 0.32f,
                0.65f, -0.52f, 0.12f, 0.47f, 1f);
        private final FloatBuffer quad = floats(
                -1f,-1f,0f,0f, 1f,-1f,1f,0f,
                -1f, 1f,0f,1f, 1f, 1f,1f,1f);

        private final GpuFrameStats stats = new GpuFrameStats();
        private final GpuTimer gpuTimer = new GpuTimer();
        private Request seen, failure;
        private int surfaceW, surfaceH, maxTex, maxViewportW, maxViewportH;
        private int sceneProgram, blitProgram;
        private int scenePos, sceneColor, sceneRotation, sceneAspect, blitPos, blitUv, blitSampler;
        private int framebuffer, frameTexture, fboWidth, fboHeight;
        private int outputW, outputH, outputX, outputY;
        private boolean glIdentified;
        private String vendor, rendererName, version, glslVersion;
        private boolean timerQueryAdvertised;
        private long animationOrigin, lastStatusNs;
        private double setupMs;

        @Override public void onSurfaceCreated(GL10 ignored, EGLConfig config) {
            // New GL context: old names no longer valid; do not delete them in a different context.
            sceneProgram = blitProgram = framebuffer = frameTexture = 0;
            fboWidth = fboHeight = 0;
            surfaceW = surfaceH = 0;
            glIdentified = false;
            gpuTimer.contextCreated();
            seen = failure = null;
            resetTiming();
        }

        @Override public void onSurfaceChanged(GL10 ignored, int width, int height) {
            surfaceW = width;
            surfaceH = height;
            resetTiming();
        }

        private void resetTiming() {
            stats.reset();
            gpuTimer.resetWindow();
            animationOrigin = lastStatusNs = 0;
            setupMs = 0;
        }

        @Override public void onDrawFrame(GL10 ignored) {
            Request desired = request;
            if (seen != desired) {
                seen = desired;
                failure = null;
                resetTiming();
            }
            if (!desired.active) {
                // An optional dirty frame can release the FBO before the framework pauses.
                // If pause occurs first, the non-preserved EGL context releases those resources.
                try {
                    gpuTimer.close();
                    releaseFramebuffer();
                    GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER, 0);
                    GLES20.glClearColor(0.025f,0.035f,0.055f,1f);
                    GLES20.glClear(GLES20.GL_COLOR_BUFFER_BIT);
                } catch (RuntimeException ignoredInactive) { /* context may be disappearing */ }
                return;
            }
            if (failure == desired || surfaceW <= 0 || surfaceH <= 0) return;

            final long arrivalNs = SystemClock.elapsedRealtimeNanos();
            try {
                if (!glIdentified || sceneProgram == 0 || blitProgram == 0 ||
                        framebuffer == 0 || fboHeight != desired.height) {
                    long setupStart = SystemClock.elapsedRealtimeNanos();
                    identifyGl();
                    ensurePrograms();
                    ensureFramebuffer(logicalWidth(desired.height), desired.height);
                    setupMs = (SystemClock.elapsedRealtimeNanos() - setupStart) / 1e6;
                }
                updateOutputViewport();
                if (animationOrigin == 0) animationOrigin = arrivalNs;
                gpuTimer.init(timerQueryAdvertised);
                gpuTimer.poll(); // available old queries only, never wait for this frame
                final boolean timing = gpuTimer.begin();
                boolean submitted = false;
                final long begin = SystemClock.elapsedRealtimeNanos();
                long end;
                try {
                    drawScene(arrivalNs);
                    drawBlit();
                    checkGl("scene and blit submission");
                    end = SystemClock.elapsedRealtimeNanos();
                    submitted = true;
                } finally {
                    // Never include a failed draw, and keep query API CPU overhead
                    // outside the separately reported scene/blit submission duration.
                    if (timing) gpuTimer.end(submitted);
                }

                // CPU wall sampling starts after shader/FBO setup. GLSurfaceView swaps after return.
                // Only completed submissions enter the bounded interval and work windows.
                if (request != desired) return;
                stats.recordFrame(arrivalNs, end - begin);
                if (lastStatusNs == 0 || end - lastStatusNs >= 1_000_000_000L) {
                    lastStatusNs = end;
                    publish(desired, statusText(), false);
                }
                scheduleFrame(desired, arrivalNs);
            } catch (RuntimeException e) {
                failure = desired;
                // Best-effort safe cleanup/error background in this render context.
                try {
                    gpuTimer.close();
                    releaseFramebuffer();
                    releasePrograms();
                    GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER, 0);
                    GLES20.glDisable(GLES20.GL_SCISSOR_TEST);
                    GLES20.glClearColor(0.16f,0.025f,0.035f,1f);
                    GLES20.glClear(GLES20.GL_COLOR_BUFFER_BIT);
                } catch (RuntimeException ignoredErrorCleanup) { }
                publish(desired, "GPU DIAGNOSTIC ERROR — " + clean(e.toString())
                        + "\nNo successful target/FPS claim for this failed configuration."
                        + "\nSwitch to Canvas or reselect GPU/size to retry.", true);
            }
        }

        private void identifyGl() {
            if (glIdentified) return;
            vendor = clean(GLES20.glGetString(GLES20.GL_VENDOR));
            rendererName = clean(GLES20.glGetString(GLES20.GL_RENDERER));
            version = clean(GLES20.glGetString(GLES20.GL_VERSION));
            glslVersion = clean(GLES20.glGetString(GLES20.GL_SHADING_LANGUAGE_VERSION));
            String extensions = GLES20.glGetString(GLES20.GL_EXTENSIONS);
            timerQueryAdvertised = hasExtension(extensions, "GL_EXT_disjoint_timer_query");
            int[] value = new int[2];
            GLES20.glGetIntegerv(GLES20.GL_MAX_TEXTURE_SIZE, value, 0);
            maxTex = value[0];
            GLES20.glGetIntegerv(GLES20.GL_MAX_VIEWPORT_DIMS, value, 0);
            maxViewportW = value[0]; maxViewportH = value[1];
            checkGl("GL capability query");
            if ("unavailable".equals(version) || maxTex < 1 || maxViewportW < 1 || maxViewportH < 1)
                throw new IllegalStateException("Required GLES capabilities not available");
            glIdentified = true;
        }

        private void ensurePrograms() {
            if (sceneProgram != 0 && blitProgram != 0) return;
            releasePrograms();
            sceneProgram = link(SCENE_VS, SCENE_FS);
            blitProgram = link(BLIT_VS, BLIT_FS);
            scenePos = attribute(sceneProgram,"aPosition");
            sceneColor = attribute(sceneProgram,"aColor");
            sceneRotation = uniform(sceneProgram,"uRotation");
            sceneAspect = uniform(sceneProgram,"uAspect");
            blitPos = attribute(blitProgram,"aPosition");
            blitUv = attribute(blitProgram,"aUv");
            blitSampler = uniform(blitProgram,"uTexture");
            checkGl("shader setup");
        }

        private void ensureFramebuffer(int w, int h) {
            if (framebuffer != 0 && fboWidth == w && fboHeight == h) return;
            if (w > maxTex || h > maxTex || w > maxViewportW || h > maxViewportH)
                throw new IllegalStateException("Requested " + w + "x" + h +
                        " exceeds GL limit (texture " + maxTex + ", viewport " +
                        maxViewportW + "x" + maxViewportH + ")");
            releaseFramebuffer();
            int[] id = new int[1];
            GLES20.glGenTextures(1,id,0); frameTexture = id[0];
            if (frameTexture == 0) throw new IllegalStateException("No FBO color texture");
            GLES20.glBindTexture(GLES20.GL_TEXTURE_2D,frameTexture);
            GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D,GLES20.GL_TEXTURE_MIN_FILTER,GLES20.GL_LINEAR);
            GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D,GLES20.GL_TEXTURE_MAG_FILTER,GLES20.GL_LINEAR);
            GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D,GLES20.GL_TEXTURE_WRAP_S,GLES20.GL_CLAMP_TO_EDGE);
            GLES20.glTexParameteri(GLES20.GL_TEXTURE_2D,GLES20.GL_TEXTURE_WRAP_T,GLES20.GL_CLAMP_TO_EDGE);
            GLES20.glTexImage2D(GLES20.GL_TEXTURE_2D,0,GLES20.GL_RGBA,w,h,0,
                    GLES20.GL_RGBA,GLES20.GL_UNSIGNED_BYTE,null);
            checkGl("allocate logical RGBA FBO texture");
            GLES20.glGenFramebuffers(1,id,0); framebuffer = id[0];
            if (framebuffer == 0) throw new IllegalStateException("No framebuffer object");
            GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER,framebuffer);
            GLES20.glFramebufferTexture2D(GLES20.GL_FRAMEBUFFER,GLES20.GL_COLOR_ATTACHMENT0,
                    GLES20.GL_TEXTURE_2D,frameTexture,0);
            int result = GLES20.glCheckFramebufferStatus(GLES20.GL_FRAMEBUFFER);
            checkGl("framebuffer attachment");
            if (result != GLES20.GL_FRAMEBUFFER_COMPLETE)
                throw new IllegalStateException("FBO incomplete: 0x" + Integer.toHexString(result));
            GLES20.glViewport(0,0,w,h);
            int[] actual = new int[4];
            GLES20.glGetIntegerv(GLES20.GL_VIEWPORT,actual,0);
            checkGl("verify logical FBO viewport");
            if (actual[0] != 0 || actual[1] != 0 || actual[2] != w || actual[3] != h)
                throw new IllegalStateException("Driver did not accept exact FBO viewport");
            GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER,0);
            GLES20.glBindTexture(GLES20.GL_TEXTURE_2D,0);
            fboWidth = w; fboHeight = h;
        }

        private void updateOutputViewport() {
            if (surfaceW > maxViewportW || surfaceH > maxViewportH)
                throw new IllegalStateException("Actual surface exceeds GL viewport limits");
            outputW = surfaceW;
            outputH = (int)((long)surfaceW * fboHeight / fboWidth);
            if (outputH > surfaceH) {
                outputH = surfaceH;
                outputW = (int)((long)surfaceH * fboWidth / fboHeight);
            }
            if (outputW <= 0 || outputH <= 0)
                throw new IllegalStateException("No drawable aspect viewport");
            outputX = (surfaceW - outputW) / 2;
            outputY = (surfaceH - outputH) / 2;
        }

        private void drawScene(long arrivalNs) {
            GLES20.glBindTexture(GLES20.GL_TEXTURE_2D,0); // no sampling from target under draw
            GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER,framebuffer);
            GLES20.glViewport(0,0,fboWidth,fboHeight);
            GLES20.glDisable(GLES20.GL_DEPTH_TEST);
            GLES20.glDisable(GLES20.GL_CULL_FACE);
            GLES20.glDisable(GLES20.GL_BLEND);
            GLES20.glDisable(GLES20.GL_SCISSOR_TEST);
            GLES20.glColorMask(true,true,true,true);
            GLES20.glClearColor(0.035f,0.071f,0.13f,1f);
            GLES20.glClear(GLES20.GL_COLOR_BUFFER_BIT);
            GLES20.glUseProgram(sceneProgram);
            double angle = ((arrivalNs - animationOrigin) / 1e9 * Math.PI / 3.0) % (2.0*Math.PI);
            GLES20.glUniform2f(sceneRotation,(float)Math.cos(angle),(float)Math.sin(angle));
            GLES20.glUniform1f(sceneAspect,(float)fboHeight/fboWidth);
            GLES20.glBindBuffer(GLES20.GL_ARRAY_BUFFER,0);
            triangle.position(0);
            GLES20.glEnableVertexAttribArray(scenePos);
            GLES20.glVertexAttribPointer(scenePos,2,GLES20.GL_FLOAT,false,20,triangle);
            triangle.position(2);
            GLES20.glEnableVertexAttribArray(sceneColor);
            GLES20.glVertexAttribPointer(sceneColor,3,GLES20.GL_FLOAT,false,20,triangle);
            GLES20.glDrawArrays(GLES20.GL_TRIANGLES,0,3);
            GLES20.glDisableVertexAttribArray(scenePos);
            GLES20.glDisableVertexAttribArray(sceneColor);
        }

        private void drawBlit() {
            GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER,0);
            GLES20.glViewport(0,0,surfaceW,surfaceH);
            GLES20.glClearColor(0.012f,0.018f,0.025f,1f);
            GLES20.glClear(GLES20.GL_COLOR_BUFFER_BIT);
            GLES20.glViewport(outputX,outputY,outputW,outputH);
            GLES20.glUseProgram(blitProgram);
            GLES20.glActiveTexture(GLES20.GL_TEXTURE0);
            GLES20.glBindTexture(GLES20.GL_TEXTURE_2D,frameTexture);
            GLES20.glUniform1i(blitSampler,0);
            GLES20.glBindBuffer(GLES20.GL_ARRAY_BUFFER,0);
            quad.position(0);
            GLES20.glEnableVertexAttribArray(blitPos);
            GLES20.glVertexAttribPointer(blitPos,2,GLES20.GL_FLOAT,false,16,quad);
            quad.position(2);
            GLES20.glEnableVertexAttribArray(blitUv);
            GLES20.glVertexAttribPointer(blitUv,2,GLES20.GL_FLOAT,false,16,quad);
            GLES20.glDrawArrays(GLES20.GL_TRIANGLE_STRIP,0,4);
            GLES20.glDisableVertexAttribArray(blitPos);
            GLES20.glDisableVertexAttribArray(blitUv);
            GLES20.glBindTexture(GLES20.GL_TEXTURE_2D,0);
        }

        private String statusText() {
            return String.format(Locale.US,
                    "GPU SCENE/BLIT SUBMITTED — genuine GLES2 diagnostic, not PS2 GS\n" +
                    "GL vendor: %s\nGL renderer: %s\nGL version: %s | GLSL: %s\n" +
                    "FBO: %dx%d RGBA, COMPLETE | surface: %dx%d | letterbox: %dx%d\n" +
                    "GL limits: texture %d, viewport %dx%d | setup %.1f ms | %,d successful frames\n" +
                    "CPU draw-arrival: %s\nCPU scene/blit submission work: %s\n" +
                    "GL_EXT_disjoint_timer_query: %s\n%s\n" +
                    "Requested draw cap: %d/s (controlled requests; not display Hz)\n" +
                    "Recent up to %d samples; EGL swap/presentation NOT_MEASURED; no game FPS.",
                    vendor,rendererName,version,glslVersion,
                    fboWidth,fboHeight,surfaceW,surfaceH,outputW,outputH,
                    maxTex,maxViewportW,maxViewportH,setupMs,stats.frames(),
                    stats.arrivalSummary().arrivalText(),stats.workSummary().durationText(),
                    timerQueryAdvertised ? "advertised" : "not advertised",
                    gpuTimer.statusText(), seen.targetFps, GpuFrameStats.DEFAULT_CAPACITY);
        }

        private void releaseFramebuffer() {
            GLES20.glBindFramebuffer(GLES20.GL_FRAMEBUFFER,0);
            GLES20.glBindTexture(GLES20.GL_TEXTURE_2D,0);
            if (framebuffer != 0) GLES20.glDeleteFramebuffers(1,new int[]{framebuffer},0);
            if (frameTexture != 0) GLES20.glDeleteTextures(1,new int[]{frameTexture},0);
            framebuffer = frameTexture = fboWidth = fboHeight = 0;
        }
        private void releasePrograms() {
            GLES20.glUseProgram(0);
            if (sceneProgram != 0) GLES20.glDeleteProgram(sceneProgram);
            if (blitProgram != 0) GLES20.glDeleteProgram(blitProgram);
            sceneProgram = blitProgram = 0;
        }
    }

    private static void checkGl(String stage) {
        int e = GLES20.glGetError();
        if (e != GLES20.GL_NO_ERROR)
            throw new IllegalStateException(stage + " GL error 0x" + Integer.toHexString(e));
    }

    private static int compile(int kind, String source) {
        int shader = GLES20.glCreateShader(kind);
        if (shader == 0) throw new IllegalStateException("GL shader creation failed");
        GLES20.glShaderSource(shader,source);
        GLES20.glCompileShader(shader);
        int[] result = new int[1];
        GLES20.glGetShaderiv(shader,GLES20.GL_COMPILE_STATUS,result,0);
        if (result[0] != GLES20.GL_TRUE) {
            String detail = clean(GLES20.glGetShaderInfoLog(shader));
            GLES20.glDeleteShader(shader);
            throw new IllegalStateException("Shader compile failed: " + detail);
        }
        return shader;
    }

    private static int link(String vertex, String fragment) {
        int vs = 0, fs = 0, program = 0;
        try {
            vs = compile(GLES20.GL_VERTEX_SHADER,vertex);
            fs = compile(GLES20.GL_FRAGMENT_SHADER,fragment);
            program = GLES20.glCreateProgram();
            if (program == 0) throw new IllegalStateException("GL program creation failed");
            GLES20.glAttachShader(program,vs);
            GLES20.glAttachShader(program,fs);
            GLES20.glLinkProgram(program);
            int[] result = new int[1];
            GLES20.glGetProgramiv(program,GLES20.GL_LINK_STATUS,result,0);
            if (result[0] != GLES20.GL_TRUE)
                throw new IllegalStateException("Program link failed: " + clean(GLES20.glGetProgramInfoLog(program)));
            checkGl("program link");
            int linked = program;
            program = 0;
            return linked;
        } finally {
            if (vs != 0) GLES20.glDeleteShader(vs);
            if (fs != 0) GLES20.glDeleteShader(fs);
            if (program != 0) GLES20.glDeleteProgram(program);
        }
    }

    private static int attribute(int program, String name) {
        int n = GLES20.glGetAttribLocation(program,name);
        if (n < 0) throw new IllegalStateException("Missing shader attribute " + name);
        return n;
    }
    private static int uniform(int program, String name) {
        int n = GLES20.glGetUniformLocation(program,name);
        if (n < 0) throw new IllegalStateException("Missing shader uniform " + name);
        return n;
    }

    private static String clean(String value) {
        if (value == null || value.isEmpty()) return "unavailable";
        StringBuilder result = new StringBuilder(192);
        for (int i = 0; i < value.length() && result.length() < 192; i++) {
            char c = value.charAt(i);
            result.append(Character.isISOControl(c) ? ' ' : c);
        }
        return result.toString();
    }
    private static boolean hasExtension(String list, String name) {
        if (list == null) return false;
        for (String item : list.split(" ")) if (item.equals(name)) return true;
        return false;
    }
}
