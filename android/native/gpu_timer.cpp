// Optional original GLES timing diagnostic. No GS or guest/game data.
#include <jni.h>
#include <EGL/egl.h>
#include <GLES2/gl2.h>
#include <GLES2/gl2ext.h>
#include <array>
#include <chrono>
#include <cstring>
#include <limits>
#include "gpu_timer_ring.h"

namespace {
constexpr std::size_t kCapacity = 8;
constexpr jint kDisjoint = -1, kFailed = -2;
using Clock = std::chrono::steady_clock;
struct Timer {
    EGLContext context = EGL_NO_CONTEXT;
    PFNGLGENQUERIESEXTPROC gen = nullptr;
    PFNGLDELETEQUERIESEXTPROC del = nullptr;
    PFNGLBEGINQUERYEXTPROC begin = nullptr;
    PFNGLENDQUERYEXTPROC end = nullptr;
    PFNGLGETQUERYIVEXTPROC getQuery = nullptr;
    PFNGLGETQUERYOBJECTUIVEXTPROC available = nullptr;
    PFNGLGETQUERYOBJECTUI64VEXTPROC result = nullptr;
    std::array<GLuint, kCapacity> ids{};
    std::array<Clock::time_point, kCapacity> started{};
    ps2kit::GpuTimerRing<kCapacity> ring{};
    GLint bits = 0;
    bool enabled = false;
};
// Exactly one bounded state per renderer thread, no native handles or heap
// allocations retained after the GL thread exits. Context loss abandons names.
thread_local Timer timer;

template<class F> F load(const char* name) {
    return reinterpret_cast<F>(eglGetProcAddress(name));
}
bool hasExtension(const char* list, const char* name) {
    if (!list) return false;
    const auto n = std::strlen(name);
    for (const char* p = list; (p = std::strstr(p, name)) != nullptr; p += n) {
        if ((p == list || p[-1] == ' ') && (p[n] == '\0' || p[n] == ' ')) return true;
    }
    return false;
}
bool current() {
    return timer.context != EGL_NO_CONTEXT && eglGetCurrentContext() == timer.context;
}
bool ok() { return glGetError() == GL_NO_ERROR; }
void closeTimer() {
    // Names are only valid in the owning context. No GPU wait or GL call on loss.
    if (current()) {
        if (timer.ring.active() >= 0 && timer.end) {
            timer.end(GL_TIME_ELAPSED_EXT);
            (void)ok();
        }
        if (timer.del) {
            for (GLuint id : timer.ids) if (id != 0) {
                timer.del(1, &id);
                (void)ok();
            }
        }
    }
    timer = Timer{};
}
jint failure() {
    closeTimer();
    return kFailed;
}
bool disjoint(GLint& flag) {
    flag = 0;
    glGetIntegerv(GL_GPU_DISJOINT_EXT, &flag);
    return ok();
}
bool validCounterValue(GLuint64 value, std::size_t slot) {
    // Spec allows undefined overflow. For <64-bit counters conservatively
    // discard if total CPU enqueue-to-retrieval wall duration might overflow.
    // Also reject an unsigned result that cannot fit a Java long or the counter.
    if (value > static_cast<GLuint64>(std::numeric_limits<jlong>::max())) return false;
    if (timer.bits < 64) {
        const GLuint64 limit = GLuint64{1} << timer.bits;
        const auto age = std::chrono::duration_cast<std::chrono::nanoseconds>(
            Clock::now() - timer.started[slot]).count();
        if (age < 0 || static_cast<GLuint64>(age) >= limit || value >= limit - 1) return false;
    }
    return true;
}
} // namespace

extern "C" JNIEXPORT void JNICALL
Java_org_dot_ps2kit_GpuTimer_nativeAbandon(JNIEnv*, jclass) {
    // onSurfaceCreated means a new EGL context. Never delete old-context names.
    timer = Timer{};
}

extern "C" JNIEXPORT void JNICALL
Java_org_dot_ps2kit_GpuTimer_nativeClose(JNIEnv*, jclass) {
    closeTimer();
}

