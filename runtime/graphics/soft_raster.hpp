#ifndef GT4_NATIVE_SOFT_RASTER_HPP
#define GT4_NATIVE_SOFT_RASTER_HPP

#include "gs_state.hpp"
#include <array>
#include <cstddef>
#include <cstdint>
#include <string_view>
#include <vector>

namespace compat::raster {

// Synthetic fixed-point RGBA framebuffer, not a hardware GS rasterizer.
using Pixel = std::array<std::uint8_t, 4>; // R, G, B, A, unscaled register bytes.
constexpr std::uint32_t hard_dimension_limit = 2048;
constexpr std::size_t hard_pixel_limit = 2097152;
constexpr std::uint64_t hard_sample_limit = 16777216;
constexpr std::size_t no_primitive = static_cast<std::size_t>(-1);

struct Viewport {
    std::uint32_t width = 0, height = 0;
    std::uint16_t origin_x_16 = 0, origin_y_16 = 0;
    Pixel clear = {0, 0, 0, 0};
};
struct Limits {
    std::size_t pixels = hard_pixel_limit;
    std::uint64_t samples = hard_sample_limit;
    std::size_t primitives = gs::hard_primitive_limit;
    std::size_t vertices = gs::hard_vertex_limit;
};
enum class Status : std::uint8_t {
    ok, invalid_limits, invalid_viewport, pixel_budget,
    gif_rejected, gs_rejected, malformed_assembly, invalid_primitive,
    unsupported_primitive, unsupported_flags, primitive_budget,
    vertex_budget, sample_budget, allocation_failure
};
std::string_view status_name(Status status) noexcept;

struct Result {
    Status status = Status::invalid_viewport;
    gif::Status gif_status = gif::Status::ok;
    gs::Status gs_status = gs::Status::ok;
    std::size_t error_offset = 0;
    std::size_t error_primitive = no_primitive;
    std::uint32_t width = 0, height = 0;
    std::uint64_t samples_tested = 0, pixels_written = 0;
    std::vector<Pixel> pixels; // Row-major, origin top-left.
};

// A successful packet-local assembly is immutable. Any failure returns
// zero dimensions/counts and no pixels. Input raw/decoded fields are checked.
Result render(const gs::Result& assembly, const Viewport& viewport,
              Limits limits = {}) noexcept;

// Convenience chain. The caller owns a valid readable span. Parsing and
// assembly errors are propagated by status/offset with no partial pixels.
Result render_packet(const std::uint8_t* data, std::size_t size,
                     const Viewport& viewport, Limits limits = {},
                     gif::Limits packet_limits = {},
                     gs::Limits assembly_limits = {}) noexcept;

} // namespace compat::raster
#endif
