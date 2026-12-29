#include "guest_bridge.hpp"

#include <algorithm>
#include <array>
#include <limits>

namespace compat::synthetic_hle {
namespace {
using U64 = std::uint64_t;
using U32 = std::uint32_t;
using Byte = std::uint8_t;

constexpr U64 limit = std::numeric_limits<U64>::max();
bool valid_memory(GuestMemory memory) noexcept {
    return memory.size <= guest_max_memory &&
           (memory.size == 0 || memory.data != nullptr) &&
           memory.size <= limit - memory.base;
}
// The half-open window's endpoint is representable. The subtraction check
// accepts zero-length spans at the endpoint without forming invalid pointers.
bool offset(GuestMemory memory, U64 address, U64 length, std::size_t& out) noexcept {
    if (address < memory.base || length > memory.size) return false;
    const U64 delta = address - memory.base;
    if (delta > memory.size - length) return false;
    out = static_cast<std::size_t>(delta);
    return true;
}
U64 get64(const Byte* p) noexcept {
    U64 n = 0;
    for (unsigned i = 0; i < 8; ++i) n |= U64(p[i]) << (8 * i);
    return n;
}
U32 get32(const Byte* p) noexcept {
    U32 n = 0;
    for (unsigned i = 0; i < 4; ++i) n |= U32(p[i]) << (8 * i);
    return n;
}
void put64(Byte* p, U64 n) noexcept {
    for (unsigned i = 0; i < 8; ++i) p[i] = static_cast<Byte>(n >> (8 * i));
}
void put32(Byte* p, U32 n) noexcept {
    for (unsigned i = 0; i < 4; ++i) p[i] = static_cast<Byte>(n >> (8 * i));
}
GuestResult fail(GuestCode code) noexcept { return {code, Status::ok}; }
} // namespace

GuestResult invoke_guest(Runtime& runtime, GuestMemory memory,
                         U64 request_address, U64 reply_address) noexcept {
    if (!valid_memory(memory)) return fail(GuestCode::bad_memory);
    std::size_t request_offset{}, reply_offset{};
    if (!offset(memory, request_address, guest_request_size, request_offset))
        return fail(GuestCode::bad_request);
    if (!offset(memory, reply_address, guest_reply_size, reply_offset))
        return fail(GuestCode::bad_reply);

    // Snapshot packet fields so the request may alias a subsequent output.
    const Byte* packet = memory.data + request_offset;
    Request request{};
    request.service = get32(packet);
    if (get32(packet + 4) != 0) return fail(GuestCode::invalid_packet);
    request.handle = get64(packet + 8);
    request.value = get64(packet + 16);
    const U64 payload_address = get64(packet + 24);
    const U64 payload_length = get64(packet + 32);

    std::array<Byte, Runtime::max_read> staging{};
    std::array<char, Runtime::max_name_size> name{};
    std::size_t payload_offset{};
    bool copy_read = false;
    const bool no_payload = payload_address == 0 && payload_length == 0;
    switch (static_cast<Service>(request.service)) {
    case Service::open_blob:
        if (request.handle != 0 || request.value != 0)
            return fail(GuestCode::invalid_packet);
        if (payload_length == 0 || payload_length > name.size() ||
            !offset(memory, payload_address, payload_length, payload_offset))
            return fail(GuestCode::bad_payload);
        // Keep the name's bytes stable, even if the successful reply overlaps it.
        // Preserve non-ASCII bit patterns for the preexisting name validator.
        for (std::size_t i = 0; i < static_cast<std::size_t>(payload_length); ++i)
            name[i] = static_cast<char>(memory.data[payload_offset + i]);
        request.name = std::string_view(name.data(), static_cast<std::size_t>(payload_length));
        break;
    case Service::read_blob:
        if (request.value != 0) return fail(GuestCode::invalid_packet);
        if (payload_length > staging.size() ||
            !offset(memory, payload_address, payload_length, payload_offset))
            return fail(GuestCode::bad_payload);
        // Two competing outputs are rejected for their entire declared spans,
        // even if the runtime would perform a short read or be at EOF.
        if (payload_length != 0 &&
            payload_offset < reply_offset + guest_reply_size &&
            reply_offset < payload_offset + static_cast<std::size_t>(payload_length))
            return fail(GuestCode::overlapping_output);
        request.destination = staging.data();
        request.destination_capacity = static_cast<std::size_t>(payload_length);
        request.count = request.destination_capacity;
        copy_read = true;
        break;
    case Service::seek_blob:
        if (!no_payload) return fail(GuestCode::invalid_packet);
        break;
    case Service::close_blob:
    case Service::timer_poll:
    case Service::timer_cancel:
        if (request.value != 0 || !no_payload) return fail(GuestCode::invalid_packet);
        break;
    case Service::timer_create:
        if (request.handle != 0 || !no_payload) return fail(GuestCode::invalid_packet);
        break;
    case Service::clock_now:
    case Service::input_read:
        if (request.handle != 0 || request.value != 0 || !no_payload)
            return fail(GuestCode::invalid_packet);
        break;
    case Service::clock_inject:
    case Service::input_inject:
        // Clock and control states are injected only by the trusted harness.
        return fail(GuestCode::host_only_service);
    default:
        return fail(GuestCode::unsupported_service);
    }

    // Every output span has been prevalidated. All Runtime errors preserve
    // its state; never copy from staging or write a reply on a service error.
    const Response response = runtime.invoke(request);
    if (response.status != Status::ok) return {GuestCode::service_error, response.status};

    // Fixed, byte-addressed LE reply, independent of host padding/alignment.
    std::array<Byte, guest_reply_size> reply{};
    put64(reply.data(), response.handle);
    put64(reply.data() + 8, response.value);
    put64(reply.data() + 16, response.transferred);
    put32(reply.data() + 24, response.signaled ? 1u : 0u);
    put64(reply.data() + 32, response.input.sequence);
    put64(reply.data() + 40, response.input.captured_at);
    put32(reply.data() + 48, response.input.buttons);
    put32(reply.data() + 52, static_cast<U32>(response.input.x));
    put32(reply.data() + 56, static_cast<U32>(response.input.y));

    if (copy_read && response.transferred != 0)
        std::copy_n(staging.data(), response.transferred, memory.data + payload_offset);
    std::copy(reply.begin(), reply.end(), memory.data + reply_offset);
    return {};
}

} // namespace compat::synthetic_hle
