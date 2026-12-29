#include "gs_state.hpp"

#include <new>
#include <stdexcept>
#include <utility>

namespace compat::gs {

std::string_view status_name(Status status) noexcept {
    switch (status) {
    case Status::ok: return "OK";
    case Status::invalid_limits: return "INVALID_LIMITS";
    case Status::input_rejected: return "INPUT_REJECTED";
    case Status::malformed_packet: return "MALFORMED_PACKET";
    case Status::invalid_record: return "INVALID_RECORD";
    case Status::tag_budget: return "TAG_BUDGET";
    case Status::record_budget: return "RECORD_BUDGET";
    case Status::vertex_budget: return "VERTEX_BUDGET";
    case Status::primitive_budget: return "PRIMITIVE_BUDGET";
    case Status::unsupported_encoding: return "UNSUPPORTED_ENCODING";
    case Status::unsupported_register: return "UNSUPPORTED_REGISTER";
    case Status::invalid_prim_bits: return "INVALID_PRIM_BITS";
    case Status::unsupported_prim_flags: return "UNSUPPORTED_PRIM_FLAGS";
    case Status::unsupported_primitive: return "UNSUPPORTED_PRIMITIVE";
    case Status::missing_prim: return "MISSING_PRIM";
    case Status::missing_rgbaq: return "MISSING_RGBAQ";
    case Status::incomplete_primitive: return "INCOMPLETE_PRIMITIVE";
    case Status::allocation_failure: return "ALLOCATION_FAILURE";
    }
    return "UNKNOWN_STATUS";
}

namespace {

Result fail(Status status, std::size_t offset = 0) noexcept {
    Result result;
    result.status = status;
    result.error_offset = offset;
    return result;
}

bool valid_limits(const Limits& limits) noexcept {
    return limits.tags <= gif::hard_tag_limit
        && limits.records <= gif::hard_record_limit
        && limits.vertices <= hard_vertex_limit
        && limits.primitives <= hard_primitive_limit;
}

bool is_direct_descriptor(std::uint8_t descriptor) noexcept {
    return descriptor <= 10u || descriptor == 12u || descriptor == 13u;
}

Vertex vertex_from_words(std::uint64_t xyz, std::uint64_t rgbaq) noexcept {
    Vertex v;
    v.xyz_raw = xyz;
    v.rgbaq_raw = rgbaq;
    v.x = static_cast<std::uint16_t>(xyz);
    v.y = static_cast<std::uint16_t>(xyz >> 16u);
    v.z = static_cast<std::uint32_t>(xyz >> 32u);
    v.r = static_cast<std::uint8_t>(rgbaq);
    v.g = static_cast<std::uint8_t>(rgbaq >> 8u);
    v.b = static_cast<std::uint8_t>(rgbaq >> 16u);
    v.a = static_cast<std::uint8_t>(rgbaq >> 24u);
    v.q_bits = static_cast<std::uint32_t>(rgbaq >> 32u);
    return v;
}

struct Assembly {
    Result output;
    Primitive pending;
    std::uint8_t needed = 0;

    Status prim(std::uint64_t value) noexcept {
        // GS PRIM defines only bits 0..10. This synthetic untextured profile
        // accepts only the topology (0..2) and per-vertex shading flag (3).
        if (value > 0x7ffu) return Status::invalid_prim_bits;
        if ((value & 0x7f0u) != 0) return Status::unsupported_prim_flags;
        std::uint8_t width;
        switch (value & 7u) {
        case 0: width = 1; break;
        case 1: width = 2; break;
        case 3: width = 3; break;
        default: return Status::unsupported_primitive;
        }
        // The profile requires complete lists, not hardware queue reset,
        // continuation, or draw suppression behavior across PRIM changes.
        if (pending.count != 0) return Status::incomplete_primitive;
        needed = width;
        output.latches.prim_raw = value;
        output.latches.prim_written = true;
        return Status::ok;
    }

    Status xyz(std::uint64_t value, const Limits& limits) {
        if (!output.latches.prim_written) return Status::missing_prim;
        if (!output.latches.rgbaq_written) return Status::missing_rgbaq;
        if (output.vertex_count >= limits.vertices) return Status::vertex_budget;
        if (pending.count + 1u == needed && output.primitives.size() >= limits.primitives)
            return Status::primitive_budget;
        if (pending.count == 0) {
            pending.prim_raw = output.latches.prim_raw;
            pending.topology = static_cast<Topology>(pending.prim_raw & 7u);
            pending.gouraud = (pending.prim_raw & 8u) != 0;
        }
        pending.vertices[pending.count] = vertex_from_words(value, output.latches.rgbaq_raw);
        ++pending.count;
        ++output.vertex_count;
        if (pending.count == needed) {
            output.primitives.push_back(pending);
            pending = Primitive{};
        }
        return Status::ok;
    }

