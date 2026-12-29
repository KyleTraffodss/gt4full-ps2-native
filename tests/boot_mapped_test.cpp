#include "../runtime/boot/disc.hpp"
#include <cassert>
#include <cstring>
#include <fstream>
#include <iostream>
#include <vector>

using namespace compat::boot;
using Image=std::vector<std::uint8_t>;
constexpr std::uint32_t text[]={
    0x8c020000,0,0x3c1c0024,0x279d0ff0,0xffbf0008,0x0c060000,0x8f840000,
    0xdfbf0008,0xaf820008,0x8f89000c,0xaf880010,0x27bd0010,0x03e00008,
    0xaf890014,0x3c0a001a,0x8d480000,0x00881021,0x03e00008,0x24420001};
constexpr MappedBinding binding{text,19,14,0x140000,0x180000,0x140008};

int main(int argc,char** argv){
    assert(argc==2);
    std::ifstream input(argv[1],std::ios::binary);
    const Image image((std::istreambuf_iterator<char>(input)),{});
    assert(image.size()==65536);
    constexpr unsigned elf=24*2048;
    Page data;
    Mapping map{};
    std::uint32_t entry=0;
    unsigned checks=0;
    auto accept=[&](const Image& bytes,unsigned first,unsigned constant){
        data.fill(0xcd);
        assert(!prepare_mapped(bytes.data(),bytes.size(),binding,data,entry,map));
        assert(entry==0x140008 && data[0]==first && map.writable==0x240000);
        for(unsigned i=1;i<4096;i++)assert(data[i]==0);
        assert(map.readable[0].base==0x140000 && map.readable[0].size==56);
        assert(map.readable[1].base==0x180000 && map.readable[1].size==20);
        assert(map.readable[2].base==0x1a0000 && map.readable[2].size==4);
        assert(map.readable[2].bytes[0]==constant);
        ++checks;
    };
    auto reject=[&](const Image& bytes,MappedBinding b=binding){
        data.fill(0xcd);
        const auto before=data;
        entry=0xdeadbeef;
        map={};
        map.writable=0x456000;
        assert(prepare_mapped(bytes.data(),bytes.size(),b,data,entry,map));
        assert(data==before && entry==0xdeadbeef && map.writable==0x456000);
        for(auto r:map.readable)assert(!r.base && !r.size && !r.bytes);
        ++checks;
    };
    accept(image,24,17);
    auto modified=image;
    modified[elf+10240]=91;
    modified[elf+7168]=31;
    accept(modified,91,31);
    auto flip=[&](unsigned at){
        auto copy=image;
        copy.at(elf+at)^=1;
        reject(copy);
    };
    for(unsigned pos=0;pos<180;++pos)flip(pos);
    for(unsigned i=0;i<56;i++)flip(4096+i);
    for(unsigned i=0;i<20;i++)flip(2048+i);
    for(auto pc:{0x1a0000u,0x240000u,0x140038u,0x180014u,0x180001u}){
        auto copy=image;
        auto bad=binding;
        bad.entry=pc;
        for(unsigned i=0;i<4;i++)copy[elf+24+i]=std::uint8_t(pc>>(8*i));
        reject(copy,bad);
    }
    auto bad=binding;
    bad.words=nullptr;
    reject(image,bad);
    bad=binding;
    bad.split=19;
    reject(image,bad);
    auto overlap=image;
    std::memcpy(overlap.data()+elf+156,overlap.data()+elf+124,8);
    reject(overlap);
    std::cout<<"PASS "<<checks<<" mapped disc checks\n";
}
