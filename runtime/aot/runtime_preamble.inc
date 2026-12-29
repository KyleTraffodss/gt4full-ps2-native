// Generic synthetic AOT runner — compiled into generated suite, no opcode decode.
#include <array>
#include <cstdint>
#include <iomanip>
#include <sstream>
#include <string>
#include <stdexcept>
#include <mutex>
#include <optional>
#include "boot/disc.hpp"
#include "hle/guest_bridge.hpp"
#include "graphics/gif_packet.hpp"
#include "graphics/soft_raster.hpp"
#include <cstring>
#include <utility>
namespace {
using u64=std::uint64_t; using u32=std::uint32_t;
constexpr u64 DATA=0x00200000ULL, RET=0x00300000ULL;
constexpr unsigned SIZE=4096, LIMIT=100000;
constexpr u64 sx(u64 v,unsigned bits){u64 mask=(u64(1)<<bits)-1;v&=mask;return (v&(u64(1)<<(bits-1)))?v|~mask:v;}
struct FrameIO {
  unsigned x;
  compat::raster::Result frame;
  bool complete=false;
};
struct State {
  compat::boot::Mapping mapping{};
  FrameIO* output=nullptr;
  bool inject_axis(){
    namespace hle=compat::synthetic_hle;
    hle::Request request{};
    request.service=static_cast<u32>(hle::Service::input_inject);
    request.input.sequence=1;
    request.input.x=output?static_cast<int>(output->x):12;
    return bridge_runtime && bridge_runtime->invoke(request).status==hle::Status::ok;
  }
  void harness_frame(){
    const u64 address=get(4),length=get(5);
    if(!bridge_runtime || address<DATA || length>SIZE || address-DATA>SIZE-length){
      fail("FRAME_SPAN",pc);return;
    }
    auto frame=compat::raster::render_packet(mem.data()+(address-DATA),length,
        {32,20,0,0,{16,24,40,255}},{640,4096,32,96});
    if(frame.status!=compat::raster::Status::ok){fail("FRAME_INVALID",pc);return;}
    set(2,0);set(3,frame.pixels_written);
    if(output)output->frame=std::move(frame);
  }
  std::array<u64,32> r{}; std::array<unsigned char,SIZE> mem{};
  // Pipeline-0 low64 scalar state. Zero is a synthetic fixture initializer,
  // not a claim about the initial contents of real EE hardware.
  u64 hi=0,lo=0;
  unsigned steps=0; u32 pc=0; bool faulted=false;
  std::string fault;
  // Explicit fixture-only harness. Legacy State objects do not mount or
  // construct a service Runtime. Each enabled run owns its own fresh Runtime.
  std::optional<compat::synthetic_hle::Runtime> bridge_runtime;
  u64 get(unsigned i) const { return i ? r[i] : 0; }
  void set(unsigned i,u64 v){ if(i)r[i]=v; }
  void fail(const char* msg,u32 where){faulted=true;fault=msg;pc=where;}
  bool enable_bridge(){
    namespace hle=compat::synthetic_hle;
    bridge_runtime.emplace();
    const std::uint8_t bytes[]={0x41,0x4f,0x54,0x09};
    const hle::BlobSpec blob={"fixture.bin",bytes,sizeof bytes};
    if(bridge_runtime->mount(&blob,1)!=hle::Status::ok){
      fail("HARNESS_MOUNT_FAILED",0x00100000u);return false;
    }
    return true;
  }
  void harness_hle(){
    namespace hle=compat::synthetic_hle;
    if(!bridge_runtime){fail("HARNESS_NOT_ENABLED",pc);return;}
    const auto result=hle::invoke_guest(*bridge_runtime,{mem.data(),mem.size(),DATA},get(4),get(5));
    set(2,static_cast<u32>(result.code));
    set(3,static_cast<u32>(result.service_status));
  }
  void harness_gif(){
    if(!bridge_runtime){fail("HARNESS_NOT_ENABLED",pc);return;}
    // A byte span has no scalar alignment requirement. Subtraction and size
    // checks precede pointer formation (including unsigned 64-bit wrap).
    // An empty span at the mapped endpoint is legal and the parser returns
    // its own empty_input status; an unmapped span never reaches the parser.
    const u64 address=get(4),length=get(5);
    if(address<DATA||length>SIZE||address-DATA>SIZE-length){
      set(2,0x100u);set(3,0);return;
    }
    const auto result=compat::gif::parse_packet(mem.data()+static_cast<std::size_t>(address-DATA),
                                                static_cast<std::size_t>(length));
    set(2,static_cast<u32>(result.status));
    set(3,result.status==compat::gif::Status::ok?result.records.size():0u);
  }
  // EE word products consume the low 32 bits. The unsigned modular
  // product of sign-extended operands equals the signed 64-bit bit
  // pattern; it cannot trigger host signed overflow. Both result words,
  // including MULTU, are sign-extended. GPR rd gets LO (r0 discards it).
  void multiply_word(unsigned dest,u64 lhs,u64 rhs,bool sign) {
    const u64 x=sign?sx(lhs,32):u64(u32(lhs));
    const u64 y=sign?sx(rhs,32):u64(u32(rhs));
    const u64 product=x*y;
    hi=sx(product>>32,32);
    lo=sx(product,32);
    set(dest,lo);
  }
  // Raw DIV/DIVU pipeline-0 behavior as observed in public EE hardware
  // tests; no host division by zero or overflowing signed division.
  // Quotient truncates towards zero; signed remainder follows dividend.
  // Use unsigned magnitudes to handle negative values, including INT_MIN,
  // without signed conversions or implementation-defined host behavior.
  void divide_word(u64 lhs,u64 rhs,bool sign) {
    const u32 x=u32(lhs), y=u32(rhs);
    const bool nx=sign&&(x&0x80000000u), ny=sign&&(y&0x80000000u);
    u32 quotient,remainder;
    if(y==0) {
      quotient=nx?1u:0xffffffffu;
      remainder=x;
    } else if(sign&&x==0x80000000u&&y==0xffffffffu) {
      quotient=0x80000000u;
      remainder=0;
    } else {
      const u32 mx=nx?u32(0)-x:x, my=ny?u32(0)-y:y;
      quotient=mx/my;
      remainder=mx%my;
      if(nx!=ny) quotient=u32(0)-quotient;
      if(nx) remainder=u32(0)-remainder;
    }
    hi=sx(remainder,32);
    lo=sx(quotient,32);
  }
  // Evaluate in unsigned modular bit patterns to avoid host signed overflow.
  // Word operations inspect the low 32 bits and sign-extend a successful result.
  // No architectural destination is written until the overflow test has passed;
  // even a discarded result (destination r0) can fail.
  bool signed_arith(unsigned dest,u64 lhs,u64 rhs,bool word,bool subtract) {
    const u64 mask=word?0xffffffffULL:~u64(0);
    const u64 sign=word?0x80000000ULL:0x8000000000000000ULL;
    lhs&=mask;rhs&=mask;
    const u64 result=(subtract?lhs-rhs:lhs+rhs)&mask;
    const bool left_negative=(lhs&sign)!=0;
    const bool right_negative=(rhs&sign)!=0;
    const bool result_negative=(result&sign)!=0;
    const bool overflow_possible=subtract?(left_negative!=right_negative):(left_negative==right_negative);
    if(overflow_possible&&left_negative!=result_negative){fail("OVERFLOW",pc);return false;}
    set(dest,result_negative?(result|~mask):result);
    return true;
  }
  bool tick(u32 where){if(++steps>LIMIT){fail("STEP_LIMIT",where);return false;}pc=where;return true;}
  // Only the supported scalar byte/halfword/word/doubleword widths are
  // valid. Validate width before subtraction, alignment masks or shifts.
  // Check the entire extent before either load data or store mutates state.
  bool valid(u64 addr,unsigned n){
    if(n!=1&&n!=2&&n!=4&&n!=8){fail("INVALID_ACCESS_WIDTH",pc);return false;}
    if(addr&(n-1)){fail("ALIGNMENT",pc);return false;}
    if(!mapping.writable){
      if(addr<DATA||addr-DATA>SIZE-n){fail("MAPPING",pc);return false;}
      return true;
    }
    const auto base=writable_base();
    if(addr>=base && addr-base<=SIZE-n)return true;
    if(readable(addr,n))return true;
    fail("MAPPING",pc);return false;
  }
  u64 writable_base() const {return mapping.writable?mapping.writable:DATA;}
  const unsigned char* readable(u64 addr,unsigned n) const {
    for(const auto& span:mapping.readable)
      if(n<=span.size && addr>=span.base && addr-span.base<=span.size-n)
        return span.bytes+(addr-span.base);
    return nullptr;
  }
  u64 load(u64 addr,unsigned n){
    if(!valid(addr,n))return 0;
    const auto* bytes=readable(addr,n);
    if(!bytes)bytes=mem.data()+(addr-writable_base());
    u64 v=0;
    for(unsigned i=0;i<n;i++)v|=u64(bytes[i])<<(i*8);
    return v;
  }
  void store(u64 addr,unsigned n,u64 v){
    if(!valid(addr,n))return;
    if(readable(addr,n)){fail("WRITE_PROTECTED",pc);return;}
    const auto offset=addr-writable_base();
    for(unsigned i=0;i<n;i++)mem[offset+i]=static_cast<unsigned char>(v>>(i*8));
  }
};
constexpr u32 sar32(u32 x,unsigned n){return n==0?x:((x>>n)|((x&0x80000000u)?(~u32(0)<<(32-n)):0));}
// Translated constant/variable counts are always 0..63. Handle zero before
// assembling the sign fill, avoiding a shift by the type width.
constexpr u64 sar64(u64 x,unsigned n){
  if(n==0)return x;
  const u64 fill=(x&0x8000000000000000ULL)?(~u64(0)<<(64-n)):0;
  return (x>>n)|fill;
}
constexpr bool slt(u64 a,u64 b){return (a^0x8000000000000000ULL)<(b^0x8000000000000000ULL);}
std::string hex64(u64 v,unsigned width){std::ostringstream o;o<<std::hex<<std::setw(width)<<std::setfill('0')<<v;return o.str();}
std::string record(const char* id,State const&s,const char* status,const char* diag=nullptr){
  if(s.output){
    s.output->complete=!s.faulted && !diag && std::strcmp(status,"ok")==0 &&
                        s.output->frame.pixels.size()==640;
    return {};
  }
  std::ostringstream o;o<<"{\"id\":\""<<id<<"\",\"status\":\""<<status<<"\",\"regs\":[";
  for(unsigned i=0;i<32;i++){if(i)o<<',';o<<'\"'<<hex64(s.get(i),16)<<'\"';}
  o<<"],\"memory_hex\":\"";for(auto b:s.mem)o<<hex64(b,2);o<<"\",\"fault_pc\":";
  if(s.faulted||diag)o<<s.pc;else o<<"null";
  o<<",\"fault\":";if(s.faulted||diag)o<<'\"'<<(diag?diag:s.fault.c_str())<<'\"';else o<<"null";
  o<<",\"steps\":"<<s.steps<<'}';return o.str();
}