    Status write(std::uint8_t address, std::uint64_t value, const Limits& limits) {
        switch (address) {
        case 0x00: return prim(value);
        case 0x01:
            output.latches.rgbaq_written = true;
            output.latches.rgbaq_raw = value;
            return Status::ok;
        case 0x05: return xyz(value, limits);
        case 0x7f: return Status::ok; // Documented A+D NOP, data ignored.
        default: return Status::unsupported_register;
        }
    }
};

Result assemble_impl(const gif::Result& packet, const Limits& limits) {
    if (!valid_limits(limits)) return fail(Status::invalid_limits);
    if (packet.status != gif::Status::ok)
        return fail(Status::input_rejected, packet.error_offset);
    if (packet.error_offset != 0 || packet.tags.empty()
        || packet.consumed == 0 || packet.consumed > gif::hard_byte_limit
        || (packet.consumed & 15u) != 0)
        return fail(Status::malformed_packet);
    if (packet.tags.size() > limits.tags) return fail(Status::tag_budget);
    if (packet.records.size() > limits.records) return fail(Status::record_budget);

    Assembly state;
    std::size_t cursor = 0;
    std::size_t next_tag = 0;
    for (std::size_t t = 0; t < packet.tags.size(); ++t) {
        const auto& tag = packet.tags[t];
        // Validate the exact public parser-result shape again. This is a
        // result-object API: a caller can construct inconsistent metadata.
        // Cursors never exceed the already-capped consumed/count fields.
        if (tag.offset != next_tag || packet.consumed - next_tag < 16u
            || tag.first_record != cursor
            || tag.loops != (tag.raw_low & 0x7fffu)
            || tag.eop != ((tag.raw_low & 0x8000u) != 0)
            || tag.eop != (t + 1u == packet.tags.size()))
            return fail(Status::malformed_packet, next_tag);
        const auto payload = next_tag + 16u;
        if (tag.loops == 0) {
            if (tag.format != gif::Format::empty || tag.registers != 0
                || tag.payload_bytes != 0 || tag.record_count != 0
                || tag.prim_requested || tag.prim != 0)
                return fail(Status::malformed_packet, next_tag);
            next_tag = payload;
            continue;
        }
        const auto mode = (tag.raw_low >> 58u) & 3u;
        if (((tag.raw_low >> 16u) & 0x3fffffffu) != 0 || mode == 3u
            || static_cast<std::uint8_t>(tag.format) != mode)
            return fail(Status::malformed_packet, next_tag);
        if (mode == 2u) return fail(Status::unsupported_encoding, next_tag);
        const bool packed = mode == 0u;
        const auto nreg = static_cast<std::uint8_t>(tag.raw_low >> 60u);
        const auto registers = nreg == 0u ? 16u : unsigned{nreg};
        // The product is bounded by 32767*16, independent of size_t width.
        const auto expected_records = std::size_t{tag.loops} * registers;
        const auto expected_bytes = packed ? expected_records * 16u
                                            : ((expected_records + 1u) / 2u) * 16u;
        const bool pre = packed && ((tag.raw_low >> 46u) & 1u) != 0;
        const auto prim = pre ? ((tag.raw_low >> 47u) & 0x7ffu) : 0u;
        if (tag.registers != registers || tag.record_count != expected_records
            || tag.payload_bytes != expected_bytes || tag.prim_requested != pre
            || tag.prim != prim || expected_records > packet.records.size() - cursor
            || expected_bytes > packet.consumed - payload)
            return fail(Status::malformed_packet, next_tag);

        if (pre) {
            const auto status = state.prim(prim);
            if (status != Status::ok) return fail(status, next_tag);
        }

        for (std::size_t i = 0; i < expected_records; ++i) {
            const auto& record = packet.records[cursor + i];
            const auto d = static_cast<std::uint8_t>((tag.raw_high >> (4u * (i % registers))) & 15u);
            const auto at = payload + i * (packed ? 16u : 8u);
            if (record.offset != at || record.descriptor != d
                || (!packed && record.high != 0))
                return fail(Status::invalid_record, at);
            if (d == 15u) {
                if (record.kind != gif::Kind::nop || record.gs_address != gif::no_address)
                    return fail(Status::invalid_record, at);
                continue;
            }
            if (packed && d == 14u) {
                if (record.kind != gif::Kind::address_data || record.high > 255u
                    || record.gs_address != record.high || !gif::gs_register_name(record.gs_address))
                    return fail(Status::invalid_record, at);
            } else {
                // Direct PACKED register layout (RGBA lanes, XYZ/ADC, etc.)
                // differs from canonical 64-bit GS words. Never reinterpret
                // it as REGLIST/A+D even for apparently small raw values.
                if (!is_direct_descriptor(d) || record.gs_address != d
                    || record.kind != (packed ? gif::Kind::packed_register
                                             : gif::Kind::reglist_register))
                    return fail(Status::invalid_record, at);
                if (packed) return fail(Status::unsupported_encoding, at);
            }
            const auto status = state.write(record.gs_address, record.low, limits);
            if (status != Status::ok) return fail(status, at);
        }
        cursor += expected_records;
        next_tag = payload + expected_bytes;
    }
    if (next_tag != packet.consumed || cursor != packet.records.size())
        return fail(Status::malformed_packet, next_tag);
    if (state.pending.count != 0) return fail(Status::incomplete_primitive, next_tag);
    state.output.status = Status::ok;
    return std::move(state.output);
}
} // namespace

Result assemble(const gif::Result& packet, Limits limits) noexcept {
    try {
        return assemble_impl(packet, limits);
    } catch (const std::bad_alloc&) {
        return fail(Status::allocation_failure);
    } catch (const std::length_error&) {
        return fail(Status::allocation_failure);
    }
}

} // namespace compat::gs
