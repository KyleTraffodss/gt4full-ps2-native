// Generic synthetic AOT runner — compiled into generated suite, no opcode decode.
#include <array>
#include <cstdint>
#include <iomanip>
#include <sstream>
#include <string>
#include <stdexcept>
#include <mutex>
namespace {
using u64=std::uint64_t; using u32=std::uint32_t;
constexpr u64 DATA=0x00200000ULL, RET=0x00300000ULL;
constexpr unsigned SIZE=4096, LIMIT=100000;
struct State {
  std::array<u64,32> r{}; std::array<unsigned char,SIZE> mem{};
  unsigned steps=0; u32 pc=0; bool faulted=false;
  std::string fault;
  u64 get(unsigned i) const { return i ? r[i] : 0; }
  void set(unsigned i,u64 v){ if(i)r[i]=v; }
  void fail(const char* msg,u32 where){faulted=true;fault=msg;pc=where;}
  bool tick(u32 where){if(++steps>LIMIT){fail("STEP_LIMIT",where);return false;}pc=where;return true;}
  bool valid(u64 addr,unsigned n){if(addr&(n-1)){fail("ALIGNMENT",pc);return false;}if(addr<DATA||addr-DATA>SIZE-n){fail("MAPPING",pc);return false;}return true;}
  u64 load(u64 addr,unsigned n){if(!valid(addr,n))return 0;u64 v=0;for(unsigned i=0;i<n;i++)v|=u64(mem[addr-DATA+i])<<(i*8);return v;}
  void store(u64 addr,unsigned n,u64 v){if(!valid(addr,n))return;for(unsigned i=0;i<n;i++)mem[addr-DATA+i]=static_cast<unsigned char>(v>>(i*8));}
};
constexpr u64 sx(u64 v,unsigned bits){u64 mask=(u64(1)<<bits)-1;v&=mask;return (v&(u64(1)<<(bits-1)))?v|~mask:v;}
constexpr u32 sar32(u32 x,unsigned n){return n==0?x:((x>>n)|((x&0x80000000u)?(~u32(0)<<(32-n)):0));}
constexpr bool slt(u64 a,u64 b){return (a^0x8000000000000000ULL)<(b^0x8000000000000000ULL);}
std::string hex64(u64 v,unsigned width){std::ostringstream o;o<<std::hex<<std::setw(width)<<std::setfill('0')<<v;return o.str();}
std::string record(const char* id,State const&s,const char* status,const char* diag=nullptr){
  std::ostringstream o;o<<"{\"id\":\""<<id<<"\",\"status\":\""<<status<<"\",\"regs\":[";
  for(unsigned i=0;i<32;i++){if(i)o<<',';o<<'\"'<<hex64(s.get(i),16)<<'\"';}
  o<<"],\"memory_hex\":\"";for(auto b:s.mem)o<<hex64(b,2);o<<"\",\"fault_pc\":";
  if(s.faulted||diag)o<<s.pc;else o<<"null";
  o<<",\"fault\":";if(s.faulted||diag)o<<'\"'<<(diag?diag:s.fault.c_str())<<'\"';else o<<"null";
  o<<",\"steps\":"<<s.steps<<'}';return o.str();
}
