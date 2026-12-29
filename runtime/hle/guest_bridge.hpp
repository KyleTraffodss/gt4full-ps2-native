#ifndef GT4_NATIVE_SYNTHETIC_HLE_GUEST_BRIDGE_HPP
#define GT4_NATIVE_SYNTHETIC_HLE_GUEST_BRIDGE_HPP

#include "services.hpp"

namespace compat::synthetic_hle {

// A bounded, synthetic little-endian ABI, NOT a PS2 syscall interface.
// The trusted caller supplies a real writable, disjoint, single-owner span.
// Addresses in the guest packet are integers, never host pointers.
struct GuestMemory {
    std::uint8_t* data = nullptr;
    std::size_t size = 0;
    std::uint64_t base = 0;
};
enum class GuestCode : std::uint32_t {
    ok = 0,
    bad_memory = 1,
    bad_request = 2,
    bad_reply = 3,
    invalid_packet = 4,
    unsupported_service = 5,
    host_only_service = 6,
    bad_payload = 7,
    overlapping_output = 8,
    service_error = 9
};
// The caller may return code (and service_status on service_error) in its
// synthetic result registers. Failures do not write a reply or change memory.
struct GuestResult {
    GuestCode code = GuestCode::ok;
    Status service_status = Status::ok;
};

constexpr std::size_t guest_max_memory = 4096;
constexpr std::size_t guest_request_size = 40;
constexpr std::size_t guest_reply_size = 64;

GuestResult invoke_guest(Runtime& runtime, GuestMemory memory,
                         std::uint64_t request_address,
                         std::uint64_t reply_address) noexcept;

} // namespace compat::synthetic_hle
#endif
