#include "../runtime/graphics/gif_packet.hpp"

#include <array>
#include <cstdint>
#include <iostream>
#include <limits>
#include <string_view>
#include <vector>

using namespace compat::gif;
using Bytes = std::vector<std::uint8_t>;
using U64 = std::uint64_t;

namespace {
unsigned checks = 0;
unsigned failures = 0;

void check(bool ok, const char* text, int line) {
    ++checks;
    if (!ok) {
        ++failures;
        std::cerr << "FAIL line=" << line << " " << text << "\n";
    }
}
#define CHECK(expr) check(static_cast<bool>(expr), #expr, __LINE__)

void half(Bytes& bytes, U64 word) {
    for (unsigned i = 0; i < 8; ++i) {
        bytes.push_back(static_cast<std::uint8_t>(word));
        word >>= 8;
    }
}
void quad(Bytes& bytes, U64 low, U64 high) {
    half(bytes, low);
    half(bytes, high);
}
// Authored fixture encoder; field assignments verified independently
// in PS2SDK's public SDK definitions. Golden literals below check byte order.
void tag(Bytes& bytes, unsigned loops, bool eop, unsigned mode,
        unsigned nreg, U64 regs, bool pre = false, unsigned prim = 0) {
    quad(bytes, U64{loops} + (eop ? 32768u : 0u)
          + (pre ? 0x400000000000ull : 0ull) + U64{prim} * 0x800000000000ull
          + U64{mode} * 0x0400000000000000ull + U64{nreg} * 0x1000000000000000ull,
          regs);
}
Result parse(const Bytes& bytes, Limits limits = {}) {
    return parse_packet(bytes.data(), bytes.size(), limits);
}
void fail_exact(const Bytes& bytes, Status expected, std::size_t at, Limits limits = {}) {
    const auto original = bytes;
    const auto r = parse(bytes, limits);
    CHECK(r.status == expected);
    CHECK(r.error_offset == at);
    CHECK(r.tags.empty() && r.records.empty() && r.consumed == 0);
    CHECK(bytes == original);
}
void valid_result(const Bytes& bytes, const Result& r, std::size_t tags, std::size_t records) {
    CHECK(r.status == Status::ok);
    CHECK(r.consumed == bytes.size() && r.error_offset == 0);
    CHECK(r.tags.size() == tags && r.records.size() == records);
}
void packed_golden() {
    // Literal 2-loop 3-register PACKED (PRIM, RGBAQ, A+D), PRE=1,
    // PRIM=3, EOP=1; unused nibbles must not become descriptors.
    const Bytes golden_header{
        0x02,0x80,0,0,0,0xc0,0x01,0x30,
        0x10,0xbe,0xbb,0xbb,0xbb,0xbb,0xbb,0xbb
    };
    Bytes bytes = golden_header;
    quad(bytes, 0x03, 0x1111111111111111ull);
    quad(bytes, 0x2222222200000015ull, 0x4444444400000035ull);
    quad(bytes, 0x1020304050607080ull, 0x4c);
    quad(bytes, 0x02, 0x5555555555555555ull);
    quad(bytes, 0xaaaaaaaa12345678ull, 0x7575757575757575ull);
    quad(bytes, 0x0100020003000400ull, 0x40);
    const auto original = bytes;
    auto r = parse(bytes);
    valid_result(bytes, r, 1, 6);
    if (r.tags.size() != 1 || r.records.size() != 6) return;
    const auto& t = r.tags[0];
    CHECK(t.offset == 0 && t.raw_low == 0x3001c00000008002ull);
    CHECK(t.raw_high == 0xbbbbbbbbbbbbbe10ull);
    CHECK(t.loops == 2 && t.eop && t.registers == 3);
    CHECK(t.prim_requested && t.prim == 3 && t.format == Format::packed);
    CHECK(t.payload_bytes == 96 && t.first_record == 0 && t.record_count == 6);
    CHECK(r.records[0].kind == Kind::packed_register && r.records[0].gs_address == 0);
    CHECK(r.records[1].kind == Kind::packed_register && r.records[1].gs_address == 1);
    CHECK(r.records[1].low == 0x2222222200000015ull && r.records[1].high == 0x4444444400000035ull);
    CHECK(r.records[2].kind == Kind::address_data && r.records[2].descriptor == 0xe);
    CHECK(r.records[2].gs_address == 0x4c && r.records[2].low == 0x1020304050607080ull);
    CHECK(r.records[2].high == 0x4c);
    CHECK(std::string_view(gs_register_name(r.records[2].gs_address)) == "FRAME_1");
    CHECK(r.records[3].gs_address == 0 && r.records[3].offset == 64);
    CHECK(r.records[5].gs_address == 0x40 && r.records[5].offset == 96);
    CHECK(bytes == original);

    Bytes unaligned{0x5a};
    unaligned.insert(unaligned.end(), bytes.begin(), bytes.end());
    auto u = parse_packet(unaligned.data()+1, bytes.size());
    valid_result(bytes, u, 1, 6);
    CHECK(u.records.size() == 6 && u.records[5].low == 0x0100020003000400ull);
}
void reglist_and_image() {
    // Two odd REGLIST payloads followed by IMAGE and an empty EOP tag.
    Bytes bytes;
    tag(bytes, 1, false, 1, 3, 0xf31, true, 6);
    quad(bytes, 0x1122334455667788ull, 0x1234abcd99887766ull);
    // NOP occupies the low half; ignored alignment padding contains noise.
    quad(bytes, 0xdeadbeefabcdef01ull, 0xffffffffffffffffull);
    tag(bytes, 1, false, 1, 1, 0x5);
    quad(bytes, 0xbbaa009988776655ull, 0x13);
    tag(bytes, 2, false, 2, 15, 0xffffffffffffffffull, true, 7);
    quad(bytes, 0x0102030405060708ull, 0x090a0b0c0d0e0f10ull);
    quad(bytes, 0xffffffffffffffffull, 0xabcdef0123456789ull);
    // NLOOP=0 ignores *all* active fields except EOP, even FLG=3.
    quad(bytes, 0xffffffffffff8000ull, 0xbbbbbbbbbbbbbbbbull);
    auto r = parse(bytes);
    valid_result(bytes, r, 4, 6);
    if (r.tags.size() != 4 || r.records.size() != 6) return;
    CHECK(r.tags[0].format == Format::reglist && r.tags[0].payload_bytes == 32);
    CHECK(r.tags[0].record_count == 3 && r.tags[0].registers == 3);
    CHECK(!r.tags[0].prim_requested && r.tags[0].prim == 0);
    CHECK(r.records[0].kind == Kind::reglist_register && r.records[0].gs_address == 0x01);
    CHECK(r.records[1].gs_address == 0x03 && r.records[1].offset == 24);
    CHECK(r.records[0].low == 0x1122334455667788ull && r.records[0].high == 0);
    CHECK(r.records[2].kind == Kind::nop && r.records[2].gs_address == no_address);
    CHECK(r.records[2].low == 0xdeadbeefabcdef01ull);
    CHECK(r.tags[1].offset == 48 && r.tags[1].first_record == 3 && r.tags[1].payload_bytes == 16);
    CHECK(r.records[3].low == 0xbbaa009988776655ull && r.records[3].gs_address == 5);
    CHECK(r.tags[2].offset == 80 && r.tags[2].format == Format::image);
    CHECK(r.tags[2].registers == 0 && r.tags[2].record_count == 2 && r.tags[2].payload_bytes == 32);
    CHECK(!r.tags[2].prim_requested && r.tags[2].prim == 0);
    CHECK(r.records[4].kind == Kind::image_quadword && r.records[4].gs_address == 0x54);
    CHECK(r.records[4].descriptor == no_address && r.records[4].offset == 96);
    CHECK(r.records[4].low == 0x0102030405060708ull && r.records[4].high == 0x090a0b0c0d0e0f10ull);
    CHECK(r.records[5].high == 0xabcdef0123456789ull && r.records[5].offset == 112);
    CHECK(r.tags[3].offset == 128 && r.tags[3].format == Format::empty && r.tags[3].eop);
    CHECK(r.tags[3].raw_high == 0xbbbbbbbbbbbbbbbbull);
    CHECK(r.tags[3].record_count == 0 && r.tags[3].payload_bytes == 0 && r.tags[3].registers == 0);

    fail_exact(bytes, Status::record_budget, 80, Limits{bytes.size(), 4, 5});
    fail_exact(bytes, Status::tag_budget, 128, Limits{bytes.size(), 3, 6});
    fail_exact(bytes, Status::byte_budget, 0, Limits{bytes.size()-1, 4, 6});
    const auto exact = parse(bytes, Limits{bytes.size(), 4, 6});
    valid_result(bytes, exact, 4, 6);
}
void edge_cases() {
    Bytes bytes;
    // Effective sixteen registers from NREG=0; verify order twice.
    tag(bytes, 2, true, 0, 0, 0x0123456789acdf01ull);
    for (unsigned i = 0; i < 32; ++i) quad(bytes, i, 0xf0u+i);
    auto r = parse(bytes);
    valid_result(bytes, r, 1, 32);
    const std::array<unsigned,16> expected{1,0,15,13,12,10,9,8,7,6,5,4,3,2,1,0};
    if (r.tags.size() == 1 && r.records.size() == 32) {
        CHECK(r.tags[0].registers == 16 && r.tags[0].payload_bytes == 512);
        for (unsigned i = 0; i < 32; ++i) {
            CHECK(r.records[i].descriptor == expected[i%16]);
            CHECK(r.records[i].low == i && r.records[i].high == 0xf0u+i);
        }
    }
    fail_exact(bytes, Status::record_budget, 0, Limits{bytes.size(), 1, 31});

    bytes.clear(); tag(bytes, 1, true, 1, 0, 0xffffffffffffffffull);
    for (unsigned i = 0; i < 8; ++i) quad(bytes, 2*i, 2*i+1);
    r = parse(bytes, Limits{bytes.size(),1,16});
    valid_result(bytes, r, 1, 16);
    if (r.records.size() == 16) {
        CHECK(r.tags[0].registers == 16);
        for (unsigned i = 0; i < 16; ++i)
            CHECK(r.records[i].kind == Kind::nop && r.records[i].low == i);
    }

    bytes.clear(); tag(bytes, 3, true, 1, 1, 0x2);
    quad(bytes, 11, 22); quad(bytes, 33, 0xdeadull);
    r = parse(bytes);
    valid_result(bytes, r, 1, 3);
    if (r.records.size() == 3) CHECK(r.records[2].low == 33 && r.tags[0].payload_bytes == 32);

    bytes.clear(); tag(bytes, 0, true, 3, 11, 0xb, true, 2047);
    valid_result(bytes, parse(bytes, Limits{16,1,0}), 1, 0);
    fail_exact(bytes, Status::tag_budget, 0, Limits{16,0,0});
    fail_exact(bytes, Status::byte_budget, 0, Limits{0,1,0});
    fail_exact(bytes, Status::invalid_limits, 0, Limits{hard_byte_limit+1,1,0});
    fail_exact(bytes, Status::invalid_limits, 0, Limits{16,hard_tag_limit+1,0});
    fail_exact(bytes, Status::invalid_limits, 0, Limits{16,1,hard_record_limit+1});

    bytes.clear(); tag(bytes, 0, false, 3, 8, ~U64{0});
    tag(bytes, 0, true, 3, 1, ~U64{0});
    valid_result(bytes, parse(bytes, Limits{32,2,0}), 2, 0);

    bytes.clear(); tag(bytes, 1, true, 0, 1, 0xe); quad(bytes, 0x99, 0x7f);
    r = parse(bytes);
    valid_result(bytes, r, 1, 1);
    if (r.records.size() == 1) {
        CHECK(r.records[0].gs_address == 0x7f);
        CHECK(std::string_view(gs_register_name(0x7f)) == "NOP");
    }
    // Canonical policy rejects undocumented/A+D alias 0x0f and high reserved bits.
    bytes[24] = 0x0f;
    fail_exact(bytes, Status::unsupported_address, 24);
    bytes[24] = 0xff;
    fail_exact(bytes, Status::unsupported_address, 24);
    bytes[24] = 0x4c; bytes[25] = 1;
    fail_exact(bytes, Status::invalid_address_data, 24);
    CHECK(gs_register_name(0xff) == nullptr && gs_register_name(0x0b) == nullptr);
    CHECK(gs_register_name(0x0f) == nullptr && std::string_view(gs_register_name(0x54)) == "HWREG");
}
void failures_and_limits() {
    Bytes bytes;
    CHECK(parse_packet(nullptr, 0).status == Status::empty_input);
    CHECK(parse_packet(nullptr, 16).status == Status::null_input);
    CHECK(parse_packet(nullptr, 16, Limits{hard_byte_limit+1,1,0}).status == Status::invalid_limits);
    // A declared length larger than the hard cap is rejected before read.
    std::uint8_t dummy = 0;
    CHECK(parse_packet(&dummy, std::numeric_limits<std::size_t>::max()).status == Status::byte_budget);
    tag(bytes, 1, true, 0, 1, 0); quad(bytes, 0x1234, 0x5678);
    for (std::size_t n = 1; n < bytes.size(); ++n) {
        Bytes prefix(bytes.begin(), bytes.begin()+static_cast<std::ptrdiff_t>(n));
        fail_exact(prefix, n % 16 == 0 ? Status::truncated_payload : Status::partial_quadword,
                   n % 16 == 0 ? 16 : n-(n%16));
    }
    const auto one = bytes;
    quad(bytes, 0x8000, 0);
    fail_exact(bytes, Status::trailing_data, 32);
    bytes = one; bytes[1] = 0;
    fail_exact(bytes, Status::missing_eop, 32);
    bytes = one; bytes[2] = 1;
    fail_exact(bytes, Status::reserved_tag_bits, 0);

    bytes.clear(); tag(bytes, 1, true, 3, 1, 0);
    quad(bytes,0,0);
    fail_exact(bytes, Status::unsupported_format, 0);
    bytes.clear(); tag(bytes, 1, true, 0, 1, 0xb);
    quad(bytes,0,0);
    fail_exact(bytes, Status::unsupported_descriptor, 8);
    bytes.clear(); tag(bytes, 1, true, 1, 1, 0xe);
    quad(bytes,0,0);
    fail_exact(bytes, Status::unsupported_descriptor, 8);
    // Partial second tag failures must never expose first tag even if valid.
    bytes.clear(); tag(bytes, 1, false, 0, 1, 0xf); quad(bytes,0,0);
    tag(bytes, 1, true, 0, 1, 0xe); quad(bytes,0,0xbe);
    fail_exact(bytes, Status::unsupported_address, 56);
    bytes.resize(48);
    fail_exact(bytes, Status::truncated_payload, 48);

    // Full architectural NLOOP/NREG fields never overflow arithmetic,
    // but exceed the permitted output budget.
    bytes.clear(); tag(bytes, 32767, true, 0, 0, ~U64{0});
    fail_exact(bytes, Status::record_budget, 0);
    bytes.clear(); tag(bytes, 32767, true, 1, 0, ~U64{0});
    fail_exact(bytes, Status::record_budget, 0);
    bytes.clear(); tag(bytes, 32767, true, 2, 0, ~U64{0});
    fail_exact(bytes, Status::truncated_payload, 16);
    // Maximum IMAGE NLOOP is actually accepted within budget.
    bytes.resize(16u + 32767u*16u);
    auto r = parse(bytes, Limits{bytes.size(),1,32767});
    valid_result(bytes,r,1,32767);
    if (r.records.size()==32767) CHECK(r.records.back().offset == bytes.size()-16);

    // Exact hard record budget, including second half of final qword.
    bytes.clear(); tag(bytes,4096,true,1,0,~U64{0});
    bytes.resize(16u+hard_record_limit*8u);
    r = parse(bytes);
    valid_result(bytes,r,1,hard_record_limit);
    if (r.records.size()==hard_record_limit) {
        CHECK(r.records.back().offset==bytes.size()-8);
        CHECK(r.records.back().kind==Kind::nop);
    }
    bytes[1] &= 0x7fu;
    const auto second_tag=bytes.size();
    tag(bytes,1,true,1,1,0xf); quad(bytes,0,0);
    fail_exact(bytes,Status::record_budget,second_tag);

    // Exact hard byte budget: two maximal IMAGE primitives including tags;
    // NREG is disregarded for either image. One extra qword exceeds cap.
    bytes.clear(); tag(bytes,32767,false,2,0,0);
    bytes.resize(32768u*16u);
    tag(bytes,32767,true,2,0,0); bytes.resize(hard_byte_limit);
    r = parse(bytes);
    valid_result(bytes,r,2,65534);
    if (r.tags.size()==2 && r.records.size()==65534) {
        CHECK(r.tags[1].offset==32768u*16u);
        CHECK(r.records.back().offset==hard_byte_limit-16);
    }
    quad(bytes,0,0);
    fail_exact(bytes,Status::byte_budget,0);

    // 4096 zero tags at exact count and exact bytes; 4097 is rejected.
    bytes.clear();
    for (std::size_t i=0;i<hard_tag_limit;++i) tag(bytes,0,i+1==hard_tag_limit,0,0,0);
    valid_result(bytes,parse(bytes),hard_tag_limit,0);
    bytes[bytes.size()-15]=0;
    tag(bytes,0,true,0,0,0);
    fail_exact(bytes,Status::tag_budget,hard_tag_limit*16);
}
void descriptor_matrix() {
    for (unsigned mode=0;mode<2;++mode) {
        for (unsigned d=0;d<16;++d) {
            Bytes bytes;
            tag(bytes,1,true,mode,1,d);
            quad(bytes,0x123,0x54);
            const bool expected = d != 0xb && (mode==0 || d!=0xe);
            auto r=parse(bytes);
            if (!expected) {
                CHECK(r.status==Status::unsupported_descriptor);
                CHECK(r.tags.empty() && r.records.empty() && r.consumed==0);
            } else {
                valid_result(bytes,r,1,1);
                if (r.records.size()!=1) continue;
                CHECK(r.records[0].descriptor==d);
                if (d==0xf) CHECK(r.records[0].kind==Kind::nop && r.records[0].gs_address==no_address);
                else if (d==0xe) CHECK(r.records[0].kind==Kind::address_data && r.records[0].gs_address==0x54);
                else CHECK(r.records[0].gs_address==d);
            }
        }
    }
}
void deterministic_fuzz() {
    // Fixed seed, bounded spans; validate successful metadata and transactional
    // errors. No external inputs. Random bytes deliberately stress raw bounds.
    std::uint32_t state=0x4f62a41cu;
    auto next=[&]() {
        state ^= state<<13; state ^= state>>17; state ^= state<<5;
        return state;
    };
    for (unsigned i=0;i<2048;++i) {
        Bytes bytes(next()%257u);
        for (auto& v : bytes) v=static_cast<std::uint8_t>(next());
        if (bytes.size()>=16 && i%4==0) {
            // Canonical empty tag prefix produces both successful whole packets
            // and trailing-data/no-EOP cases across random lengths.
            bytes[0]=0; bytes[1]=(i&4)?0x80:0;
        }
        const auto original=bytes;
        const auto r=parse(bytes,Limits{256,16,32});
        CHECK(bytes==original);
        if (r.status==Status::ok) {
            CHECK(r.consumed==bytes.size() && !r.tags.empty() && r.tags.back().eop);
            CHECK(r.tags.size()<=16 && r.records.size()<=32);
            for (const auto& t:r.tags) {
                CHECK(t.offset<=bytes.size() && bytes.size()-t.offset>=16);
                CHECK(t.first_record<=r.records.size() && t.record_count<=r.records.size()-t.first_record);
            }
            for (const auto& rec:r.records) {
                CHECK(rec.offset<bytes.size() && bytes.size()-rec.offset>=8);
            }
        } else {
            CHECK(r.tags.empty() && r.records.empty() && r.consumed==0);
            CHECK(r.error_offset<=bytes.size());
        }
    }
}
} // namespace

int main() {
    packed_golden();
    reglist_and_image();
    edge_cases();
    failures_and_limits();
    descriptor_matrix();
    deterministic_fuzz();
    if (failures != 0) {
        std::cerr << "FAIL " << failures << "/" << checks << " synthetic GIF assertions\n";
        return 1;
    }
    std::cout << "PASS " << checks << "/" << checks << " synthetic GIF assertions (2048 deterministic malformed-span trials)\n";
    return 0;
}
