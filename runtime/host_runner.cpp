// Native host runner receives the same generated suite result as JNI does.
#include <cstdio>
#include <cstring>
#include <exception>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif

extern "C" const char* ps2_aot_run_suite();

int main() {
#ifdef _WIN32
    if (_setmode(_fileno(stdout), _O_BINARY) == -1) {
        std::fputs("Unable to set stdout binary mode\n", stderr);
        return 3;
    }
#endif
    try {
        const char* const json = ps2_aot_run_suite();
        if (json == nullptr) {
            std::fputs("Native AOT suite returned null\n", stderr);
            return 2;
        }
        const std::size_t count = std::strlen(json);
        if (std::fwrite(json, 1, count, stdout) != count || std::fflush(stdout) != 0) {
            std::fputs("Failed to write native AOT suite output\n", stderr);
            return 3;
        }
        return 0; // Meaning: delivery only, NOT semantic correctness.
    } catch (const std::exception&) {
        std::fputs("Native AOT suite threw a C++ exception\n", stderr);
        return 2;
    } catch (...) {
        std::fputs("Native AOT suite threw an unknown exception\n", stderr);
        return 2;
    }
}
