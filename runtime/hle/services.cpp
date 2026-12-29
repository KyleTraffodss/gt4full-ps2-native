#include "services.hpp"

#include <algorithm>
#include <limits>

namespace compat::synthetic_hle {
namespace {
Response failure(Status status) noexcept {
    Response response{};
    response.status = status;
    return response;
}
bool supported(std::uint32_t id) noexcept {
    switch (static_cast<Service>(id)) {
    case Service::open_blob: case Service::read_blob: case Service::seek_blob:
    case Service::close_blob: case Service::clock_now: case Service::clock_inject:
    case Service::timer_create: case Service::timer_poll: case Service::timer_cancel:
    case Service::input_read: case Service::input_inject:
        return true;
    default: return false;
    }
}
} // namespace

std::string_view status_name(Status status) noexcept {
    switch (status) {
    case Status::ok: return "ok";
    case Status::unsupported_service: return "unsupported_service";
    case Status::not_ready: return "not_ready";
    case Status::already_mounted: return "already_mounted";
    case Status::invalid_argument: return "invalid_argument";
    case Status::invalid_name: return "invalid_name";
    case Status::duplicate_name: return "duplicate_name";
    case Status::not_found: return "not_found";
    case Status::capacity: return "capacity";
    case Status::invalid_handle: return "invalid_handle";
    case Status::out_of_range: return "out_of_range";
    case Status::time_regression: return "time_regression";
    case Status::arithmetic_overflow: return "arithmetic_overflow";
    case Status::invalid_input: return "invalid_input";
    }
    return "unknown_status";
}

bool Runtime::valid_name(std::string_view name) noexcept {
    if (name.empty() || name.size() > max_name_size || name.front() == '.') return false;
    char previous = 0;
    for (const char c : name) {
        const bool valid = (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
                           (c >= '0' && c <= '9') || c == '-' || c == '_' || c == '.';
        if (!valid || (previous == '.' && c == '.')) return false;
        previous = c;
    }
    return true;
}

Status Runtime::mount(const BlobSpec* specs, std::size_t count) noexcept {
    if (mounted_) return Status::already_mounted;
    if (count > max_blobs) return Status::capacity;
    if (count != 0 && specs == nullptr) return Status::invalid_argument;
    std::size_t total = 0;
    // Validate the complete mount before copying any data.
    for (std::size_t i = 0; i < count; ++i) {
        const BlobSpec& spec = specs[i];
        if (!valid_name(spec.name)) return Status::invalid_name;
        if (spec.size > max_blob_size || spec.size > max_total_bytes - total) {
            return Status::capacity;
        }
        if (spec.size != 0 && spec.data == nullptr) return Status::invalid_argument;
        for (std::size_t j = 0; j < i; ++j) {
            if (spec.name == specs[j].name) return Status::duplicate_name;
        }
        total += spec.size;
    }
    for (std::size_t i = 0; i < count; ++i) {
        Blob& blob = blobs_[i];
        const BlobSpec& spec = specs[i];
        blob.name_size = spec.name.size();
        std::copy_n(spec.name.data(), blob.name_size, blob.name.data());
        blob.size = spec.size;
        if (spec.size != 0) std::copy_n(spec.data, spec.size, blob.data.data());
    }
    blob_count_ = count;
    mounted_ = true;
    return Status::ok;
}

std::uint64_t Runtime::allocate_id() noexcept {
    const auto id = next_id_;
    if (id == 0) return 0;
    if (id == std::numeric_limits<std::uint64_t>::max()) next_id_ = 0;
    else ++next_id_;
    return id;
}
Runtime::Open* Runtime::find_open(std::uint64_t id) noexcept {
    if (id == 0) return nullptr;
    for (auto& open : opens_) if (open.id == id) return &open;
    return nullptr;
}
Runtime::Timer* Runtime::find_timer(std::uint64_t id) noexcept {
    if (id == 0) return nullptr;
    for (auto& timer : timers_) if (timer.id == id) return &timer;
    return nullptr;
}

Response Runtime::invoke(const Request& request) noexcept {
    if (!supported(request.service)) return failure(Status::unsupported_service);
    if (!mounted_) return failure(Status::not_ready);
    Response response{};
    switch (static_cast<Service>(request.service)) {
    case Service::open_blob: {
        if (!valid_name(request.name)) return failure(Status::invalid_name);
        std::size_t index = blob_count_;
        for (std::size_t i = 0; i < blob_count_; ++i) {
            const Blob& blob = blobs_[i];
            if (request.name == std::string_view(blob.name.data(), blob.name_size)) {
                index = i; break;
            }
        }
        if (index == blob_count_) return failure(Status::not_found);
        for (auto& open : opens_) if (open.id == 0) {
            const auto id = allocate_id();
            if (id == 0) return failure(Status::capacity);
            open = Open{id, index, 0};
            response.handle = id;
            response.value = blobs_[index].size;
            return response;
        }
        return failure(Status::capacity);
    }
    case Service::read_blob: {
        Open* open = find_open(request.handle);
        if (!open) return failure(Status::invalid_handle);
        if (request.count > max_read || request.count > request.destination_capacity) {
            return failure(Status::out_of_range);
        }
        if (request.count != 0 && request.destination == nullptr) {
            return failure(Status::invalid_argument);
        }
        const Blob& blob = blobs_[open->blob];
        const auto n = std::min(request.count, blob.size - open->position);
        if (n != 0) std::copy_n(blob.data.data() + open->position, n, request.destination);
        open->position += n;
        response.transferred = n;
        response.value = open->position;
        return response;
    }
    case Service::seek_blob: {
        Open* open = find_open(request.handle);
        if (!open) return failure(Status::invalid_handle);
        if (request.value > blobs_[open->blob].size) return failure(Status::out_of_range);
        open->position = static_cast<std::size_t>(request.value);
        response.value = open->position;
        return response;
    }
    case Service::close_blob: {
        Open* open = find_open(request.handle);
        if (!open) return failure(Status::invalid_handle);
        *open = {};
        return response;
    }
    case Service::clock_now:
        response.value = now_;
        return response;
    case Service::clock_inject:
        if (request.value < now_) return failure(Status::time_regression);
        now_ = request.value;
        response.value = now_;
        return response;
    case Service::timer_create: {
        if (request.value > std::numeric_limits<std::uint64_t>::max() - now_) {
            return failure(Status::arithmetic_overflow);
        }
        for (auto& timer : timers_) if (timer.id == 0) {
            const auto id = allocate_id();
            if (id == 0) return failure(Status::capacity);
            timer = Timer{id, now_ + request.value};
            response.handle = id;
            response.value = timer.deadline;
            response.signaled = now_ == timer.deadline;
            return response;
        }
        return failure(Status::capacity);
    }
    case Service::timer_poll: {
        const Timer* timer = find_timer(request.handle);
        if (!timer) return failure(Status::invalid_handle);
        response.signaled = now_ >= timer->deadline;
        response.value = response.signaled ? 0 : timer->deadline - now_;
        return response;
    }
    case Service::timer_cancel: {
        Timer* timer = find_timer(request.handle);
        if (!timer) return failure(Status::invalid_handle);
        *timer = {};
        return response;
    }
    case Service::input_read:
        response.input = input_;
        response.signaled = has_input_;
        return response;
    case Service::input_inject: {
        const InputState& state = request.input;
        if (state.sequence == 0 || (has_input_ && state.sequence <= input_.sequence) ||
            state.captured_at != now_ || (state.buttons & ~supported_buttons) != 0 ||
            state.x < -axis_limit || state.x > axis_limit ||
            state.y < -axis_limit || state.y > axis_limit) {
            return failure(Status::invalid_input);
        }
        input_ = state;
        has_input_ = true;
        response.input = input_;
        response.signaled = true;
        return response;
    }
    default:
        return failure(Status::unsupported_service);
    }
}

} // namespace compat::synthetic_hle
