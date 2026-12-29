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

static const char* locate(const Byte* disc,std::size_t size,const Byte*& elf,Word& length) noexcept {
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
    elf=disc+file->block*sector;
    length=file->bytes;
    return nullptr;
}

const char* prepare(const Byte* disc,std::size_t size,Binding binding,Page& data,Word& entry) noexcept {
    const Byte* elf;
    Word length;
    if(auto err=locate(disc,size,elf,length))return err;
    if(length<8193 || length>9216)return "BOOT_LENGTH";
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
       le(rw+16)!=length-8192 || le(rw+20)!=data.size() ||
       le(rw+24)!=6 || le(rw+28)!=4096)return "BOOT_RW";
    for(std::size_t i=0;i<binding.count;i++)
        if(le(elf+4096+4*i)!=binding.words[i])return "BOOT_TEXT_MISMATCH";
    // Bind only to statically compiled text. No guest code is executed from the disc.
    data.fill(0);
    std::memcpy(data.data(),elf+8192,le(rw+16));
    entry=pc;
    return nullptr;
}

const char* prepare_mapped(const Byte* disc,std::size_t size,MappedBinding binding,
                           Page& data,Word& entry,Mapping& mapping) noexcept {
    const Byte* elf;
    Word length;
    if(auto err=locate(disc,size,elf,length))return err;
    if(length<10241 || length>11264)return "BOOT_LENGTH";
    constexpr Byte ident[16]={127,'E','L','F',1,1,1};
    if(std::memcmp(elf,ident,16) || le(elf+16)!=0x00080002u || le(elf+20)!=1 ||
       le(elf+28)!=52 || le(elf+32) || le(elf+36) || le(elf+40)!=0x00200034u ||
       le(elf+44)!=4 || le(elf+48))return "BOOT_HEADER";
    if(!binding.words || binding.count>256 || !binding.split ||
       binding.split>=binding.count)return "BOOT_BINDING";
    const Word pc=le(elf+24);
    Mapping next{};
    Word previous=0;
    bool executable=false;
    // Strictly ascending page bases and sizes <= one page exclude aliases.
    // Each file slot can occur only once, regardless of virtual ordering.
    for(unsigned i=0;i<4;++i){
        const Byte* ph=elf+52+i*32;
        const Word off=le(ph+4),base=le(ph+8),bytes=le(ph+16),flags=le(ph+24);
        if(le(ph)!=1 || base!=le(ph+12) || base<=previous || base<0x100000 ||
           base>=0x2000000 || base==0x300000 || (base&4095) || le(ph+28)!=1024 ||
           !bytes || bytes>1024 || off>length-bytes)return "BOOT_SEGMENT";
        previous=base;
        if(off==10240){
            if(next.writable || flags!=6 || le(ph+20)!=data.size() ||
               bytes!=length-off)return "BOOT_RW";
            next.writable=base;
            continue;
        }
        unsigned slot;
        switch(off){
            case 4096: slot=0; break;
            case 2048: slot=1; break;
            case 7168: slot=2; break;
            default: return "BOOT_OFFSET";
        }
        if(next.readable[slot].bytes || le(ph+20)!=bytes ||
           flags!=(slot==2?4u:5u))return "BOOT_PERMISSIONS";
        next.readable[slot]={base,bytes,elf+off};
        if(slot==2)continue;
        const auto start=slot?binding.split:0;
        const auto end=slot?binding.count:binding.split;
        if(base!=(slot?binding.second:binding.first) || bytes!=(end-start)*4)return "BOOT_RX";
        for(auto j=start;j<end;++j)
            if(le(elf+off+(j-start)*4)!=binding.words[j])return "BOOT_TEXT_MISMATCH";
        if(pc>=base && pc-base<bytes)executable=true;
    }
    if(!executable || pc!=binding.entry || (pc&3))return "BOOT_ENTRY";
    data.fill(0);
    std::memcpy(data.data(),elf+10240,length-10240);
    entry=pc;
    mapping=next;
    return nullptr;
}
} // namespace compat::boot
