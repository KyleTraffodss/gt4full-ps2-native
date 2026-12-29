#include "../runtime/hle/services.hpp"

#include <array>
#include <iostream>
#include <limits>

using namespace compat::synthetic_hle;

namespace {
unsigned checks = 0, failed = 0;
void check(bool result, const char* message) {
    ++checks;
    if (!result) { ++failed; std::cerr << "FAIL " << message << '\n'; }
}
Request req(Service service, std::uint64_t handle = 0, std::uint64_t value = 0) {
    Request r{};
    r.service = static_cast<std::uint32_t>(service); r.handle = handle; r.value = value;
    return r;
}
Response open(Runtime& rt, std::string_view name) {
    auto r = req(Service::open_blob); r.name = name; return rt.invoke(r);
}
Response read(Runtime& rt, std::uint64_t id, std::uint8_t* data, std::size_t cap, std::size_t n) {
    auto r = req(Service::read_blob, id);
    r.destination = data; r.destination_capacity = cap; r.count = n;
    return rt.invoke(r);
}
Response inject(Runtime& rt, InputState state) {
    auto r = req(Service::input_inject); r.input = state; return rt.invoke(r);
}
bool same(InputState a, InputState b) {
    return a.sequence == b.sequence && a.captured_at == b.captured_at &&
           a.buttons == b.buttons && a.x == b.x && a.y == b.y;
}
void test_mount_and_io() {
    Runtime rt;
    Request unknown{};
    unknown.service = 0xdeadbeefu;
    check(rt.invoke(unknown).status == Status::unsupported_service, "unknown before mount");
    check(rt.invoke(req(Service::clock_now)).status == Status::not_ready, "known before mount");
    check(rt.mount(nullptr, 1) == Status::invalid_argument, "null mount");
    check(rt.mount(nullptr, Runtime::max_blobs + 1) == Status::capacity, "mount count cap");
    std::array<std::uint8_t, 5> bytes{0x11,0x00,0xa5,0x79,0xff};
    std::array<std::uint8_t, Runtime::max_blob_size> big{};
    const BlobSpec dup[]{{"fixture.bin", bytes.data(), bytes.size()}, {"fixture.bin", nullptr, 0}};
    check(rt.mount(dup, 2) == Status::duplicate_name, "duplicate mount name");
    const BlobSpec over[]{{"one", big.data(), big.size()}, {"two", big.data(), big.size()},
                          {"three", bytes.data(), 1}};
    check(rt.mount(over, 3) == Status::capacity, "total payload cap");
    const BlobSpec malformed[]{{"x",nullptr,1}};
    check(rt.mount(malformed, 1) == Status::invalid_argument, "null blob bytes");
    const BlobSpec oversized[]{{"x",bytes.data(),Runtime::max_blob_size+1}};
    check(rt.mount(oversized, 1) == Status::capacity, "per blob cap");
    const BlobSpec bad[]{{"../fixture.bin",bytes.data(),bytes.size()}};
    check(rt.mount(bad, 1) == Status::invalid_name, "mount rejects traversal");
    check(rt.invoke(req(Service::clock_now)).status == Status::not_ready, "failed mount atomic");
    const BlobSpec specs[]{{"fixture.bin",bytes.data(),bytes.size()},{"empty",nullptr,0}};
    check(rt.mount(specs,2) == Status::ok, "valid mount");
    bytes.fill(0x33);
    check(rt.mount(specs,2) == Status::already_mounted, "remount rejected");
    check(rt.invoke(unknown).status == Status::unsupported_service, "unsupported id");
    const std::array<std::string_view, 10> bad_names{
        "../fixture.bin", "/fixture.bin", "C:fixture.bin", "C:\\fixture.bin",
        "a/b", ".hidden", "a..b", "a%b", "", std::string_view("ab\0cd",5)};
    for (auto name : bad_names) check(open(rt,name).status == Status::invalid_name, "bad name");
    check(open(rt,"123456789012345678901234567890123").status == Status::invalid_name, "name cap");
    check(open(rt,"FIXTURE.BIN").status == Status::not_found, "case sensitive virtual lookup");
    check(open(rt,"missing.bin").status == Status::not_found, "absent blob");
    const auto a = open(rt,"fixture.bin");
    const auto b = open(rt,"fixture.bin");
    const auto empty = open(rt,"empty");
    check(a.status == Status::ok && a.handle != 0 && a.value == 5, "open blob");
    check(b.status == Status::ok && b.handle != a.handle, "separate handle");
    const auto token=rt.invoke(req(Service::timer_create,0,5));
    check(token.status == Status::ok && token.handle != a.handle && token.handle != b.handle, "global token uniqueness");
    check(rt.invoke(req(Service::timer_poll,a.handle)).status == Status::invalid_handle, "blob not timer handle");
    check(empty.status == Status::ok && empty.value == 0, "open empty");
    std::array<std::uint8_t,4> dest{0xcc,0xcc,0xcc,0xcc};
    const auto untouched = dest;
    check(read(rt,a.handle,dest.data(),dest.size(),5).status == Status::out_of_range, "read beyond span");
    std::array<std::uint8_t,Runtime::max_read+1> large_dest{};
    check(read(rt,a.handle,large_dest.data(),large_dest.size(),large_dest.size()).status == Status::out_of_range, "read beyond transfer cap");
    check(read(rt,a.handle,nullptr,1,1).status == Status::invalid_argument, "null nonempty destination");
    check(dest == untouched, "rejected reads do not mutate destination");
    auto out = read(rt,a.handle,dest.data(),dest.size(),2);
    check(out.status == Status::ok && out.transferred == 2 && out.value == 2 &&
          dest == std::array<std::uint8_t,4>{0x11,0x00,0xcc,0xcc}, "copied authored bytes and position");
    check(rt.invoke(req(Service::seek_blob,a.handle,6)).status == Status::out_of_range, "seek past EOF");
    out = read(rt,a.handle,dest.data(),dest.size(),4);
    check(out.status == Status::ok && out.transferred == 3 && out.value == 5 &&
          dest == std::array<std::uint8_t,4>{0xa5,0x79,0xff,0xcc}, "short read at EOF preserves tail");
    const auto last = dest;
    out = read(rt,a.handle,dest.data(),dest.size(),1);
    check(out.status == Status::ok && out.transferred == 0 && dest == last, "EOF read");
    out = read(rt,b.handle,dest.data(),dest.size(),1);
    check(out.status == Status::ok && out.value == 1 && dest[0] == 0x11, "independent cursor");
    out = read(rt,empty.handle,dest.data(),dest.size(),4);
    check(out.status == Status::ok && out.transferred == 0, "empty blob EOF");
    out = read(rt,b.handle,nullptr,0,0);
    check(out.status == Status::ok && out.value == 1, "zero length read");
    check(rt.invoke(req(Service::seek_blob,b.handle,3)).status == Status::ok, "seek");
    out = read(rt,b.handle,dest.data(),dest.size(),1);
    check(out.status == Status::ok && out.value == 4 && dest[0] == 0x79, "seek actual byte");
    check(rt.invoke(req(Service::close_blob,a.handle)).status == Status::ok, "close");
    check(rt.invoke(req(Service::close_blob,a.handle)).status == Status::invalid_handle, "double close");
    check(read(rt,a.handle,dest.data(),dest.size(),1).status == Status::invalid_handle, "stale reader");
    const auto reopen = open(rt,"fixture.bin");
    check(reopen.status == Status::ok && reopen.handle != a.handle, "no stale alias after slot reuse");
    check(read(rt,a.handle,dest.data(),dest.size(),1).status == Status::invalid_handle, "stale id after reopen");
    for (std::size_t i=3; i<Runtime::max_open_handles; ++i) {
        check(open(rt,"fixture.bin").status == Status::ok, "bounded handle slots");
    }
    check(open(rt,"fixture.bin").status == Status::capacity, "open handle cap");
}
void test_clock_and_input() {
    Runtime rt;
    check(rt.mount(nullptr,0) == Status::ok, "empty mount");
    check(rt.invoke(req(Service::clock_now)).value == 0, "initial time");
    check(rt.invoke(req(Service::clock_inject,0,100)).value == 100, "clock injected");
    check(rt.invoke(req(Service::clock_inject,0,100)).status == Status::ok, "equal time accepted");
    check(rt.invoke(req(Service::clock_inject,0,99)).status == Status::time_regression, "clock regression rejected");
    check(rt.invoke(req(Service::clock_now)).value == 100, "rejected time preserves clock");
    auto timer = rt.invoke(req(Service::timer_create,0,5));
    check(timer.status == Status::ok && timer.handle != 0 && timer.value == 105 && !timer.signaled, "timer create");
    auto zero = rt.invoke(req(Service::timer_create,0,0));
    check(zero.status == Status::ok && zero.signaled && zero.value == 100, "zero-delay timer");
    auto poll = rt.invoke(req(Service::timer_poll,timer.handle));
    check(poll.status == Status::ok && poll.value == 5 && !poll.signaled, "timer remaining");
    check(rt.invoke(req(Service::seek_blob,timer.handle,0)).status == Status::invalid_handle, "timer not blob handle");
    check(rt.invoke(req(Service::clock_inject,0,104)).status == Status::ok, "clock advance");
    poll = rt.invoke(req(Service::timer_poll,timer.handle));
    check(!poll.signaled && poll.value == 1, "before deadline");
    check(rt.invoke(req(Service::clock_inject,0,105)).status == Status::ok, "clock deadline");
    poll = rt.invoke(req(Service::timer_poll,timer.handle));
    check(poll.status == Status::ok && poll.signaled && poll.value == 0, "at deadline");
    check(rt.invoke(req(Service::clock_inject,0,112)).status == Status::ok, "past deadline");
    poll = rt.invoke(req(Service::timer_poll,timer.handle));
    check(poll.signaled && poll.value == 0, "timer remains latched");
    check(rt.invoke(req(Service::timer_cancel,timer.handle)).status == Status::ok, "cancel timer");
    check(rt.invoke(req(Service::timer_poll,timer.handle)).status == Status::invalid_handle, "timer stale");
    for (std::size_t i=1; i<Runtime::max_timers; ++i) {
        const auto t=rt.invoke(req(Service::timer_create,0,3));
        check(t.status == Status::ok && t.handle != timer.handle, "bounded timer slots distinct ids");
    }
    check(rt.invoke(req(Service::timer_create,0,3)).status == Status::capacity, "timer cap");
    auto snapshot = rt.invoke(req(Service::input_read));
    check(snapshot.status == Status::ok && !snapshot.signaled && same(snapshot.input,{}), "initial neutral input");
    check(inject(rt,{0,112,1,0,0}).status == Status::invalid_input, "zero sequence reject");
    const InputState input{1,112,0x8001,-32767,32767};
    check(inject(rt,input).status == Status::ok, "bounded snapshot injected");
    snapshot=rt.invoke(req(Service::input_read));
    check(snapshot.signaled && same(snapshot.input,input), "atomic complete input snapshot");
    const InputState invalid[] = {
        InputState{1,112,0,0,0}, InputState{2,111,0,0,0}, InputState{2,113,0,0,0},
        InputState{2,112,0x10000,0,0}, InputState{2,112,0,-32768,0}, InputState{2,112,0,0,32768}};
    for (auto in : invalid) check(inject(rt,in).status == Status::invalid_input, "bad input reject");
    check(same(rt.invoke(req(Service::input_read)).input,input), "invalid input leaves snapshot intact");
    const InputState next{2,112,0,10,-10};
    check(inject(rt,next).status == Status::ok, "sequence advances");
    check(same(rt.invoke(req(Service::input_read)).input,next), "input updated");
    constexpr auto max = std::numeric_limits<std::uint64_t>::max();
    check(rt.invoke(req(Service::clock_inject,0,max-1)).status == Status::ok, "near max clock");
    check(rt.invoke(req(Service::timer_cancel,zero.handle)).status == Status::ok, "free timer slot");
    check(rt.invoke(req(Service::timer_create,0,2)).status == Status::arithmetic_overflow, "deadline overflow rejected");
    const auto last=rt.invoke(req(Service::timer_create,0,1));
    check(last.status == Status::ok && last.value == max, "exact max deadline");
    check(rt.invoke(req(Service::clock_inject,0,max)).status == Status::ok, "max clock");
    check(rt.invoke(req(Service::timer_poll,last.handle)).signaled, "max deadline signaled");
}
std::array<std::uint64_t,10> replay() {
    Runtime rt;
    const std::uint8_t data[]{9,2,7};
    const BlobSpec spec{"replay.bin",data,3};
    const auto mounted=rt.mount(&spec,1);
    const auto a=open(rt,"replay.bin");
    std::uint8_t dest[2]{0,0};
    const auto r=read(rt,a.handle,dest,2,2);
    const auto now=rt.invoke(req(Service::clock_inject,0,40));
    const auto t=rt.invoke(req(Service::timer_create,0,8));
    const auto input=inject(rt,{1,40,3,1,-1});
    const auto later=rt.invoke(req(Service::clock_inject,0,48));
    const auto signaled=rt.invoke(req(Service::timer_poll,t.handle));
    return {static_cast<std::uint64_t>(mounted),a.handle,r.transferred,dest[0],dest[1],
            now.value,t.value,input.input.buttons,later.value,signaled.signaled ? 1u : 0u};
}
} // namespace

int main() {
    test_mount_and_io();
    test_clock_and_input();
    const std::array<std::uint64_t,10> expected{0,1,2,9,2,40,48,3,48,1};
    const auto first=replay();
    check(first == expected, "hardcoded replay oracle");
    check(replay() == first, "fresh runtime replay deterministic");
    std::cout << "SYNTHETIC_HLE checks=" << checks << " passed=" << checks-failed
              << " failed=" << failed << '\n';
    return failed == 0 ? 0 : 1;
}
