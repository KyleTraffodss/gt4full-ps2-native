#include "gif_packet.hpp"

#include <new>
#include <stdexcept>

namespace compat::gif {

std::string_view status_name(Status status) noexcept {
    switch (status) {
    case Status::ok: return "OK";
    case Status::invalid_limits: return "INVALID_LIMITS";
    case Status::null_input: return "NULL_INPUT";
    case Status::empty_input: return "EMPTY_INPUT";
    case Status::byte_budget: return "BYTE_BUDGET";
    case Status::partial_quadword: return "PARTIAL_QUADWORD";
    case Status::tag_budget: return "TAG_BUDGET";
    case Status::record_budget: return "RECORD_BUDGET";
    case Status::reserved_tag_bits: return "RESERVED_TAG_BITS";
    case Status::unsupported_format: return "UNSUPPORTED_FORMAT";
    case Status::unsupported_descriptor: return "UNSUPPORTED_DESCRIPTOR";
    case Status::invalid_address_data: return "INVALID_ADDRESS_DATA";
    case Status::unsupported_address: return "UNSUPPORTED_ADDRESS";
    case Status::truncated_payload: return "TRUNCATED_PAYLOAD";
    case Status::missing_eop: return "MISSING_EOP";
    case Status::trailing_data: return "TRAILING_DATA";
    case Status::allocation_failure: return "ALLOCATION_FAILURE";
    }
    return "UNKNOWN_STATUS";
}

const char* gs_register_name(std::uint8_t address) noexcept {
    // Whitelist of documented general-purpose register addresses, not handlers.
    switch (address) {
    case 0x00: return "PRIM";
    case 0x01: return "RGBAQ";
    case 0x02: return "ST";
    case 0x03: return "UV";
    case 0x04: return "XYZF2";
    case 0x05: return "XYZ2";
    case 0x06: return "TEX0_1";
    case 0x07: return "TEX0_2";
    case 0x08: return "CLAMP_1";
    case 0x09: return "CLAMP_2";
    case 0x0a: return "FOG";
    case 0x0c: return "XYZF3";
    case 0x0d: return "XYZ3";
    case 0x14: return "TEX1_1";
    case 0x15: return "TEX1_2";
    case 0x16: return "TEX2_1";
    case 0x17: return "TEX2_2";
    case 0x18: return "XYOFFSET_1";
    case 0x19: return "XYOFFSET_2";
    case 0x1a: return "PRMODECONT";
    case 0x1b: return "PRMODE";
    case 0x1c: return "TEXCLUT";
    case 0x22: return "SCANMSK";
    case 0x34: return "MIPTBP1_1";
    case 0x35: return "MIPTBP1_2";
    case 0x36: return "MIPTBP2_1";
    case 0x37: return "MIPTBP2_2";
    case 0x3b: return "TEXA";
    case 0x3d: return "FOGCOL";
    case 0x3f: return "TEXFLUSH";
    case 0x40: return "SCISSOR_1";
    case 0x41: return "SCISSOR_2";
    case 0x42: return "ALPHA_1";
    case 0x43: return "ALPHA_2";
    case 0x44: return "DIMX";
    case 0x45: return "DTHE";
    case 0x46: return "COLCLAMP";
    case 0x47: return "TEST_1";
    case 0x48: return "TEST_2";
    case 0x49: return "PABE";
    case 0x4a: return "FBA_1";
    case 0x4b: return "FBA_2";
    case 0x4c: return "FRAME_1";
    case 0x4d: return "FRAME_2";
    case 0x4e: return "ZBUF_1";
    case 0x4f: return "ZBUF_2";
    case 0x50: return "BITBLTBUF";
    case 0x51: return "TRXPOS";
    case 0x52: return "TRXREG";
    case 0x53: return "TRXDIR";
    case 0x54: return "HWREG";
    case 0x60: return "SIGNAL";
    case 0x61: return "FINISH";
    case 0x62: return "LABEL";
    case 0x7f: return "NOP";
    default: return nullptr;
    }
}

namespace {

std::uint64_t read64(const std::uint8_t* p) noexcept {
    std::uint64_t value = 0;
    for (unsigned i = 0; i != 8; ++i)
        value |= static_cast<std::uint64_t>(p[i]) << (8u * i);
    return value;
}

Result fail(Status status, std::size_t offset = 0) noexcept {
    Result r;
    r.status = status;
    r.error_offset = offset;
    return r;
}

bool valid_limits(Limits limits) noexcept {
    return limits.bytes <= hard_byte_limit && limits.tags <= hard_tag_limit
        && limits.records <= hard_record_limit;
}

bool direct_descriptor(std::uint8_t reg) noexcept {
    return reg <= 0x0a || reg == 0x0c || reg == 0x0d;
}

std::uint8_t descriptor(std::uint64_t regs, std::size_t index) noexcept {
    // Caller guarantees index in [0,15].
    return static_cast<std::uint8_t>((regs >> (index * 4u)) & 15u);
}

Result parse_impl(const std::uint8_t* data, std::size_t size, Limits limits) {
    if (!valid_limits(limits)) return fail(Status::invalid_limits);
    if (size == 0) return fail(Status::empty_input);
    if (!data) return fail(Status::null_input);
    if (size > limits.bytes) return fail(Status::byte_budget);
    if ((size & 15u) != 0u) return fail(Status::partial_quadword, size & ~std::size_t{15});

    Result out;
    std::size_t offset = 0;
    // Every iteration moves >=16B. No allocation depends on untrusted raw
    // NLOOP*NREG until the record budget and complete payload are checked.
    while (offset < size) {
        if (out.tags.size() >= limits.tags) return fail(Status::tag_budget, offset);
        Tag tag;
        tag.offset = offset;
        tag.raw_low = read64(data + offset);
        tag.raw_high = read64(data + offset + 8);
        tag.loops = static_cast<std::uint16_t>(tag.raw_low & 0x7fffu);
        tag.eop = (tag.raw_low & 0x8000u) != 0;
        tag.first_record = out.records.size();
        const std::size_t payload = offset + 16;
        if (tag.loops != 0) {
            const auto format = static_cast<std::uint8_t>((tag.raw_low >> 58u) & 3u);
            // Strict canonical profile, not a statement about discarded
            // hardware fields. Zero-loop tags intentionally ignore them.
            if (((tag.raw_low >> 16u) & 0x3fffffffu) != 0)
                return fail(Status::reserved_tag_bits, offset);
            if (format == 3u) return fail(Status::unsupported_format, offset);
            tag.format = static_cast<Format>(format);
            if (tag.format == Format::image) {
                tag.record_count = tag.loops;
                tag.payload_bytes = tag.record_count * 16u;
            } else {
                const auto nreg = static_cast<std::uint8_t>(tag.raw_low >> 60u);
                tag.registers = nreg == 0u ? std::uint8_t{16} : nreg;
                // 32767*16=524272 maximum, 8388352 bytes in PACKED.
                // All products fit even uint32. Check record and input budgets
                // before accessing any descriptors or payload.
                tag.record_count = std::size_t{tag.loops} * tag.registers;
                tag.payload_bytes = tag.format == Format::packed
                    ? tag.record_count * 16u
                    : ((tag.record_count + 1u) / 2u) * 16u;
                tag.prim_requested = tag.format == Format::packed
                    && ((tag.raw_low >> 46u) & 1u) != 0;
                if (tag.prim_requested)
                    tag.prim = static_cast<std::uint16_t>((tag.raw_low >> 47u) & 0x7ffu);
            }
            if (tag.record_count > limits.records - out.records.size())
                return fail(Status::record_budget, offset);
            if (tag.payload_bytes > size - payload)
                return fail(Status::truncated_payload, payload);

            if (tag.format == Format::image) {
                for (std::size_t i = 0; i < tag.record_count; ++i) {
                    const auto at = payload + i * 16u;
                    out.records.push_back(Record{Kind::image_quadword, at,
                        no_address, 0x54, read64(data + at), read64(data + at + 8)});
                }
            } else {
                const bool packed = tag.format == Format::packed;
                // Reject all unsupported active descriptors, regardless of
                // earlier records. Inactive nibbles outside NREG are ignored.
                for (std::size_t j = 0; j < tag.registers; ++j) {
                    const auto d = descriptor(tag.raw_high, j);
                    if (!direct_descriptor(d) && d != 0x0f && !(packed && d == 0x0e))
                        return fail(Status::unsupported_descriptor, offset + 8);
                }
                for (std::size_t i = 0; i < tag.record_count; ++i) {
                    const auto d = descriptor(tag.raw_high, i % tag.registers);
                    const auto at = payload + i * (packed ? 16u : 8u);
                    Record rec;
                    rec.kind = packed ? Kind::packed_register : Kind::reglist_register;
                    rec.offset = at;
                    rec.descriptor = d;
                    rec.low = read64(data + at);
                    rec.high = packed ? read64(data + at + 8) : 0;
                    if (d == 0x0f) {
                        rec.kind = Kind::nop;
                    } else if (d == 0x0e) {
                        // Only for canonical PACKED A+D. The address is the
                        // low octet of the second word; higher bits ignored
                        // on hardware but constrained to zero in this profile.
                        if (rec.high > 0xffu)
                            return fail(Status::invalid_address_data, at + 8);
                        rec.gs_address = static_cast<std::uint8_t>(rec.high);
                        if (!gs_register_name(rec.gs_address))
                            return fail(Status::unsupported_address, at + 8);
                        rec.kind = Kind::address_data;
                    } else {
                        rec.gs_address = d;
                    }
                    out.records.push_back(rec);
                }
            }
        }
        out.tags.push_back(tag);
        offset = payload + tag.payload_bytes;
        if (tag.eop) {
            if (offset != size) return fail(Status::trailing_data, offset);
            out.status = Status::ok;
            out.consumed = offset;
            return out;
        }
    }
    return fail(Status::missing_eop, offset);
}
} // namespace

Result parse_packet(const std::uint8_t* data, std::size_t size, Limits limits) noexcept {
    try {
        return parse_impl(data, size, limits);
    } catch (const std::bad_alloc&) {
        return fail(Status::allocation_failure);
    } catch (const std::length_error&) {
        return fail(Status::allocation_failure);
    }
}

} // namespace compat::gif
