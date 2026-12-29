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
}
