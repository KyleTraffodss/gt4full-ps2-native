// Synthetic fixture self-test only. No PS2 BIOS, retail game or guest syscall execution.
#include <jni.h>
#include "hle/selftest.hpp"

namespace {
jstring fail(JNIEnv* env) {
    if (!env->ExceptionCheck()) {
        const auto error = env->FindClass("java/lang/IllegalStateException");
        if (error != nullptr) {
            env->ThrowNew(error, "Native synthetic HLE self-test failed to return a bounded report");
            env->DeleteLocalRef(error);
        }
    }
    return nullptr;
}
}
extern "C" JNIEXPORT jstring JNICALL
Java_org_dot_ps2kit_MainActivity_nativeRunHleSelfTest(JNIEnv* env, jobject) {
    try {
        const auto json = compat::synthetic_hle::run_selftest_json();
        constexpr std::size_t max_report_bytes = 16 * 1024;
        if (json.empty() || json.size() > max_report_bytes) return fail(env);
        // Output is ASCII-only authored labels, status names, and numbers.
        auto result = env->NewStringUTF(json.c_str());
        return result ? result : fail(env);
    } catch (...) {
        return fail(env);
    }
}
