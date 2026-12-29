#ifndef GT4_NATIVE_SYNTHETIC_HLE_SELFTEST_HPP
#define GT4_NATIVE_SYNTHETIC_HLE_SELFTEST_HPP

#include <string>

namespace compat::synthetic_hle {
// No user input, file access, BIOS, guest execution or external clock.
std::string run_selftest_json();
} // namespace compat::synthetic_hle
#endif
