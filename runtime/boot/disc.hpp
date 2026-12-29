#pragma once
#include <array>
#include <cstddef>
#include <cstdint>

namespace compat::boot {
using Page = std::array<std::uint8_t,4096>;
struct Binding {
    const std::uint32_t* words;
    std::size_t count;
    std::uint32_t base, entry;
};
// Returns nullptr on success. The caller supplies valid spans. No partial publication.
const char* prepare(const std::uint8_t* disc, std::size_t size,
                    Binding binding, Page& data, std::uint32_t& entry) noexcept;
struct MappedBinding {
    const std::uint32_t* words;
    std::size_t count, split;
    std::uint32_t first, second, entry;
};
struct Region {
    std::uint32_t base, size;
    const std::uint8_t* bytes;
};
struct Mapping {
    std::array<Region,3> readable{};
    std::uint32_t writable=0;
};
// The mapping borrows immutable bytes from disc for its entire lifetime.
const char* prepare_mapped(const std::uint8_t* disc, std::size_t size,
                           MappedBinding binding, Page& data, std::uint32_t& entry,
                           Mapping& mapping) noexcept;
}
