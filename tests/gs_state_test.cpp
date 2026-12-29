#include "../runtime/graphics/gs_state.hpp"

#include <array>
#include <cstdint>
#include <iostream>
#include <limits>
#include <tuple>
#include <utility>
#include <vector>

namespace gfx = compat::gs;
namespace gif = compat::gif;
using U64 = std::uint64_t;
using Bytes = std::vector<std::uint8_t>;

namespace {
unsigned checks = 0, failures = 0;
void check(bool passed, const char* expression, int line) {
    ++checks;
    if (!passed) {
        ++failures;
        std::cerr << "FAIL line=" << line << " " << expression << '\n';
    }
}
#define CHECK(expr) check(static_cast<bool>(expr), #expr, __LINE__)

void half(Bytes& b, U64 word) {
    for (unsigned n = 0; n < 8; ++n) {
        b.push_back(static_cast<std::uint8_t>(word));
        word >>= 8u;
    }
}
void quad(Bytes& b, U64 low, U64 high) { half(b, low); half(b, high); }
void header(Bytes& b, unsigned loops, bool eop, unsigned format, unsigned nreg,
            U64 descriptors, bool pre = false, unsigned prim = 0) {
    quad(b, U64{loops} + (eop ? 0x8000u : 0u)
            + (pre ? 0x400000000000ull : 0ull) + U64{prim} * 0x800000000000ull
            + U64{format} * 0x0400000000000000ull + U64{nreg} * 0x1000000000000000ull,
         descriptors);
}
using Write = std::pair<U64, U64>;
Bytes address_packet(const std::vector<Write>& writes, bool eop = true,
                     bool pre = false, unsigned prim = 0) {
    Bytes b;
    header(b, static_cast<unsigned>(writes.size()), eop, 0, 1, 0xe, pre, prim);
    for (const auto& w : writes) quad(b, w.second, w.first);
    return b;
}
void append(Bytes& dst, const Bytes& src) { dst.insert(dst.end(), src.begin(), src.end()); }

bool same_packet(const gif::Result& a, const gif::Result& b) {
    if (a.status != b.status || a.error_offset != b.error_offset
        || a.consumed != b.consumed || a.tags.size() != b.tags.size()
        || a.records.size() != b.records.size()) return false;
    auto tag_key = [](const gif::Tag& t) {
        return std::tie(t.offset, t.payload_bytes, t.first_record, t.record_count,
                        t.raw_low, t.raw_high, t.loops, t.eop, t.format,
                        t.registers, t.prim_requested, t.prim);
    };
    auto record_key = [](const gif::Record& r) {
        return std::tie(r.kind, r.offset, r.descriptor, r.gs_address, r.low, r.high);
    };
    for (std::size_t i = 0; i < a.tags.size(); ++i)
        if (tag_key(a.tags[i]) != tag_key(b.tags[i])) return false;
    for (std::size_t i = 0; i < a.records.size(); ++i)
        if (record_key(a.records[i]) != record_key(b.records[i])) return false;
    return true;
}

gif::Result parsed(const Bytes& bytes) {
    auto before = bytes;
    auto r = gif::parse_packet(bytes.data(), bytes.size());
    CHECK(r.status == gif::Status::ok && r.consumed == bytes.size());
    CHECK(bytes == before);
    return r;
}
gfx::Result success(const Bytes& bytes, std::size_t vertices, std::size_t primitives,
                    gfx::Limits limits = {}) {
    const auto input = parsed(bytes);
    const auto before = input;
    const auto out = gfx::assemble(input, limits);
    CHECK(out.status == gfx::Status::ok && out.error_offset == 0);
    CHECK(out.vertex_count == vertices && out.primitives.size() == primitives);
    CHECK(same_packet(input, before));
    return out;
}
void expect_error(const gif::Result& packet, gfx::Status expected, std::size_t at,
                  gfx::Limits limits = {}) {
    const auto before = packet;
    const auto out = gfx::assemble(packet, limits);
    CHECK(out.status == expected);
    CHECK(out.error_offset == at);
    CHECK(out.primitives.empty() && out.vertex_count == 0);
    CHECK(!out.latches.prim_written && !out.latches.rgbaq_written
          && out.latches.prim_raw == 0 && out.latches.rgbaq_raw == 0);
    CHECK(same_packet(packet, before));
}
void error(const Bytes& b, gfx::Status status, std::size_t at, gfx::Limits limits = {}) {
    expect_error(parsed(b), status, at, limits);
}

constexpr U64 C1 = 0x3f80000080402010ull;
constexpr U64 C2 = 0x7fc01234feab3412ull; // Q payload preserved without FP canonicalizing.
constexpr U64 C3 = 0xffffffff0102ff00ull;
constexpr U64 V1 = 0xfedcba9865430123ull;
constexpr U64 V2 = 0x12345678ffff0000ull;
constexpr U64 V3 = 0xffffffff0000ffffull;

void vertex_golden(const gfx::Vertex& v, U64 xyz, U64 rgbaq,
                   unsigned x, unsigned y, U64 z,
                   unsigned r, unsigned g, unsigned b, unsigned a, U64 q) {
    CHECK(v.xyz_raw == xyz && v.rgbaq_raw == rgbaq);
    CHECK(v.x == x && v.y == y && v.z == z);
    CHECK(v.r == r && v.g == g && v.b == b && v.a == a && v.q_bits == q);
}
void v1c1(const gfx::Vertex& v) {
    vertex_golden(v,V1,C1,0x0123,0x6543,0xfedcba98u,0x10,0x20,0x40,0x80,0x3f800000u);
}
void v2c2(const gfx::Vertex& v) {
    vertex_golden(v,V2,C2,0,0xffff,0x12345678u,0x12,0x34,0xab,0xfe,0x7fc01234u);
}
void v3c3(const gfx::Vertex& v) {
    vertex_golden(v,V3,C3,0xffff,0,0xffffffffu,0,0xff,2,1,0xffffffffu);
}

void basic_lists() {
    // Exact authored triangle, then an explicit line-mode change and point.
    const auto b = address_packet({
        {0,11},{1,C1},{5,V1},{1,C2},{5,V2},{1,C3},{5,V3},
        {0,1},{5,V3},{5,V1},{0x7f,0xfedcba9876543210ull},
        {0,0},{1,C2},{5,V2}
    });
    const auto r = success(b, 6, 3);
    if (r.primitives.size() != 3) return;
    const auto& tri = r.primitives[0];
    CHECK(tri.topology == gfx::Topology::triangle && tri.count == 3
          && tri.prim_raw == 11 && tri.gouraud);
    v1c1(tri.vertices[0]); v2c2(tri.vertices[1]); v3c3(tri.vertices[2]);
    const auto& ln = r.primitives[1];
    CHECK(ln.topology == gfx::Topology::line && ln.count == 2 && !ln.gouraud && ln.prim_raw == 1);
    v3c3(ln.vertices[0]);
    CHECK(ln.vertices[1].xyz_raw == V1 && ln.vertices[1].rgbaq_raw == C3);
    CHECK(ln.vertices[2].xyz_raw == 0 && ln.vertices[2].rgbaq_raw == 0);
    const auto& pt = r.primitives[2];
    CHECK(pt.topology == gfx::Topology::point && pt.count == 1 && pt.prim_raw == 0);
    v2c2(pt.vertices[0]);
    CHECK(pt.vertices[1].xyz_raw == 0 && pt.vertices[1].rgbaq_raw == 0);
    CHECK(r.latches.prim_written && r.latches.rgbaq_written
          && r.latches.prim_raw == 0 && r.latches.rgbaq_raw == C2);

    const auto repeated = success(address_packet({{0,3},{1,C1},{5,V1},{5,V2},{5,V3},
                                                  {5,V3},{5,V2},{5,V1}}), 6, 2);
    if (repeated.primitives.size() == 2) {
        CHECK(repeated.primitives[0].vertices[0].xyz_raw == V1
              && repeated.primitives[0].vertices[2].xyz_raw == V3);
        CHECK(repeated.primitives[1].vertices[0].xyz_raw == V3
              && repeated.primitives[1].vertices[2].xyz_raw == V1);
    }
}

void mixed_encodings() {
    // PRE applies before A+D, then vertex latch survives into two REGLIST tags.
    // One record in first REGLIST occupies one half-qword; arbitrary padding
    // must not be interpreted as a record.
    auto b = address_packet({{1,C1},{5,V1}}, false, true, 11);
    header(b, 1, false, 1, 1, 1);
    quad(b, C2, 0xfeedfacefeedfaceull);
    header(b, 1, true, 1, 4, 0x5f15ull);
    half(b, V2); half(b, C3); half(b, 0xabcdeffedcba1234ull); half(b, V3);
    const auto r = success(b, 3, 1);
    if (r.primitives.size() == 1) {
        CHECK(r.primitives[0].prim_raw == 11 && r.primitives[0].gouraud);
        v1c1(r.primitives[0].vertices[0]);
        v2c2(r.primitives[0].vertices[1]);
        v3c3(r.primitives[0].vertices[2]);
    }

    // Direct REGLIST PRIM allowed; raw inactive descriptor nibbles ignored.
    Bytes rb;
    header(rb, 1, true, 1, 3, 0xba98765432100510ull);
    half(rb, 0); half(rb, C1); half(rb, V1); half(rb, 0xfedcba9876543210ull);
    const auto point = success(rb, 1, 1);
    if (point.primitives.size() == 1) v1c1(point.primitives[0].vertices[0]);

    auto tail = address_packet({{0,0},{1,C1},{5,V1}}, false);
    // NLOOP=0 intentionally ignores all raw fields except EOP.
    quad(tail, 0xffffffffffff8000ull, 0xabcdef1234567890ull);
    const auto final = success(tail, 1, 1);
    CHECK(final.latches.rgbaq_raw == C1);
    Bytes nop;
    header(nop, 2, true, 0, 1, 0xf);
    quad(nop, ~U64{0}, ~U64{0}); quad(nop, 0, 0);
    const auto empty = success(nop, 0, 0);
    CHECK(!empty.latches.prim_written && !empty.latches.rgbaq_written);


    // Effective NREG=16: descriptor 0..2 = PRIM, RGBAQ, XYZ2,
    // remaining thirteen slots are NOPs (REGLIST 16 exact 64-bit halves).
    Bytes full_registers;
    header(full_registers,1,true,1,0,0xfffffffffffff510ull);
    half(full_registers,0); half(full_registers,C1); half(full_registers,V1);
    for(unsigned i=3;i<16;++i) half(full_registers,~U64{0});
    const auto full=success(full_registers,1,1);
    if(full.primitives.size()==1) v1c1(full.primitives[0].vertices[0]);

    // A zero-loop tag in the middle preserves a partial list across tags.
    Bytes middle = address_packet({{0,1},{1,C1},{5,V1}},false);
    quad(middle,0xffffffffffff0000ull,~U64{0});
    append(middle,address_packet({{5,V2}}));
    const auto line=success(middle,2,1);
    if(line.primitives.size()==1) {
        v1c1(line.primitives[0].vertices[0]);
        CHECK(line.primitives[0].vertices[1].xyz_raw==V2
              && line.primitives[0].vertices[1].rgbaq_raw==C1);
    }

    // Attribute writes alone are valid, but they don't leak into a later call.
    const auto latch = success(address_packet({{1,C1},{0,0}}), 0, 0);
    CHECK(latch.latches.prim_written && latch.latches.rgbaq_written);
    error(address_packet({{5,V1}}), gfx::Status::missing_prim, 16);
}

void malformed_or_unsupported() {
    const auto input_error = gif::parse_packet(nullptr, 0);
    expect_error(input_error, gfx::Status::input_rejected, 0);
    for (unsigned topology : {2u, 4u, 5u, 6u, 7u})
        error(address_packet({{0,topology}}), gfx::Status::unsupported_primitive, 16);
    for (unsigned bit = 4; bit <= 10; ++bit)
        error(address_packet({{0,3u | (1u << bit)}}), gfx::Status::unsupported_prim_flags, 16);
    for (U64 value : {0x800ull, 0x100000000ull, ~0ull})
        error(address_packet({{0,value}}), gfx::Status::invalid_prim_bits, 16);
    error(address_packet({{1,C1},{5,V1}}), gfx::Status::missing_prim, 32);
    error(address_packet({{0,0},{5,V1}}), gfx::Status::missing_rgbaq, 32);
    error(address_packet({{0,3},{1,C1},{5,V1}}), gfx::Status::incomplete_primitive, 64);
    error(address_packet({{0,3},{1,C1},{5,V1},{0,3}}), gfx::Status::incomplete_primitive, 64);
    auto split = address_packet({{0,1},{1,C1},{5,V1}},false);
    append(split,address_packet({{5,V2}},true,true,1));
    error(split,gfx::Status::incomplete_primitive,64);
    // Later errors must discard an already assembled point.
    for (unsigned addr : {0x02u,0x04u,0x0du,0x1au,0x50u,0x61u})
        error(address_packet({{0,0},{1,C1},{5,V1},{addr,0}}),
              gfx::Status::unsupported_register,64);
    Bytes direct;
    header(direct,1,true,0,1,0);
    quad(direct,0,0);
    error(direct,gfx::Status::unsupported_encoding,16);
    Bytes image;
    header(image,1,true,2,0,0);
    quad(image,0,0);
    error(image,gfx::Status::unsupported_encoding,0);
    Bytes unsupported_reglist;
    header(unsupported_reglist,1,true,1,1,2);
    quad(unsupported_reglist,0,0);
    error(unsupported_reglist,gfx::Status::unsupported_register,16);
    Bytes pre_bad = address_packet({{1,C1}},true,true,4);
    error(pre_bad,gfx::Status::unsupported_primitive,0);
}

void forged_metadata() {
    const auto valid = parsed(address_packet({{0,0},{1,C1},{5,V1}}));
    if (valid.tags.size() != 1 || valid.records.size() != 3) return;
    auto mutated = valid;
    mutated.tags.clear(); expect_error(mutated,gfx::Status::malformed_packet,0);
    mutated = valid; mutated.error_offset = 1; expect_error(mutated,gfx::Status::malformed_packet,0);
    mutated = valid; mutated.consumed = std::numeric_limits<std::size_t>::max(); expect_error(mutated,gfx::Status::malformed_packet,0);
    mutated = valid; mutated.consumed = 63; expect_error(mutated,gfx::Status::malformed_packet,0);
    mutated = valid; mutated.consumed = 48; expect_error(mutated,gfx::Status::malformed_packet,0);
    mutated = valid; mutated.consumed = 80; expect_error(mutated,gfx::Status::malformed_packet,64);
    mutated = valid; mutated.tags[0].offset = 1; expect_error(mutated,gfx::Status::malformed_packet,0);
    mutated = valid; mutated.tags[0].first_record = std::numeric_limits<std::size_t>::max(); expect_error(mutated,gfx::Status::malformed_packet,0);
    mutated = valid; mutated.tags[0].loops++; expect_error(mutated,gfx::Status::malformed_packet,0);
    mutated = valid; mutated.tags[0].registers = 0; expect_error(mutated,gfx::Status::malformed_packet,0);
    mutated = valid; mutated.tags[0].record_count = std::numeric_limits<std::size_t>::max(); expect_error(mutated,gfx::Status::malformed_packet,0);
    mutated = valid; mutated.tags[0].payload_bytes = std::numeric_limits<std::size_t>::max(); expect_error(mutated,gfx::Status::malformed_packet,0);
    mutated = valid; mutated.tags[0].eop = false; expect_error(mutated,gfx::Status::malformed_packet,0);
    mutated = valid; mutated.tags[0].raw_low |= U64{1} << 16u; expect_error(mutated,gfx::Status::malformed_packet,0);
    mutated = valid; mutated.tags[0].format = gif::Format::image; expect_error(mutated,gfx::Status::malformed_packet,0);
    mutated = valid; mutated.tags[0].prim_requested = true; expect_error(mutated,gfx::Status::malformed_packet,0);
    mutated = valid; mutated.tags[0].prim = 1; expect_error(mutated,gfx::Status::malformed_packet,0);
    mutated = valid; mutated.records.pop_back(); expect_error(mutated,gfx::Status::malformed_packet,0);
    mutated = valid; mutated.records.push_back(mutated.records[0]); expect_error(mutated,gfx::Status::malformed_packet,64);
    mutated = valid; mutated.records[2].offset = std::numeric_limits<std::size_t>::max(); expect_error(mutated,gfx::Status::invalid_record,48);
    mutated = valid; mutated.records[2].kind = gif::Kind::reglist_register; expect_error(mutated,gfx::Status::invalid_record,48);
    mutated = valid; mutated.records[2].descriptor = 0xf; expect_error(mutated,gfx::Status::invalid_record,48);
    mutated = valid; mutated.records[2].high = 256; expect_error(mutated,gfx::Status::invalid_record,48);
    mutated = valid; mutated.records[2].gs_address = 0x01; expect_error(mutated,gfx::Status::invalid_record,48);
    mutated = valid; mutated.records[2].gs_address = 0x55; mutated.records[2].high=0x55; expect_error(mutated,gfx::Status::invalid_record,48);
    Bytes reglist;
    header(reglist,1,true,1,3,0x510);
    half(reglist,0); half(reglist,C1); half(reglist,V1); half(reglist,0);
    mutated = parsed(reglist);
    if (mutated.records.size()==3) {
        mutated.records[2].high = 1; expect_error(mutated,gfx::Status::invalid_record,32);
    }
    // NOP descriptor and empty-tag metadata are not allowed to forge state.
    Bytes nop;
    header(nop,1,true,0,1,0xf); quad(nop,~U64{0},~U64{0});
    mutated=parsed(nop);
    if(mutated.records.size()==1) {
        mutated.records[0].gs_address=0;
        expect_error(mutated,gfx::Status::invalid_record,16);
    }
    Bytes no_loop;
    quad(no_loop,0x8000u,0);
    mutated=parsed(no_loop);
    if(mutated.tags.size()==1) {
        mutated.tags[0].prim_requested=true;
        expect_error(mutated,gfx::Status::malformed_packet,0);
    }
    // Corrupt the second tag after a complete primitive.
    auto two = address_packet({{0,0},{1,C1},{5,V1}},false);
    append(two,address_packet({{5,V2}}));
    mutated = parsed(two);
    if(mutated.tags.size()==2) {
        mutated.tags[1].first_record = 0;
        expect_error(mutated,gfx::Status::malformed_packet,64);
    }
}
void bounds() {
    auto b = address_packet({{0,1},{1,C1},{5,V1},{5,V2}});
    gfx::Limits lim;
    lim.tags = gif::hard_tag_limit + 1; error(b,gfx::Status::invalid_limits,0,lim);
    lim={}; lim.records=gif::hard_record_limit+1; error(b,gfx::Status::invalid_limits,0,lim);
    lim={}; lim.vertices=gfx::hard_vertex_limit+1; error(b,gfx::Status::invalid_limits,0,lim);
    lim={}; lim.primitives=std::numeric_limits<std::size_t>::max(); error(b,gfx::Status::invalid_limits,0,lim);
    lim={}; lim.tags=0; error(b,gfx::Status::tag_budget,0,lim);
    lim={}; lim.records=3; error(b,gfx::Status::record_budget,0,lim);
    lim={}; lim.vertices=1; error(b,gfx::Status::vertex_budget,64,lim);
    lim={}; lim.primitives=0; error(b,gfx::Status::primitive_budget,64,lim);
    lim={1,4,2,1};
    success(b,2,1,lim);

    std::vector<Write> point{{0,0},{1,C1}};
    for (std::size_t n=0;n<gfx::hard_primitive_limit;++n) point.emplace_back(5,V1 + n);
    const auto max_point=success(address_packet(point),gfx::hard_primitive_limit,gfx::hard_primitive_limit);
    CHECK(max_point.primitives.size()==gfx::hard_primitive_limit);
    point.emplace_back(5,V3);
    error(address_packet(point),gfx::Status::primitive_budget,(point.size())*16u);
    std::vector<Write> triangles{{0,3},{1,C2}};
    for (std::size_t n=0;n<gfx::hard_vertex_limit;++n) triangles.emplace_back(5,V2+n);
    const auto max_tri=success(address_packet(triangles),gfx::hard_vertex_limit,gfx::hard_primitive_limit);
    CHECK(max_tri.primitives.size()==gfx::hard_primitive_limit);
    triangles.emplace_back(5,V3);
    error(address_packet(triangles),gfx::Status::vertex_budget,triangles.size()*16u);
}
void many_authored_lists() {
    // Deterministically reproduce a range of legal streams, with a raw-word
    // oracle independent from field-decoding implementation.
    U64 seed=0x7aba123acde45601ull;
    auto rng=[&](){seed ^= seed<<13u;seed ^= seed>>7u;seed ^= seed<<17u;return seed;};
    for(unsigned trial=0;trial<128;++trial) {
        std::vector<Write> writes;
        std::vector<std::array<U64,3>> expectation;
        std::vector<unsigned> counts;
        std::vector<U64> prims;
        std::vector<U64> colors;
        std::size_t total=0;
        for(unsigned pass=0;pass<4;++pass) {
            const auto type = std::array<unsigned,3>{0,1,3}[rng()%3u];
            const auto width = std::array<unsigned,4>{1,2,0,3}[type];
            const auto prim = type + ((rng()&1u)?8u:0u);
            writes.emplace_back(0,prim);
            prims.push_back(prim);
            counts.push_back(width);
            std::array<U64,3> raw{};
            for(unsigned k=0;k<width;++k) {
                const auto color = rng();
                const auto xyz = rng();
                writes.emplace_back(1,color); writes.emplace_back(5,xyz);
                raw[k]=xyz; colors.push_back(color);
            }
            expectation.push_back(raw); total+=width;
        }
        const auto out=success(address_packet(writes),total,4);
        if(out.primitives.size()!=4)continue;
        std::size_t color_at=0;
        for(unsigned p=0;p<4;++p) {
            const auto& prim=out.primitives[p];
            CHECK(prim.prim_raw==prims[p] && prim.count==counts[p]);
            for(unsigned k=0;k<counts[p];++k) {
                CHECK(prim.vertices[k].xyz_raw==expectation[p][k]
                      && prim.vertices[k].rgbaq_raw==colors[color_at++]);
            }
        }
    }
}
} // namespace

int main() {
    basic_lists();
    mixed_encodings();
    malformed_or_unsupported();
    forged_metadata();
    bounds();
    many_authored_lists();
    CHECK(gfx::status_name(gfx::Status::ok) == "OK");
    CHECK(gfx::status_name(gfx::Status::incomplete_primitive) == "INCOMPLETE_PRIMITIVE");
    CHECK(gfx::status_name(static_cast<gfx::Status>(255)) == "UNKNOWN_STATUS");
    std::cout << "W9 GS synthetic primitive assembly: " << checks-failures << "/" << checks
              << (failures ? " FAIL" : " PASS") << '\n';
    return failures ? 1 : 0;
}
