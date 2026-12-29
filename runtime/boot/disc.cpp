#include "disc.hpp"
#include <cstring>
#include <string_view>

namespace compat::boot {
namespace {
using Byte = std::uint8_t;
using Word = std::uint32_t;
constexpr std::size_t sector=2048;
Word le(const Byte* p) {
    return Word(p[0]) | Word(p[1])<<8 | Word(p[2])<<16 | Word(p[3])<<24;
}
bool dual(const Byte* p, Word value, unsigned width=4) {
    for(unsigned i=0;i<width;i++)
        if(p[i]!=Byte(value>>(8*i)) || p[2*width-1-i]!=p[i]) return false;
    return true;
}
struct File {
    Word block=0, bytes=0;
    std::string_view name;
};
bool record(const Byte* p,std::size_t available,Byte flags,File& out) {
    if(available<34 || p[0]<34 || p[0]>available || p[32]==0 ||
       p[0]!=33+p[32]+(p[32]%2==0) || p[1] || p[25]!=flags ||
       p[26] || p[27] || !dual(p+28,1,2)) return false;
    out={le(p+2),le(p+10),{reinterpret_cast<const char*>(p+33),p[32]}};
    return dual(p+2,out.block) && dual(p+10,out.bytes) &&
           out.block>=18 && out.block<32 && out.bytes && out.bytes<=(32-out.block)*sector;
}
bool valid_name(std::string_view name) {
    if(name.size()<3 || name.size()>32 || name.substr(name.size()-2)!=";1")return false;
    name.remove_suffix(2);
    if(name=="." || name=="..")return false;
    for(char c:name)if(!(c>='A'&&c<='Z') && !(c>='0'&&c<='9') && c!='_' && c!='.')return false;
    return true;
}
const File* lookup(const File* files,unsigned count,std::string_view name) {
    for(unsigned i=0;i<count;i++)if(files[i].name==name)return files+i;
    return nullptr;
}
} // namespace

const char* prepare(const Byte* disc,std::size_t size,Binding binding,Page& data,Word& entry) noexcept {
    // Authored single-volume subset only. All extents fit in the 32-sector image.
    if(!disc || size!=32*sector)return "DISC_SIZE";
    const auto* pvd=disc+16*sector;
    if(std::memcmp(pvd,"\001CD001\001",7) || std::memcmp(pvd+sector,"\377CD001\001",7) ||
       !dual(pvd+80,32) || !dual(pvd+120,1,2) || !dual(pvd+124,1,2) ||
       !dual(pvd+128,sector,2))return "DISC_VOLUME";
    File root{};
    if(!record(pvd+156,34,2,root) || root.name!=std::string_view("\0",1) ||
       root.bytes!=sector)return "DISC_ROOT";
    const auto* dir=disc+root.block*sector;
    std::size_t off=0;
    for(Byte dot=0;dot<2;dot++) {
        File self{};
        if(!record(dir+off,sector-off,2,self) || self.block!=root.block ||
           self.bytes!=sector || self.name.size()!=1 || self.name[0]!=dot)return "DISC_DOT";
        off+=dir[off];
    }
    std::array<bool,32> used{};
    used[root.block]=true;
    File files[16]{};
    unsigned count=0;
    while(off<sector && dir[off]) {
        File f{};
        if(count==16 || !record(dir+off,sector-off,0,f) || !valid_name(f.name) ||
           lookup(files,count,f.name))return "DISC_DIRECTORY";
        for(unsigned i=0;i<(f.bytes+sector-1)/sector;i++) {
            if(used[f.block+i])return "DISC_OVERLAP";
            used[f.block+i]=true;
        }
        files[count++]=f;
        off+=dir[off];
    }
    for(;off<sector;off++)if(dir[off])return "DISC_PADDING";
    const File* cnf=lookup(files,count,"SYSTEM.CNF;1");
    if(!cnf || cnf->bytes>sector)return "DISC_CONFIG";
    std::string_view path(reinterpret_cast<const char*>(disc+sector*cnf->block),cnf->bytes);
    constexpr std::string_view prefix="BOOT2 = cdrom0:\\";
    if(path.size()<=prefix.size()+2 || path.substr(0,prefix.size())!=prefix ||
       path.substr(path.size()-2)!="\r\n")return "DISC_CONFIG";
    path.remove_prefix(prefix.size());
    path.remove_suffix(2);
    const File* file=lookup(files,count,path);
    if(!valid_name(path) || !file || file==cnf)return "DISC_TARGET";
    if(file->bytes<8193 || file->bytes>9216)return "BOOT_LENGTH";
    const Byte* elf=disc+file->block*sector;
    constexpr Byte ident[16]={127,'E','L','F',1,1,1};
    if(std::memcmp(elf,ident,16) || le(elf+16)!=0x00080002u || le(elf+20)!=1 ||
       le(elf+28)!=52 || le(elf+32) || le(elf+36) || le(elf+40)!=0x00200034u ||
       le(elf+44)!=2 || le(elf+48))return "BOOT_HEADER";
    const Word pc=le(elf+24);
    const Byte* rx=elf+52;
    const Byte* rw=rx+32;
    if(!binding.words || binding.count<3 || binding.count>256 ||
       binding.base!=0x120000u || le(rx)!=1 || le(rx+4)!=4096 ||
       le(rx+8)!=binding.base || le(rx+12)!=binding.base ||
       le(rx+16)!=binding.count*4 || le(rx+20)!=le(rx+16) ||
       le(rx+24)!=5 || le(rx+28)!=4096)return "BOOT_RX";
    if(pc!=binding.entry || (pc&3u) || pc<binding.base ||
       pc-binding.base>=binding.count*4)return "BOOT_ENTRY";
    if(le(rw)!=1 || le(rw+4)!=8192 || le(rw+8)!=0x200000u || le(rw+12)!=le(rw+8) ||
       le(rw+16)!=file->bytes-8192 || le(rw+20)!=data.size() ||
       le(rw+24)!=6 || le(rw+28)!=4096)return "BOOT_RW";
    for(std::size_t i=0;i<binding.count;i++)
        if(le(elf+4096+4*i)!=binding.words[i])return "BOOT_TEXT_MISMATCH";
    // Bind only to statically compiled text. No guest code is executed from the disc.
    data.fill(0);
    std::memcpy(data.data(),elf+8192,le(rw+16));
    entry=pc;
    return nullptr;
}
} // namespace compat::boot
