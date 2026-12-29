#include "selftest.hpp"
#include "services.hpp"

#include <array>
#include <limits>
#include <string>

namespace compat::synthetic_hle {
namespace {
using std::string;
using std::to_string;

// All report strings originate from authored labels, enum names and numbers.
// No guest/user strings, filenames or runtime-controlled JSON punctuation.
class Ledger {
public:
    void record(const char* id, const string& observed, const char* expected) {
        const bool pass = observed == expected;
        if (count_++) rows_ += ',';
        if (pass) ++passed_;
        rows_ += "{\"id\":\"" + string(id) + "\",\"observed\":\"" + observed +
            "\",\"expected\":\"" + expected + "\",\"passed\":" +
            (pass ? "true}" : "false}");
    }
    string report() const {
        return "{\"schema\":\"synthetic-hle-selftest-v1\","
               "\"scope\":\"fixture-only-not-ps2-bios-or-syscall-compatibility\","
               "\"checks\":" + to_string(count_) + ",\"passed\":" + to_string(passed_) +
               ",\"failed\":" + to_string(count_ - passed_) + ",\"cases\":[" + rows_ + "]}";
    }
private:
    unsigned count_ = 0;
    unsigned passed_ = 0;
    string rows_;
};

string status(Status s) { return string(status_name(s)); }
string status(Response r) { return status(r.status); }
string value(Response r) { return status(r) + ":" + to_string(r.value); }
string timer(Response r) { return value(r) + ":" + (r.signaled ? "1" : "0"); }
string input(Response r) {
    return status(r) + ":" + (r.signaled ? "1" : "0") + ":" +
        to_string(r.input.sequence) + ":" + to_string(r.input.captured_at) + ":" +
        to_string(r.input.buttons) + ":" + to_string(r.input.x) + ":" + to_string(r.input.y);
}
Request request(Service service, std::uint64_t handle=0, std::uint64_t value=0) {
    Request r{};
    r.service = static_cast<std::uint32_t>(service);
    r.handle = handle;
    r.value = value;
    return r;
}
Response open(Runtime& rt, std::string_view name) {
    auto r = request(Service::open_blob);
    r.name = name;
    return rt.invoke(r);
}
using Bytes = std::array<std::uint8_t, 4>;
Response read(Runtime& rt, std::uint64_t handle, Bytes& bytes, std::size_t count) {
    auto r = request(Service::read_blob, handle);
    r.destination = bytes.data();
    r.destination_capacity = bytes.size();
    r.count = count;
    return rt.invoke(r);
}
string io(Response r, const Bytes& bytes) {
    string result = value(r) + ":" + to_string(r.transferred) + ":";
    constexpr char hex[] = "0123456789abcdef";
    for (auto b : bytes) { result += hex[b >> 4]; result += hex[b & 15]; }
    return result;
}
Response inject(Runtime& rt, InputState input) {
    auto r = request(Service::input_inject);
    r.input = input;
    return rt.invoke(r);
}

void test_io(Ledger& ledger) {
    Runtime rt;
    ledger.record("unmounted_clock", status(rt.invoke(request(Service::clock_now))), "not_ready");
    Request unknown{};
    unknown.service = 0xdeadcafe;
    ledger.record("unknown_service", status(rt.invoke(unknown)), "unsupported_service");
    std::array<std::uint8_t, 6> source{0x19,0xe0,0x00,0xff,0x42,0xa7};
    const BlobSpec bad{"../escape",source.data(),source.size()};
    ledger.record("reject_traversal_mount", status(rt.mount(&bad,1)), "invalid_name");
    ledger.record("failed_mount_atomic", status(rt.invoke(request(Service::clock_now))), "not_ready");
    const BlobSpec blob{"test.bin",source.data(),source.size()};
    ledger.record("valid_mount", status(rt.mount(&blob,1)), "ok");
    source.fill(0);
    ledger.record("reject_remount", status(rt.mount(&blob,1)), "already_mounted");
    ledger.record("reject_traversal_open", status(open(rt,"../test.bin")), "invalid_name");
    ledger.record("missing_blob", status(open(rt,"missing")), "not_found");
    const auto a = open(rt,"test.bin");
    const auto b = open(rt,"test.bin");
    ledger.record("open_copy", value(a) + ":" + (a.handle != 0 ? "1" : "0"), "ok:6:1");
    ledger.record("separate_handles", status(b) + ":" + (b.handle != 0 && a.handle != b.handle ? "1" : "0"), "ok:1");
    Bytes bytes{0xcc,0xcc,0xcc,0xcc};
    auto response = read(rt,a.handle,bytes,5);
    ledger.record("reject_overread", io(response,bytes), "out_of_range:0:0:cccccccc");
    response = read(rt,a.handle,bytes,3);
    ledger.record("copied_bytes", io(response,bytes), "ok:3:3:19e000cc");
    ledger.record("reject_seek_past_end", status(rt.invoke(request(Service::seek_blob,a.handle,7))), "out_of_range");
    response = read(rt,a.handle,bytes,4);
    ledger.record("short_eof_read", io(response,bytes), "ok:6:3:ff42a7cc");
    response = read(rt,a.handle,bytes,1);
    ledger.record("eof_unchanged", io(response,bytes), "ok:6:0:ff42a7cc");
    bytes.fill(0xcc);
    response = read(rt,b.handle,bytes,2);
    ledger.record("independent_cursor", io(response,bytes), "ok:2:2:19e0cccc");
    ledger.record("seek_blob", value(rt.invoke(request(Service::seek_blob,b.handle,4))), "ok:4");
    response = read(rt,b.handle,bytes,2);
    ledger.record("seek_read_bytes", io(response,bytes), "ok:6:2:42a7cccc");
    ledger.record("close_blob", status(rt.invoke(request(Service::close_blob,a.handle))), "ok");
    response = read(rt,a.handle,bytes,1);
    ledger.record("stale_handle", io(response,bytes), "invalid_handle:0:0:42a7cccc");
    const auto again = open(rt,"test.bin");
    ledger.record("no_handle_alias", status(again) + ":" + (again.handle != 0 && again.handle != a.handle && again.handle != b.handle ? "1" : "0"), "ok:1");
}

void test_time_input(Ledger& ledger) {
    Runtime rt;
    ledger.record("mount_empty", status(rt.mount(nullptr,0)), "ok");
    ledger.record("clock_initial", value(rt.invoke(request(Service::clock_now))), "ok:0");
    ledger.record("clock_inject", value(rt.invoke(request(Service::clock_inject,0,50))), "ok:50");
    ledger.record("clock_no_regression", status(rt.invoke(request(Service::clock_inject,0,49))), "time_regression");
    ledger.record("clock_unchanged", value(rt.invoke(request(Service::clock_now))), "ok:50");
    const auto alarm = rt.invoke(request(Service::timer_create,0,4));
    ledger.record("timer_create", timer(alarm) + ":" + (alarm.handle != 0 ? "1" : "0"), "ok:54:0:1");
    ledger.record("timer_remaining", timer(rt.invoke(request(Service::timer_poll,alarm.handle))), "ok:4:0");
    ledger.record("timer_cross_type_reject", status(rt.invoke(request(Service::close_blob,alarm.handle))), "invalid_handle");
    ledger.record("clock_advance", value(rt.invoke(request(Service::clock_inject,0,53))), "ok:53");
    ledger.record("timer_before_deadline", timer(rt.invoke(request(Service::timer_poll,alarm.handle))), "ok:1:0");
    ledger.record("clock_deadline", value(rt.invoke(request(Service::clock_inject,0,54))), "ok:54");
    ledger.record("timer_signaled", timer(rt.invoke(request(Service::timer_poll,alarm.handle))), "ok:0:1");
    ledger.record("timer_cancel", status(rt.invoke(request(Service::timer_cancel,alarm.handle))), "ok");
    ledger.record("timer_stale", status(rt.invoke(request(Service::timer_poll,alarm.handle))), "invalid_handle");
    ledger.record("initial_input", input(rt.invoke(request(Service::input_read))), "ok:0:0:0:0:0:0");
    ledger.record("inject_snapshot", input(inject(rt,{1,54,0x8103,-32767,1789})), "ok:1:1:54:33027:-32767:1789");
    ledger.record("read_snapshot", input(rt.invoke(request(Service::input_read))), "ok:1:1:54:33027:-32767:1789");
    ledger.record("reject_input_sequence", status(inject(rt,{1,54,0,0,0})), "invalid_input");
    ledger.record("reject_input_timestamp", status(inject(rt,{2,55,0,0,0})), "invalid_input");
    ledger.record("reject_input_button_mask", status(inject(rt,{2,54,0x10000,0,0})), "invalid_input");
    ledger.record("reject_input_axis", status(inject(rt,{2,54,0,32768,0})), "invalid_input");
    ledger.record("snapshot_unchanged", input(rt.invoke(request(Service::input_read))), "ok:1:1:54:33027:-32767:1789");
    ledger.record("advance_input", input(inject(rt,{2,54,0,26,-12})), "ok:1:2:54:0:26:-12");
    constexpr auto max = std::numeric_limits<std::uint64_t>::max();
    ledger.record("clock_near_overflow", value(rt.invoke(request(Service::clock_inject,0,max-1))), "ok:18446744073709551614");
    ledger.record("reject_deadline_overflow", status(rt.invoke(request(Service::timer_create,0,2))), "arithmetic_overflow");
}
} // namespace

std::string run_selftest_json() {
    Ledger ledger;
    test_io(ledger);
    test_time_input(ledger);
    return ledger.report();
}
} // namespace compat::synthetic_hle
