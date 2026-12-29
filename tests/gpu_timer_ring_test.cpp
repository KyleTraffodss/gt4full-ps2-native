#include "../android/native/gpu_timer_ring.h"
#include <cstdlib>
#include <iostream>

void check(bool value, const char* label) {
    if (!value) { std::cerr << "FAIL " << label << '\n'; std::exit(1); }
}
int main() {
    ps2kit::GpuTimerRing<3> q;
    check(q.front() == -1 && !q.frontValid() && q.pending() == 0, "empty");
    check(q.start() == 0 && q.active() == 0 && q.start() == -1, "single active");
    check(q.finish(true) && q.active() == -1 && q.pending() == 1, "finish");
    check(q.start() == 1 && q.finish(true) && q.start() == 2 && q.finish(false), "fill");
    check(q.start() == -1 && q.pending() == 3, "full skips");
    check(q.front() == 0 && q.frontValid() && q.popReady(), "retire first ready");
    check(q.start() == 0 && q.finish(true) && q.pending() == 3, "only retired slot reusable");
    q.invalidate(); // Same operation for disjoint and window reset.
    check(!q.frontValid() && q.pending() == 3 && q.start() == -1, "invalidate without recycling");
    check(q.front() == 1 && q.popReady() && !q.frontValid(), "invalid pending result");
    check(q.start() == 1 && q.finish(true), "new valid query after invalidation");
    check(q.front() == 2 && !q.frontValid() && q.popReady(), "failed draw discarded");
    check(q.front() == 0 && !q.frontValid() && q.popReady(), "second invalid pending");
    check(q.front() == 1 && q.frontValid() && q.popReady(), "new valid query retained");
    check(q.front() == -1 && !q.popReady() && !q.finish(true), "clean empty");
    std::cout << "PASS gpu_timer_ring: bounded pending FIFO, active guard, disjoint invalidation without reuse (synthetic only)\n";
}