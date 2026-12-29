#include "../runtime/hle/guest_bridge.hpp"

#include <algorithm>
#include <array>
#include <iostream>
#include <limits>
#include <string_view>

using namespace compat::synthetic_hle;
namespace {
using U64 = std::uint64_t;
using U32 = std::uint32_t;
using Byte = std::uint8_t;
using Memory = std::array<Byte, 4096>;
using Reply = std::array<Byte, 64>;
constexpr U64 base = 0x200000;
constexpr U64 umax = std::numeric_limits<U64>::max();
constexpr std::size_t q = 13, r = 101, payload = 300;
unsigned checks = 0, failures = 0;

void check(bool success, std::string_view name) {
    ++checks;
    if (!success) {
        ++failures;
        std::cerr << "FAIL " << name << '\n';
    }
}
// Independent construction using base-256 division, not the implementation's
// loads/stores. Explicit literal reply bytes also anchor endian and offsets.
void bytes(Byte* destination, U64 value, unsigned count) {
    for (unsigned i = 0; i < count; ++i) {
        destination[i] = static_cast<Byte>(value % 256u);
        value /= 256u;
    }
}
struct Harness {
    Runtime rt;
    Memory mem{};
    U64 origin = base;
    void reset() { mem.fill(0xcc); }
    GuestMemory view() { return {mem.data(), mem.size(), origin}; }
    void packet(U32 service, U64 handle = 0, U64 value = 0,
                U64 address = 0, U64 length = 0, U32 reserved = 0) {
        bytes(mem.data() + q, service, 4);
        bytes(mem.data() + q + 4, reserved, 4);
        bytes(mem.data() + q + 8, handle, 8);
        bytes(mem.data() + q + 16, value, 8);
        bytes(mem.data() + q + 24, address, 8);
        bytes(mem.data() + q + 32, length, 8);
    }
    void packet(Service service, U64 handle = 0, U64 value = 0,
                U64 address = 0, U64 length = 0) {
        packet(static_cast<U32>(service), handle, value, address, length);
    }
    GuestResult call(std::size_t reply_offset = r) {
        return invoke_guest(rt, view(), origin + q, origin + reply_offset);
    }
    void unchanged(GuestCode code, Status status, std::string_view label,
                   std::size_t reply_offset = r) {
        const auto before = mem;
        const auto result = call(reply_offset);
        check(result.code == code && result.service_status == status && mem == before, label);
    }
    void unchanged(GuestCode code, std::string_view label, std::size_t reply_offset = r) {
        unchanged(code, Status::ok, label, reply_offset);
    }
    void success(Reply expected, std::string_view label,
                 std::size_t reply_offset = r,
                 std::size_t data_offset = 0, std::string_view data = {}) {
        auto whole = mem;
        std::copy(expected.begin(), expected.end(), whole.begin() + reply_offset);
        for (std::size_t i = 0; i < data.size(); ++i) whole[data_offset + i] = static_cast<Byte>(data[i]);
        const auto result = call(reply_offset);
        check(result.code == GuestCode::ok && result.service_status == Status::ok && mem == whole, label);
    }
    void put_name(std::size_t at, std::string_view name) {
        for (std::size_t i = 0; i < name.size(); ++i) mem[at + i] = static_cast<Byte>(name[i]);
    }
};
Reply expected(U64 handle = 0, U64 value = 0, U64 count = 0, bool signaled = false) {
    Reply reply{};
    bytes(reply.data(), handle, 8);
    bytes(reply.data() + 8, value, 8);
    bytes(reply.data() + 16, count, 8);
    reply[24] = signaled ? 1 : 0;
    return reply;
}
Request host(Service service, U64 value = 0) {
    Request req{};
    req.service = static_cast<U32>(service);
    req.value = value;
    return req;
}

void validation() {
    Harness h;
    h.reset();
    h.packet(Service::clock_now);
    const auto before = h.mem;
    auto fault = [&](GuestMemory m, U64 in, U64 out, GuestCode code, std::string_view label) {
        const auto result = invoke_guest(h.rt, m, in, out);
        check(result.code == code && result.service_status == Status::ok && h.mem == before, label);
    };
    fault({nullptr,1,base}, 0, 0, GuestCode::bad_memory, "null nonempty window");
    fault({h.mem.data(),4097,base}, 0, 0, GuestCode::bad_memory, "window cap");
    fault({h.mem.data(),4096,umax-4095}, 0, 0, GuestCode::bad_memory, "window wrap");
    fault({nullptr,0,base}, base, base, GuestCode::bad_request, "empty address window");
    fault(h.view(), base-1, base, GuestCode::bad_request, "request below base");
    fault(h.view(), base+4096-39, 0, GuestCode::bad_request, "request one byte over");
    fault(h.view(), umax, base+r, GuestCode::bad_request, "request high address");
    fault(h.view(), base+q, base+4096-63, GuestCode::bad_reply, "reply one byte over");
    fault(h.view(), base+q, base-1, GuestCode::bad_reply, "reply below base");
    fault(h.view(), base+q, umax, GuestCode::bad_reply, "reply high address");
    h.unchanged(GuestCode::service_error, Status::not_ready, "valid service without mount");

    h.packet(0x12345678, 1, 2, umax, umax, 1);
    h.unchanged(GuestCode::bad_reply, "reply check before packet", 4096-63);
    h.unchanged(GuestCode::invalid_packet, "reserved check before unknown");
    h.packet(0x12345678, 1, 2, umax, umax);
    h.unchanged(GuestCode::unsupported_service, "unknown ignores untrusted payload");
    h.packet(Service::clock_inject, 0, 99);
    h.unchanged(GuestCode::host_only_service, "guest clock injection denied before mount");
    h.packet(Service::input_inject, 1, 2, umax, umax);
    h.unchanged(GuestCode::host_only_service, "guest input injection denied");
    h.packet(Service::open_blob, 1, 0, umax, umax);
    h.unchanged(GuestCode::invalid_packet, "open unused handle before payload");
    h.packet(Service::open_blob, 0, 1, base+payload, 1);
    h.unchanged(GuestCode::invalid_packet, "open unused value");
    h.packet(Service::open_blob, 0, 0, base+payload, 0);
    h.unchanged(GuestCode::bad_payload, "empty name length");
    h.packet(Service::open_blob, 0, 0, base+payload, 33);
    h.unchanged(GuestCode::bad_payload, "name cap");
    h.packet(Service::open_blob, 0, 0, umax, 1);
    h.unchanged(GuestCode::bad_payload, "name high address");
    h.packet(Service::read_blob, 0, 1, umax, umax);
    h.unchanged(GuestCode::invalid_packet, "read unused value before bad payload");
    h.packet(Service::read_blob, 0, 0, base+payload, 1025);
    h.unchanged(GuestCode::bad_payload, "transfer cap before invalid handle");
    h.packet(Service::read_blob, 0, 0, umax, 2);
    h.unchanged(GuestCode::bad_payload, "payload wrap");
    h.packet(Service::read_blob, 0, 0, base+4095, 2);
    h.unchanged(GuestCode::bad_payload, "payload one byte over");
    h.packet(Service::read_blob, 0, 0, base+4097, 0);
    h.unchanged(GuestCode::bad_payload, "zero extent still mapped");
    h.packet(Service::read_blob, 0, 0, base+r+63, 2);
    h.unchanged(GuestCode::overlapping_output, "partial tail overlap before invalid handle");
    h.packet(Service::read_blob, 0, 0, base+r-1, 2);
    h.unchanged(GuestCode::overlapping_output, "partial head overlap");
    h.packet(Service::read_blob, 0, 0, base+r, 64);
    h.unchanged(GuestCode::overlapping_output, "exact output overlap");
    h.packet(Service::seek_blob, 1, 0, base, 0);
    h.unchanged(GuestCode::invalid_packet, "seek requires absent payload");
    h.packet(Service::close_blob, 1, 1);
    h.unchanged(GuestCode::invalid_packet, "close unused value");
    h.packet(Service::timer_create, 1);
    h.unchanged(GuestCode::invalid_packet, "timer create unused handle");
    h.packet(Service::timer_poll, 1, 0, 0, 1);
    h.unchanged(GuestCode::invalid_packet, "timer poll unused payload");
    h.packet(Service::timer_cancel, 1, 1);
    h.unchanged(GuestCode::invalid_packet, "timer cancel unused value");
    h.packet(Service::clock_now, 1);
    h.unchanged(GuestCode::invalid_packet, "clock unused handle");
    h.packet(Service::input_read, 0, 1);
    h.unchanged(GuestCode::invalid_packet, "input unused value");
    check(static_cast<U32>(GuestCode::ok) == 0 &&
          static_cast<U32>(GuestCode::bad_memory) == 1 &&
          static_cast<U32>(GuestCode::bad_request) == 2 &&
          static_cast<U32>(GuestCode::bad_reply) == 3 &&
          static_cast<U32>(GuestCode::invalid_packet) == 4 &&
          static_cast<U32>(GuestCode::unsupported_service) == 5 &&
          static_cast<U32>(GuestCode::host_only_service) == 6 &&
          static_cast<U32>(GuestCode::bad_payload) == 7 &&
          static_cast<U32>(GuestCode::overlapping_output) == 8 &&
          static_cast<U32>(GuestCode::service_error) == 9, "stable synthetic code numbers");
}

void virtual_io() {
    Harness h;
    h.reset();
    std::array<Byte, 5> blob{0x11, 0x00, 0xa5, 0x79, 0xff};
    const BlobSpec specs[]{{"x.bin",blob.data(),blob.size()},{"empty",nullptr,0}};
    check(h.rt.mount(specs, 2) == Status::ok, "mount authored payload");
    blob.fill(0x55);

    h.put_name(payload, "../x.bin");
    h.packet(Service::open_blob, 0, 0, base+payload, 8);
    h.unchanged(GuestCode::service_error, Status::invalid_name, "reject traversal in mapped bytes");
    h.put_name(payload, std::string_view("x\0bin",5));
    h.packet(Service::open_blob, 0, 0, base+payload, 5);
    h.unchanged(GuestCode::service_error, Status::invalid_name, "reject embedded NUL");
    h.put_name(payload, std::string_view("\xff",1));
    h.packet(Service::open_blob, 0, 0, base+payload, 1);
    h.unchanged(GuestCode::service_error, Status::invalid_name, "reject non ASCII");
    h.put_name(payload, "absent");
    h.packet(Service::open_blob, 0, 0, base+payload, 6);
    h.unchanged(GuestCode::service_error, Status::not_found, "missing virtual name");

    h.put_name(r+3, "x.bin");
    h.packet(Service::open_blob, 0, 0, base+r+3, 5);
    h.success(expected(1,5), "name may alias reply; previous failures consumed no token");
    h.put_name(payload, "x.bin");
    h.packet(Service::open_blob, 0, 0, base+payload, 5);
    h.success(expected(2,5), "request and reply may exactly alias", q);
    h.put_name(payload, "empty");
    h.packet(Service::open_blob, 0, 0, base+payload, 5);
    h.success(expected(3,0), "empty blob");

    h.packet(Service::read_blob, 99, 0, base+payload, 4);
    h.unchanged(GuestCode::service_error, Status::invalid_handle, "bad handle preserves memory");
    h.packet(Service::read_blob, 1, 0, base+r, 2);
    h.unchanged(GuestCode::overlapping_output, "overlap cannot advance cursor");
    h.packet(Service::read_blob, 1, 0, base+payload, 2);
    h.success(expected(0,2,2), "first two bytes through staged guest read", r, payload,
              std::string_view("\x11\x00",2));
    h.packet(Service::seek_blob, 1, 6);
    h.unchanged(GuestCode::service_error, Status::out_of_range, "failed seek leaves cursor");
    h.packet(Service::read_blob, 1, 0, base+r+64, 4);
    h.success(expected(0,5,3), "adjacent output allowed; short read preserves tail", r, r+64,
              std::string_view("\xa5\x79\xff",3));
    h.packet(Service::read_blob, 1, 0, base+r, 1);
    h.unchanged(GuestCode::overlapping_output, "overlap rejected at EOF");
    h.packet(Service::read_blob, 1, 0, base+payload, 1);
    h.success(expected(0,5), "EOF does not modify payload");
    h.packet(Service::read_blob, 2, 0, base+q, 1);
    h.success(expected(0,1,1), "payload may alias request after snapshot", r, q,
              std::string_view("\x11",1));
    h.packet(Service::read_blob, 2, 0, base+4096, 0);
    h.success(expected(0,1), "empty span at endpoint");
    h.packet(Service::read_blob, 2, 0, base+r, 0);
    h.success(expected(0,1), "empty span may alias reply");
    h.packet(Service::read_blob, 3, 0, base+payload, 1024);
    h.success(expected(), "max transfer accepted with zero-byte EOF");
    h.packet(Service::seek_blob, 2, 4);
    h.success(expected(0,4), "seek success");
    h.packet(Service::read_blob, 2, 0, base+4095, 1);
    h.success(expected(0,5,1), "last mapped byte allowed", r,4095,std::string_view("\xff",1));
    h.packet(Service::close_blob, 2);
    h.unchanged(GuestCode::bad_reply, "bad reply must not close token", 4096-63);
    h.success(expected(), "close still works");
    h.unchanged(GuestCode::service_error, Status::invalid_handle, "stale token rejected");
}

void clock_input() {
    Harness h;
    h.reset();
    check(h.rt.mount(nullptr,0) == Status::ok, "empty trusted mount");
    h.packet(Service::input_read);
    h.success(expected(), "initial absent input all zero");
    h.packet(Service::clock_now);
    h.success(expected(), "initial time");
    constexpr U64 ticks = 0x0123456789abcdefULL;
    check(h.rt.invoke(host(Service::clock_inject,ticks)).status == Status::ok, "trusted injection");
    h.packet(Service::clock_now);
    Reply little{};
    const std::array<Byte,8> tick_bytes{0xef,0xcd,0xab,0x89,0x67,0x45,0x23,0x01};
    std::copy(tick_bytes.begin(), tick_bytes.end(), little.begin()+8);
    h.success(little, "exact literal LE clock bytes");
    h.packet(Service::clock_inject, 0, ticks+100);
    h.unchanged(GuestCode::host_only_service, "guest cannot advance injected time");
    h.packet(Service::clock_now);
    h.success(little, "time remains unchanged");

    h.packet(Service::timer_create, 0, umax);
    h.unchanged(GuestCode::service_error, Status::arithmetic_overflow, "deadline overflow");
    h.packet(Service::timer_create, 0, 7);
    h.unchanged(GuestCode::bad_reply, "bad reply prevents timer allocation", 4096-63);
    h.success(expected(1,ticks+7), "timer token and checked deadline");
    h.packet(Service::timer_poll, 1);
    h.success(expected(0,7), "remaining time");
    check(h.rt.invoke(host(Service::clock_inject,ticks+7)).status == Status::ok, "trusted deadline time");
    h.success(expected(0,0,0,true), "expired timer");
    h.packet(Service::timer_create, 0, 0);
    h.success(expected(2,ticks+7,0,true), "instant timer");
    h.packet(Service::timer_cancel, 1);
    h.success(expected(), "cancel timer");
    h.packet(Service::timer_poll, 1);
    h.unchanged(GuestCode::service_error, Status::invalid_handle, "stale timer");

    auto trusted = host(Service::input_inject);
    trusted.input = {0x1020304050607080ULL,ticks+7,0xa55au,-32767,32767};
    check(h.rt.invoke(trusted).status == Status::ok, "trusted control sample");
    h.packet(Service::input_inject);
    h.unchanged(GuestCode::host_only_service, "guest cannot inject controls");
    h.packet(Service::input_read);
    Reply sample{};
    sample[24] = 1;
    const std::array<Byte,8> seq{0x80,0x70,0x60,0x50,0x40,0x30,0x20,0x10};
    const std::array<Byte,8> time{0xf6,0xcd,0xab,0x89,0x67,0x45,0x23,0x01};
    const std::array<Byte,12> controls{0x5a,0xa5,0,0, 0x01,0x80,0xff,0xff, 0xff,0x7f,0,0};
    std::copy(seq.begin(), seq.end(), sample.begin()+32);
    std::copy(time.begin(), time.end(), sample.begin()+40);
    std::copy(controls.begin(), controls.end(), sample.begin()+48);
    h.success(sample, "control snapshot literal bytes incl negative axis and reserved fields", q+1);
}

void high_address() {
    Harness h;
    h.origin = umax - h.mem.size();
    h.reset();
    check(h.rt.mount(nullptr,0) == Status::ok, "high base mount");
    h.packet(Service::clock_now);
    h.success(expected(), "request and reply near max address",4096-64);
    h.packet(Service::read_blob, 0, 0, umax, 0);
    h.unchanged(GuestCode::service_error, Status::invalid_handle,
                "representable high endpoint empty span");
    h.packet(Service::read_blob, 0, 0, umax, 1);
    h.unchanged(GuestCode::bad_payload, "nonempty high endpoint rejected");
}
} // namespace

int main() {
    validation();
    virtual_io();
    clock_input();
    high_address();
    std::cout << "SYNTHETIC_GUEST_HLE checks=" << checks
              << " passed=" << checks-failures << " failed=" << failures << '\n';
    return failures == 0 ? 0 : 1;
}
