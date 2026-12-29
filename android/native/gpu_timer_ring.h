#pragma once
#include <array>
#include <cstddef>

namespace ps2kit {
// Bounded FIFO: a completed query name is never reused until availability.
// Invalidated entries retain a slot until their original query becomes ready.
template<std::size_t Capacity>
class GpuTimerRing {
    static_assert(Capacity > 0);
    std::array<bool, Capacity> valid_{};
    std::size_t head_ = 0, count_ = 0;
    int active_ = -1;
public:
    int start() {
        if (active_ >= 0 || count_ == Capacity) return -1;
        active_ = static_cast<int>((head_ + count_) % Capacity);
        return active_;
    }
    int active() const { return active_; }
    bool finish(bool valid) {
        if (active_ < 0) return false;
        valid_[static_cast<std::size_t>(active_)] = valid;
        active_ = -1;
        ++count_;
        return true;
    }
    int front() const { return count_ ? static_cast<int>(head_) : -1; }
    bool frontValid() const { return count_ && valid_[head_]; }
    bool popReady() {
        if (!count_) return false;
        valid_[head_] = false;
        head_ = (head_ + 1) % Capacity;
        --count_;
        return true;
    }
    void invalidate() { valid_.fill(false); }
    std::size_t pending() const { return count_; }
};
} // namespace ps2kit