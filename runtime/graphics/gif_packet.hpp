#ifndef GT4_NATIVE_GIF_PACKET_HPP
#define GT4_NATIVE_GIF_PACKET_HPP

#include <cstddef>
#include <cstdint>
#include <string_view>
#include <vector>

namespace compat::gif {

// A deliberately strict, read-only synthetic packet inspection contract.
// No rendering, DMA, IRQ, VRAM, GS state mutation or packed conversion.
enum class Format : std::uint8_t { packed = 0, reglist = 1, image = 2, empty = 4 };
enum class Kind : std::uint8_t {
    packed_register, reglist_register, address_data, nop, image_quadword
};
enum class Status : std::uint8_t {
    ok, invalid_limits, null_input, empty_input, byte_budget, partial_quadword,
    tag_budget, record_budget, reserved_tag_bits, unsupported_format,
    unsupported_descriptor, invalid_address_data, unsupported_address,
    truncated_payload, missing_eop, trailing_data, allocation_failure
};
std::string_view status_name(Status status) noexcept;

constexpr std::size_t hard_byte_limit = 1024u * 1024u;
constexpr std::size_t hard_tag_limit = 4096;
constexpr std::size_t hard_record_limit = 65536;
constexpr std::uint8_t no_address = 0xff;

struct Limits {
    std::size_t bytes = hard_byte_limit;
    std::size_t tags = hard_tag_limit;
    std::size_t records = hard_record_limit;
};

struct Tag {
    std::size_t offset = 0;
    std::size_t payload_bytes = 0;
    std::size_t first_record = 0;
    std::size_t record_count = 0;
    std::uint64_t raw_low = 0;
    std::uint64_t raw_high = 0;
    std::uint16_t loops = 0;
    bool eop = false;
    Format format = Format::empty;
    std::uint8_t registers = 0; // Effective NREG; zero when ignored.
    bool prim_requested = false; // Only nonempty PACKED with PRE=1.
    std::uint16_t prim = 0; // Effective field if prim_requested.
};

struct Record {
    Kind kind = Kind::nop;
    std::size_t offset = 0;
    std::uint8_t descriptor = no_address; // Four-bit GIF descriptor if applicable.
    std::uint8_t gs_address = no_address; // GS register identity, not value semantics.
    std::uint64_t low = 0; // Raw LE data. Never normalize packed vertex fields.
    std::uint64_t high = 0; // Raw second half, zero for REGLIST.
};

// Null for unknown/unsupported address. Only informational identity;
// this layer does not establish any register implementation.
const char* gs_register_name(std::uint8_t address) noexcept;

struct Result {
    Status status = Status::empty_input;
    std::size_t error_offset = 0;
    std::size_t consumed = 0;
    std::vector<Tag> tags;
    std::vector<Record> records;
};

// The caller owns a valid readable span of 'size' bytes (pointer alignment
// is not required). Parse exactly one EOP-terminated packet, rejecting extras.
// Error result contains zero consumed bytes and no tags or records.
Result parse_packet(const std::uint8_t* data, std::size_t size,
                    Limits limits = {}) noexcept;

} // namespace compat::gif
#endif
