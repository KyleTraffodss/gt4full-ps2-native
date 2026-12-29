// Native fixture bridge: no guest data, interpreter, JIT, or test oracle.
#include <jni.h>
#include <exception>
#include <cstddef>

extern "C" const char* ps2_aot_run_suite();
extern "C" const char* ps2_aot_boot();
extern "C" const char* ps2_aot_boot_mapped();
extern "C" unsigned ps2_aot_shard_count();
extern "C" const char* ps2_aot_run_shard(unsigned index);

namespace {
constexpr unsigned max_shards = 4;
constexpr unsigned legacy_max_shards = 2;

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

bool valid_count(unsigned count) { return count > 0 && count <= max_shards; }

jstring copy_report(JNIEnv* env, const char* json) {
    if (json == nullptr) return fail(env, "Native AOT report returned null");
    // Generated fixture JSON is ASCII. Copy the thread-local shard string
    // now, before another native shard invocation can invalidate its pointer.
    // Both legacy and shard paths retain the existing 2 MiB hard bound.
    constexpr std::size_t max_report_bytes = 2u * 1024u * 1024u;
    std::size_t length = 0;
    while (length <= max_report_bytes && json[length] != '\0') {
        if (static_cast<unsigned char>(json[length]) > 0x7fu)
            return fail(env, "Native AOT report contains non-ASCII bytes");
        ++length;
    }
    if (length == 0 || length > max_report_bytes)
        return fail(env, "Native AOT report exceeds 2 MiB or is empty");
    jstring result = env->NewStringUTF(json);
    if (result == nullptr && !env->ExceptionCheck())
        return fail(env, "Unable to create Java string for native AOT result");
    return result;
}
} // namespace

extern "C" JNIEXPORT jint JNICALL
Java_org_dot_ps2kit_MainActivity_nativeFixtureShardCount(JNIEnv* env, jobject) {
    try {
        const unsigned count = ps2_aot_shard_count();
        if (!valid_count(count)) {
            fail(env, "Native fixture partition count outside 1..4");
            return 0;
        }
        return static_cast<jint>(count);
    } catch (const std::exception&) {
        fail(env, "Native AOT count threw a C++ exception");
    } catch (...) {
        fail(env, "Native AOT count threw an unknown exception");
    }
    return 0;
}

extern "C" JNIEXPORT jstring JNICALL
Java_org_dot_ps2kit_MainActivity_nativeRunFixtures(JNIEnv* env, jobject) {
    try {
        const unsigned count = ps2_aot_shard_count();
        if (!valid_count(count) || count > legacy_max_shards)
            return fail(env, "Legacy full suite unavailable; use bounded partitions");
        return copy_report(env, ps2_aot_run_suite());
    } catch (const std::exception&) {
        return fail(env, "Native AOT suite threw a C++ exception");
    } catch (...) {
        return fail(env, "Native AOT suite threw an unknown exception");
    }
}

extern "C" JNIEXPORT jstring JNICALL
Java_org_dot_ps2kit_MainActivity_nativeRunFixtureShard(JNIEnv* env, jobject, jint index) {
    try {
        const unsigned count = ps2_aot_shard_count();
        if (!valid_count(count) || index < 0 || static_cast<unsigned>(index) >= count)
            return fail(env, "Native AOT partition index outside range");
        return copy_report(env, ps2_aot_run_shard(static_cast<unsigned>(index)));
    } catch (const std::exception&) {
        return fail(env, "Native AOT partition threw a C++ exception");
    } catch (...) {
        return fail(env, "Native AOT partition threw an unknown exception");
    }
}

extern "C" bool ps2_aot_frame(unsigned x,unsigned char* dst,unsigned size);

extern "C" JNIEXPORT jbyteArray JNICALL
Java_org_dot_ps2kit_MainActivity_nativeFrame(JNIEnv* env, jobject, jint axis) {
    try {
        unsigned char rgba[32*20*4];
        if (axis<0 || !ps2_aot_frame(static_cast<unsigned>(axis),rgba,sizeof rgba)) {
            fail(env,"Frame input or AOT execution failed");
            return nullptr;
        }
        auto result=env->NewByteArray(sizeof rgba);
        if (result) env->SetByteArrayRegion(result,0,sizeof rgba,reinterpret_cast<const jbyte*>(rgba));
        return result;
    } catch (...) {
        fail(env,"Native frame execution failed");
        return nullptr;
    }
}

extern "C" JNIEXPORT jstring JNICALL
Java_org_dot_ps2kit_MainActivity_nativeBootDisc(JNIEnv* env, jobject) {
    try {
        return copy_report(env,ps2_aot_boot());
    } catch (...) {
        return fail(env,"Synthetic boot failed");
    }
}

extern "C" JNIEXPORT jstring JNICALL
Java_org_dot_ps2kit_MainActivity_nativeBootMapped(JNIEnv* env, jobject) {
    try {
        return copy_report(env,ps2_aot_boot_mapped());
    } catch (...) {
        return fail(env,"Mapped boot failed");
    }
}
