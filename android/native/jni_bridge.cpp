// Native fixture bridge: no guest data, interpreter, JIT, or test oracle.
#include <jni.h>
#include <exception>

extern "C" const char* ps2_aot_run_suite();

namespace {
jstring fail(JNIEnv* env, const char* message) {
    if (!env->ExceptionCheck()) {
        jclass error = env->FindClass("java/lang/IllegalStateException");
        if (error != nullptr) {
            env->ThrowNew(error, message);
            env->DeleteLocalRef(error);
        }
    }
    return nullptr;
}
} // namespace

extern "C" JNIEXPORT jstring JNICALL
Java_org_dot_ps2kit_MainActivity_nativeRunFixtures(JNIEnv* env, jobject) {
    try {
        const char* const json = ps2_aot_run_suite();
        if (json == nullptr) {
            return fail(env, "Native AOT suite returned null");
        }
        // Current fixture JSON is ASCII (IDs, status, hex and fault labels).
        // Copy untouched through JNI; independently validate on the caller side.
        jstring result = env->NewStringUTF(json);
        if (result == nullptr && !env->ExceptionCheck()) {
            return fail(env, "Unable to create Java string for native AOT result");
        }
        return result;
    } catch (const std::exception&) {
        return fail(env, "Native AOT suite threw a C++ exception");
    } catch (...) {
        return fail(env, "Native AOT suite threw an unknown exception");
    }
}
