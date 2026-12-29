#ifndef GT4_NATIVE_SYNTHETIC_HLE_SERVICES_HPP
#define GT4_NATIVE_SYNTHETIC_HLE_SERVICES_HPP

#include <array>
#include <cstddef>
#include <cstdint>
#include <string_view>

namespace compat::synthetic_hle {

// Fixture-only ABI. These IDs are deliberately NOT PS2 BIOS, IOP or OS IDs.
enum class Service : std::uint32_t {
    open_blob = 0xf101, read_blob = 0xf102, seek_blob = 0xf103, close_blob = 0xf104,
    clock_now = 0xf110, clock_inject = 0xf111,
    timer_create = 0xf112, timer_poll = 0xf113, timer_cancel = 0xf114,
    input_read = 0xf120, input_inject = 0xf121
};
enum class Status : std::uint8_t {
    ok, unsupported_service, not_ready, already_mounted, invalid_argument,
    invalid_name, duplicate_name, not_found, capacity, invalid_handle,
    out_of_range, time_regression, arithmetic_overflow, invalid_input
};
std::string_view status_name(Status status) noexcept;

// Called by the trusted fixture harness. Data is copied into the runtime.
struct BlobSpec {
    std::string_view name{};
    const std::uint8_t* data = nullptr;
    std::size_t size = 0;
};
struct InputState {
    std::uint64_t sequence = 0;
    std::uint64_t captured_at = 0;
    std::uint32_t buttons = 0;
    std::int32_t x = 0;
    std::int32_t y = 0;
};
struct Request {
    std::uint32_t service = 0;
    std::string_view name{};
    std::uint64_t handle = 0;
    std::uint64_t value = 0;
    // Caller supplies a valid writable span. Both capacity and count are checked.
    std::uint8_t* destination = nullptr;
    std::size_t destination_capacity = 0;
    std::size_t count = 0;
    InputState input{};
};
struct Response {
    Status status = Status::ok;
    std::uint64_t handle = 0;
    std::uint64_t value = 0;
    std::size_t transferred = 0;
    bool signaled = false;
    InputState input{};
};

class Runtime final {
public:
    static constexpr std::size_t max_blobs = 4;
    static constexpr std::size_t max_blob_size = 4096;
    static constexpr std::size_t max_total_bytes = 8192;
    static constexpr std::size_t max_name_size = 32;
    static constexpr std::size_t max_open_handles = 8;
    static constexpr std::size_t max_timers = 8;
    static constexpr std::size_t max_read = 1024;
    static constexpr std::uint32_t supported_buttons = 0xffffu;
    static constexpr std::int32_t axis_limit = 32767;

    Runtime() noexcept = default;
    Runtime(const Runtime&) = delete;
    Runtime& operator=(const Runtime&) = delete;
    Status mount(const BlobSpec* specs, std::size_t count) noexcept;
    Response invoke(const Request& request) noexcept;

private:
    struct Blob {
        std::array<char, max_name_size> name{};
        std::size_t name_size = 0;
        std::array<std::uint8_t, max_blob_size> data{};
        std::size_t size = 0;
    };
    struct Open {
        std::uint64_t id = 0;
        std::size_t blob = 0;
        std::size_t position = 0;
    };
    struct Timer {
        std::uint64_t id = 0;
        std::uint64_t deadline = 0;
    };
    static bool valid_name(std::string_view name) noexcept;
    std::uint64_t allocate_id() noexcept;
    Open* find_open(std::uint64_t id) noexcept;
    Timer* find_timer(std::uint64_t id) noexcept;
    std::array<Blob, max_blobs> blobs_{};
    std::array<Open, max_open_handles> opens_{};
    std::array<Timer, max_timers> timers_{};
    std::size_t blob_count_ = 0;
    std::uint64_t next_id_ = 1;
    std::uint64_t now_ = 0;
    InputState input_{};
    bool has_input_ = false;
    bool mounted_ = false;
};

} // namespace compat::synthetic_hle
#endif