extern "C" JNIEXPORT jint JNICALL
Java_org_dot_ps2kit_GpuTimer_nativeInit(JNIEnv*, jclass) {
    closeTimer();
    timer.context = eglGetCurrentContext();
    if (timer.context == EGL_NO_CONTEXT) return -3;
    const char* ext = reinterpret_cast<const char*>(glGetString(GL_EXTENSIONS));
    if (!ok()) return failure();
    if (!hasExtension(ext, "GL_EXT_disjoint_timer_query")) return -4;
    timer.gen = load<PFNGLGENQUERIESEXTPROC>("glGenQueriesEXT");
    timer.del = load<PFNGLDELETEQUERIESEXTPROC>("glDeleteQueriesEXT");
    timer.begin = load<PFNGLBEGINQUERYEXTPROC>("glBeginQueryEXT");
    timer.end = load<PFNGLENDQUERYEXTPROC>("glEndQueryEXT");
    timer.getQuery = load<PFNGLGETQUERYIVEXTPROC>("glGetQueryivEXT");
    timer.available = load<PFNGLGETQUERYOBJECTUIVEXTPROC>("glGetQueryObjectuivEXT");
    timer.result = load<PFNGLGETQUERYOBJECTUI64VEXTPROC>("glGetQueryObjectui64vEXT");
    if (!timer.gen || !timer.del || !timer.begin || !timer.end || !timer.getQuery ||
        !timer.available || !timer.result) return -5;
    timer.getQuery(GL_TIME_ELAPSED_EXT, GL_QUERY_COUNTER_BITS_EXT, &timer.bits);
    if (!ok()) return failure();
    if (timer.bits < 30 || timer.bits > 64) return -6;
    GLint existing = 0;
    timer.getQuery(GL_TIME_ELAPSED_EXT, GL_CURRENT_QUERY_EXT, &existing);
    if (!ok()) return failure();
    if (existing != 0) return -7; // Never interfere with another active timer.
    timer.gen(static_cast<GLsizei>(kCapacity), timer.ids.data());
    if (!ok()) return failure();
    for (std::size_t i = 0; i < kCapacity; ++i) {
        if (!timer.ids[i]) return failure();
        for (std::size_t j = 0; j < i; ++j)
            if (timer.ids[i] == timer.ids[j]) return failure();
    }
    GLint flag;
    if (!disjoint(flag)) return failure(); // Clear pre-window disjoint state.
    timer.enabled = true;
    return timer.bits;
}

extern "C" JNIEXPORT void JNICALL
Java_org_dot_ps2kit_GpuTimer_nativeDiscard(JNIEnv*, jclass) {
    if (current() && timer.enabled) timer.ring.invalidate();
}

extern "C" JNIEXPORT jint JNICALL
Java_org_dot_ps2kit_GpuTimer_nativePoll(JNIEnv* env, jclass, jlongArray buffer) {
    if (!timer.enabled || !current() || timer.ring.active() >= 0 || !buffer ||
        env->GetArrayLength(buffer) != static_cast<jsize>(kCapacity + 1)) return failure();
    std::array<jlong, kCapacity + 1> samples{};
    jint count = 0;
    GLint pre = 0, post = 0;
    if (!disjoint(pre)) return failure();
    if (pre) timer.ring.invalidate();
    // At most eight availability probes; no wait loop, glFinish or premature RESULT.
    for (std::size_t i = 0; i < kCapacity; ++i) {
        const int slot = timer.ring.front();
        if (slot < 0) break;
        const GLuint id = timer.ids[static_cast<std::size_t>(slot)];
        GLuint ready = 0;
        timer.available(id, GL_QUERY_RESULT_AVAILABLE_EXT, &ready);
        if (!ok()) return failure();
        if (!ready) break;
        if (timer.ring.frontValid()) {
            GLuint64 value = 0;
            timer.result(id, GL_QUERY_RESULT_EXT, &value);
            if (!ok()) return failure();
            if (validCounterValue(value, static_cast<std::size_t>(slot))) {
                samples[static_cast<std::size_t>(count++)] = static_cast<jlong>(value);
            } else ++samples[kCapacity];
        } else ++samples[kCapacity];
        timer.ring.popReady();
    }
    if (!disjoint(post)) return failure();
    if (pre || post) {
        // All outstanding queries are conservatively invalid; do not recycle
        // until each returns available. No samples escape a disjoint poll.
        timer.ring.invalidate();
        samples[kCapacity] += count;
        count = kDisjoint;
    }
    env->SetLongArrayRegion(buffer, 0, static_cast<jsize>(samples.size()), samples.data());
    if (env->ExceptionCheck()) return failure();
    return count;
}

extern "C" JNIEXPORT jint JNICALL
Java_org_dot_ps2kit_GpuTimer_nativeBegin(JNIEnv*, jclass) {
    if (!timer.enabled || !current() || timer.ring.active() >= 0) return failure();
    const int slot = timer.ring.start();
    if (slot < 0) return 0; // Ring full: skip rather than wait or overwrite.
    const auto i = static_cast<std::size_t>(slot);
    timer.started[i] = Clock::now();
    timer.begin(GL_TIME_ELAPSED_EXT, timer.ids[i]);
    if (!ok()) {
        // Begin failed, so don't issue End as if we own an active GL query.
        timer.ring.finish(false);
        return failure();
    }
    return 1;
}

extern "C" JNIEXPORT jint JNICALL
Java_org_dot_ps2kit_GpuTimer_nativeEnd(JNIEnv*, jclass, jboolean keep) {
    if (!timer.enabled || !current() || timer.ring.active() < 0) return failure();
    timer.end(GL_TIME_ELAPSED_EXT);
    const bool success = ok();
    timer.ring.finish(success && keep == JNI_TRUE);
    if (!success) return failure();
    return 1;
}