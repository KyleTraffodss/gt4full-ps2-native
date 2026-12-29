#ifndef GT4_NATIVE_GS_STATE_HPP
#define GT4_NATIVE_GS_STATE_HPP

#include "gif_packet.hpp"
#include <array>
#include <cstddef>
#include <cstdint>
#include <string_view>
#include <vector>

namespace compat::gs {

// Strict synthetic primitive-list assembler, not a rasterizer or GS emulator.
// Every call has fresh logical state; no hardware power-on values are assumed.
enum class Topology : std::uint8_t { point = 0, line = 1, triangle = 3 };
enum class Status : std::uint8_t {
    ok, invalid_limits, input_rejected, malformed_packet, invalid_record,
    tag_budget, record_budget, vertex_budget, primitive_budget,
    unsupported_encoding, unsupported_register, invalid_prim_bits,
    unsupported_prim_flags, unsupported_primitive, missing_prim,
    missing_rgbaq, incomplete_primitive, allocation_failure
};
std::string_view status_name(Status status) noexcept;

constexpr std::size_t hard_vertex_limit = 12288;
constexpr std::size_t hard_primitive_limit = 4096;
struct Limits {
    std::size_t tags = gif::hard_tag_limit;
    std::size_t records = gif::hard_record_limit;
    std::size_t vertices = hard_vertex_limit;
    std::size_t primitives = hard_primitive_limit;
};

struct Vertex {
    // Raw GS fixed-point X/Y units, full unsigned Z, and raw RGBAQ bits.
    // No viewport conversion, interpolation, normalized color, or FP math.
    std::uint64_t xyz_raw = 0;
    std::uint64_t rgbaq_raw = 0;
    std::uint16_t x = 0, y = 0;
    std::uint32_t z = 0, q_bits = 0;
    std::uint8_t r = 0, g = 0, b = 0, a = 0;
};
struct Primitive {
    Topology topology = Topology::point;
    std::uint64_t prim_raw = 0;
    std::uint8_t count = 0;
    bool gouraud = false;
    std::array<Vertex, 3> vertices{}; // Nonparticipating entries remain zero.
};
struct Latches {
    std::uint64_t prim_raw = 0, rgbaq_raw = 0;
    bool prim_written = false, rgbaq_written = false;
};
struct Result {
    Status status = Status::input_rejected;
    std::size_t error_offset = 0;
    std::size_t vertex_count = 0;
    Latches latches{};
    std::vector<Primitive> primitives;
};

// Consume exactly one successful, complete gif::parse_packet result. The
// packet is immutable. Any error returns default latches, zero counts and an
// empty primitive list, including a failure after prior complete primitives.
// Active A+D or REGLIST PRIM/RGBAQ/XYZ2, canonical NOP and PACKED PRE only.
Result assemble(const gif::Result& packet, Limits limits = {}) noexcept;

} // namespace compat::gs
#endif
