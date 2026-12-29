#include "soft_raster.hpp"

#include <algorithm>
#include <new>
#include <stdexcept>
#include <utility>

namespace compat::raster {

std::string_view status_name(Status status) noexcept {
    switch (status) {
    case Status::ok: return "OK";
    case Status::invalid_limits: return "INVALID_LIMITS";
    case Status::invalid_viewport: return "INVALID_VIEWPORT";
    case Status::pixel_budget: return "PIXEL_BUDGET";
    case Status::gif_rejected: return "GIF_REJECTED";
    case Status::gs_rejected: return "GS_REJECTED";
    case Status::malformed_assembly: return "MALFORMED_ASSEMBLY";
    case Status::invalid_primitive: return "INVALID_PRIMITIVE";
    case Status::unsupported_primitive: return "UNSUPPORTED_PRIMITIVE";
    case Status::unsupported_flags: return "UNSUPPORTED_FLAGS";
    case Status::primitive_budget: return "PRIMITIVE_BUDGET";
    case Status::vertex_budget: return "VERTEX_BUDGET";
    case Status::sample_budget: return "SAMPLE_BUDGET";
    case Status::allocation_failure: return "ALLOCATION_FAILURE";
    }
    return "UNKNOWN_STATUS";
}

namespace {

Result fail(Status status, std::size_t index = no_primitive) noexcept {
    Result result;
    result.status = status;
    result.error_primitive = index;
    return result;
}
Result fail_gs(const gs::Result& assembly) noexcept {
    auto result = fail(Status::gs_rejected);
    result.gs_status = assembly.status;
    result.error_offset = assembly.error_offset;
    return result;
}
Status validate_target(const Viewport& viewport, const Limits& limits) noexcept {
    if (limits.pixels > hard_pixel_limit || limits.samples > hard_sample_limit ||
        limits.primitives > gs::hard_primitive_limit ||
        limits.vertices > gs::hard_vertex_limit) return Status::invalid_limits;
    if (!viewport.width || !viewport.height ||
        viewport.width > hard_dimension_limit || viewport.height > hard_dimension_limit)
        return Status::invalid_viewport;
    // Dimensions are capped before multiplication (at most 4194304).
    if (std::size_t{viewport.width} * viewport.height > limits.pixels)
        return Status::pixel_budget;
    return Status::ok;
}
bool canonical(const gs::Vertex& v) noexcept {
    return v.x == static_cast<std::uint16_t>(v.xyz_raw)
        && v.y == static_cast<std::uint16_t>(v.xyz_raw >> 16u)
        && v.z == static_cast<std::uint32_t>(v.xyz_raw >> 32u)
        && v.r == static_cast<std::uint8_t>(v.rgbaq_raw)
        && v.g == static_cast<std::uint8_t>(v.rgbaq_raw >> 8u)
        && v.b == static_cast<std::uint8_t>(v.rgbaq_raw >> 16u)
        && v.a == static_cast<std::uint8_t>(v.rgbaq_raw >> 24u)
        && v.q_bits == static_cast<std::uint32_t>(v.rgbaq_raw >> 32u);
}
Status validate_primitive(const gs::Primitive& p) noexcept {
    unsigned expected;
    switch (p.topology) {
    case gs::Topology::point: expected = 1; break;
    case gs::Topology::line: expected = 2; break;
    case gs::Topology::triangle: expected = 3; break;
    default: return Status::unsupported_primitive;
    }
    // Include unrecognized high bits in the rejection. No PRMODE, Z-test,
    // textures, blending, fog or other GS state is silently emulated.
    if (p.prim_raw & ~std::uint64_t{15}) return Status::unsupported_flags;
    if ((p.prim_raw & 7u) != static_cast<std::uint8_t>(p.topology)
        || ((p.prim_raw & 8u) != 0) != p.gouraud || p.count != expected)
        return Status::invalid_primitive;
    for (std::size_t i = 0; i < p.vertices.size(); ++i) {
        const auto& v = p.vertices[i];
        if (!canonical(v) || (i >= expected && (v.xyz_raw || v.rgbaq_raw)))
            return Status::invalid_primitive;
    }
    return Status::ok;
}
struct V2 {
    std::int32_t x, y;
    Pixel color;
};
V2 relative(const gs::Vertex& v, const Viewport& viewport) noexcept {
    return {std::int32_t{v.x} - viewport.origin_x_16,
            std::int32_t{v.y} - viewport.origin_y_16,
            {v.r, v.g, v.b, v.a}};
}
// All positions are in [-65535,65535]. C++ division truncates toward zero;
// this explicit floor is needed for pixels immediately left/above origin.
std::int32_t floor16(std::int32_t value) noexcept {
    return value / 16 - (value % 16 < 0 ? 1 : 0);
}
std::int32_t ceil16(std::int32_t value) noexcept {
    return value / 16 + (value % 16 > 0 ? 1 : 0);
}
std::int32_t mag(std::int32_t value) noexcept {
    return value < 0 ? -value : value;
}
std::int64_t edge(const V2& a, const V2& b, std::int32_t x, std::int32_t y) noexcept {
    // Widen before multiplication. Products of two bounded differences
    // fit in int64_t even when evaluating a framebuffer corner.
    return std::int64_t{b.x - a.x} * (y - a.y)
         - std::int64_t{b.y - a.y} * (x - a.x);
}
bool top_left(const V2& a, const V2& b) noexcept {
    // Positive winding in screen coordinates (y increases down).
    return b.y < a.y || (b.y == a.y && b.x > a.x);
}
bool inside(std::int64_t e, bool closed) noexcept {
    return e > 0 || (e == 0 && closed);
}

struct Plan {
    V2 v[3]{};
    Pixel flat{};
    std::int32_t x0 = 0, x1 = -1, y0 = 0, y1 = -1;
    std::int64_t area = 0;
    std::uint64_t samples = 0;
};
Plan plan(const gs::Primitive& p, const Viewport& viewport) noexcept {
    Plan q;
    for (std::size_t i = 0; i < p.count; ++i) q.v[i] = relative(p.vertices[i], viewport);
    // Preserve original packet order for flat color even if winding flips.
    q.flat = q.v[p.count - 1].color;
    if (p.topology == gs::Topology::point) {
        q.samples = 1;
    } else if (p.topology == gs::Topology::line) {
        q.samples = std::uint64_t{static_cast<std::uint32_t>(
            std::max(mag(floor16(q.v[1].x) - floor16(q.v[0].x)),
                     mag(floor16(q.v[1].y) - floor16(q.v[0].y))))} + 1u;
    } else {
        q.area = edge(q.v[0], q.v[1], q.v[2].x, q.v[2].y);
        if (q.area == 0) return q;
        if (q.area < 0) {
            std::swap(q.v[1], q.v[2]);
            q.area = -q.area;
        }
        // Triangle samples are pixel centers at 16*i+8. The candidate box
        // includes boundary centers; the edge rule later disambiguates.
        q.x0 = std::max(0, ceil16(std::min({q.v[0].x,q.v[1].x,q.v[2].x}) - 8));
        q.x1 = std::min(std::int32_t{static_cast<std::int32_t>(viewport.width)} - 1,
                        floor16(std::max({q.v[0].x,q.v[1].x,q.v[2].x}) - 8));
        q.y0 = std::max(0, ceil16(std::min({q.v[0].y,q.v[1].y,q.v[2].y}) - 8));
        q.y1 = std::min(std::int32_t{static_cast<std::int32_t>(viewport.height)} - 1,
                        floor16(std::max({q.v[0].y,q.v[1].y,q.v[2].y}) - 8));
        if (q.x0 <= q.x1 && q.y0 <= q.y1)
            q.samples = static_cast<std::uint64_t>(q.x1 - q.x0 + 1)
                      * static_cast<std::uint64_t>(q.y1 - q.y0 + 1);
    }
    return q;
}
Pixel lerp(Pixel a, Pixel b, std::int32_t i, std::int32_t n) noexcept {
    if (n == 0) return b; // Collapsed point-like line uses its last vertex.
    Pixel c{};
    // n <= 4096 by raw coordinate extent; rounded nonnegative integer.
    for (std::size_t k = 0; k < c.size(); ++k)
        c[k] = static_cast<std::uint8_t>((a[k] * (n - i) + b[k] * i + n/2) / n);
    return c;
}
Pixel bary(const Plan& q, std::int64_t w0, std::int64_t w1, std::int64_t w2) noexcept {
    // Accepted edge weights are nonnegative and sum to positive area.
    // Weighted RGBA integer products bounded by area*255 (< 2^42).
    Pixel c{};
    for (std::size_t k = 0; k < c.size(); ++k)
        c[k] = static_cast<std::uint8_t>((q.v[0].color[k] * w0 +
            q.v[1].color[k] * w1 + q.v[2].color[k] * w2 + q.area/2) / q.area);
    return c;
}
void write(Result& result, std::int32_t x, std::int32_t y, Pixel color) noexcept {
    if (x < 0 || y < 0 || static_cast<std::uint32_t>(x) >= result.width ||
        static_cast<std::uint32_t>(y) >= result.height) return;
    result.pixels[static_cast<std::size_t>(y) * result.width + static_cast<std::size_t>(x)] = color;
    ++result.pixels_written; // Counts accepted writes, including overwrites.
}
void draw_point(Result& result, const Plan& q) noexcept {
    ++result.samples_tested;
    write(result, floor16(q.v[0].x), floor16(q.v[0].y), q.flat);
}
void draw_line(Result& result, const Plan& q, bool gouraud) noexcept {
    // Ordered endpoint inclusive midpoint-error raster, floor-quantized
    // endpoints. Clip writes only, preserving complete-segment interpolation.
    auto x = floor16(q.v[0].x);
    auto y = floor16(q.v[0].y);
    const auto x1 = floor16(q.v[1].x);
    const auto y1 = floor16(q.v[1].y);
    const auto dx = mag(x1 - x);
    const auto dy = mag(y1 - y);
    const std::int32_t sx = x < x1 ? 1 : -1;
    const std::int32_t sy = y < y1 ? 1 : -1;
    const auto n = std::max(dx,dy);
    std::int32_t err = dx - dy;
    for (std::int32_t i = 0; i <= n; ++i) {
        ++result.samples_tested;
        write(result, x, y, gouraud ? lerp(q.v[0].color,q.v[1].color,i,n) : q.flat);
        if (i == n) break;
        const auto e = err * 2;
        if (e >= -dy) { err -= dy; x += sx; }
        if (e <=  dx) { err += dx; y += sy; }
    }
}
void draw_triangle(Result& result, const Plan& q, bool gouraud) noexcept {
    if (!q.samples) return;
    const auto c0 = top_left(q.v[1],q.v[2]);
    const auto c1 = top_left(q.v[2],q.v[0]);
    const auto c2 = top_left(q.v[0],q.v[1]);
    for (auto y = q.y0; y <= q.y1; ++y) {
        for (auto x = q.x0; x <= q.x1; ++x) {
            ++result.samples_tested;
            const auto x16 = x*16 + 8;
            const auto y16 = y*16 + 8;
            const auto a = edge(q.v[1],q.v[2],x16,y16);
            const auto b = edge(q.v[2],q.v[0],x16,y16);
            const auto c = edge(q.v[0],q.v[1],x16,y16);
            if (inside(a,c0) && inside(b,c1) && inside(c,c2))
                write(result, x, y, gouraud ? bary(q,a,b,c) : q.flat);
        }
    }
}

Result render_impl(const gs::Result& assembly, const Viewport& viewport, const Limits& limits) {
    const auto target = validate_target(viewport, limits);
    if (target != Status::ok) return fail(target);
    if (assembly.status != gs::Status::ok) return fail_gs(assembly);
    if (assembly.error_offset != 0) return fail(Status::malformed_assembly);
    if (assembly.primitives.size() > limits.primitives) return fail(Status::primitive_budget);
    if (assembly.vertex_count > limits.vertices) return fail(Status::vertex_budget);

    // Preflight the entire immutable list and the cost before allocating
    // or drawing. Recompute the tiny plans on the render pass.
    std::size_t vertices = 0;
    std::uint64_t samples = 0;
    for (std::size_t i = 0; i < assembly.primitives.size(); ++i) {
        const auto& p = assembly.primitives[i];
        const auto status = validate_primitive(p);
        if (status != Status::ok) return fail(status, i);
        if (p.count > limits.vertices - vertices) return fail(Status::vertex_budget,i);
        vertices += p.count;
        const auto q = plan(p, viewport);
        if (q.samples > limits.samples - samples) return fail(Status::sample_budget,i);
        samples += q.samples;
    }
    if (vertices != assembly.vertex_count) return fail(Status::malformed_assembly);

    Result output;
    output.status = Status::ok;
    output.width = viewport.width;
    output.height = viewport.height;
    output.pixels.assign(std::size_t{viewport.width} * viewport.height, viewport.clear);
    for (const auto& p : assembly.primitives) {
        const auto q = plan(p, viewport);
        switch (p.topology) {
        case gs::Topology::point: draw_point(output,q); break;
        case gs::Topology::line: draw_line(output,q,p.gouraud); break;
        case gs::Topology::triangle: draw_triangle(output,q,p.gouraud); break;
        }
    }
    // Every candidate, including clipped line/point writes, is charged.
    // No depth operation: later accepted writes replace earlier RGBA.
    if (output.samples_tested != samples) return fail(Status::malformed_assembly);
    return output;
}
} // namespace

Result render(const gs::Result& assembly, const Viewport& viewport, Limits limits) noexcept {
    try {
        return render_impl(assembly, viewport, limits);
    } catch (const std::bad_alloc&) {
        return fail(Status::allocation_failure);
    } catch (const std::length_error&) {
        return fail(Status::allocation_failure);
    }
}
Result render_packet(const std::uint8_t* data, std::size_t size, const Viewport& viewport,
                     Limits limits, gif::Limits packet_limits, gs::Limits assembly_limits) noexcept {
    const auto target = validate_target(viewport, limits);
    if (target != Status::ok) return fail(target);
    const auto parsed = gif::parse_packet(data,size,packet_limits);
    if (parsed.status != gif::Status::ok) {
        auto result = fail(Status::gif_rejected);
        result.gif_status = parsed.status;
        result.error_offset = parsed.error_offset;
        return result;
    }
    const auto assembled = gs::assemble(parsed,assembly_limits);
    return render(assembled,viewport,limits);
}
} // namespace compat::raster
