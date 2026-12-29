// Native host runner receives the same generated suite result as JNI does.
#include <cstdio>
#include <cstring>
#include <exception>
#include <limits>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif

extern "C" const char* ps2_aot_run_suite();
extern "C" const char* ps2_aot_boot();
extern "C" const char* ps2_aot_boot_mapped();
extern "C" unsigned ps2_aot_shard_count();
extern "C" const char* ps2_aot_run_shard(unsigned index);

extern "C" bool ps2_aot_frame(unsigned x,unsigned char* dst,unsigned size);

namespace {
// Canonical unsigned decimal only: no sign, whitespace, leading zeros,
// alternate bases, partial consumption, or arithmetic wrap.
bool parse_index(const char* text, unsigned& index) {
    if (*text == '\0' || (*text == '0' && text[1] != '\0')) return false;
    unsigned value = 0;
    for (const char* p = text; *p; ++p) {
        if (*p < '0' || *p > '9') return false;
        const unsigned digit = static_cast<unsigned>(*p - '0');
        if (value > (std::numeric_limits<unsigned>::max() - digit) / 10u) return false;
        value = value * 10u + digit;
    }
    index = value;
    return true;
}
} // namespace

int main(int argc, char** argv) {
#ifdef _WIN32
    if (_setmode(_fileno(stdout), _O_BINARY) == -1) {
        std::fputs("Unable to set stdout binary mode\n", stderr);
        return 3;
    }
#endif
    try {
        // The report count is metadata only; it does not run any guest fixture.
        if (argc == 2 && std::strcmp(argv[1], "--shard-count") == 0) {
            if (std::printf("%u\n", ps2_aot_shard_count()) < 0 || std::fflush(stdout) != 0) {
                std::fputs("Failed to write native AOT shard count\n", stderr);
                return 3;
            }
            return 0;
        }
        if (argc == 3 && std::strcmp(argv[1],"--frame")==0) {
            unsigned x=0;
            unsigned char rgba[2560];
            if (!parse_index(argv[2],x) || !ps2_aot_frame(x,rgba,sizeof rgba)) {
                std::fputs("Frame unavailable or invalid axis\n",stderr);
                return 2;
            }
            return std::fwrite(rgba,1,sizeof rgba,stdout)==sizeof rgba && !std::fflush(stdout)?0:3;
        }
        const char* json = nullptr;
        if (argc==2 && std::strcmp(argv[1],"--boot")==0) {
            json=ps2_aot_boot();
        } else if (argc==2 && std::strcmp(argv[1],"--boot-mapped")==0) {
            json=ps2_aot_boot_mapped();
        } else if (argc == 1) {
            json = ps2_aot_run_suite();
            if (json == nullptr) {
                std::fputs("Native AOT legacy suite unavailable; use --shard INDEX\n", stderr);
                return 2;
            }
        } else if (argc == 3 && std::strcmp(argv[1], "--shard") == 0) {
            unsigned index = 0;
            if (!parse_index(argv[2], index)) {
                std::fputs("Invalid AOT shard index (canonical unsigned decimal required)\n", stderr);
                return 2;
            }
            if (index >= ps2_aot_shard_count()) {
                std::fputs("Native AOT shard index out of range\n", stderr);
                return 2;
            }
            json = ps2_aot_run_shard(index);
        } else {
            std::fputs("Usage: ps2kit-host [--boot | --boot-mapped | --shard-count | --shard INDEX | --frame X]\n", stderr);
            return 2;
        }
        if (json == nullptr) {
            std::fputs("Native AOT shard returned null\n", stderr);
            return 2;
        }
        const std::size_t count = std::strlen(json);
        constexpr std::size_t max_report_bytes = 2u * 1024u * 1024u;
        if (count == 0 || count > max_report_bytes) {
            std::fputs("Native AOT report exceeds 2 MiB or is empty\n", stderr);
            return 2;
        }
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
