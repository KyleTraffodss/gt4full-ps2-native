#include "../runtime/boot/disc.hpp"
#include <algorithm>
#include <cassert>
#include <cstring>
#include <fstream>
#include <iostream>
#include <vector>
using namespace compat::boot;
using Image=std::vector<std::uint8_t>;
constexpr unsigned text[]={
    0x8c020000,0,0x3c1c0020,0x279d0ff0,0xffbf0008,0x0c04800e,0x8f840000,
    0xdfbf0008,0xaf820008,0x8f89000c,0xaf880010,0x27bd0010,0x03e00008,
    0xaf890014,0x8f880004,0x00881021,0x03e00008,0x24420001};
constexpr Binding binding{text,18,0x120000,0x120008};
int main(int argc,char** argv){
    assert(argc==2);
    std::ifstream input(argv[1],std::ios::binary);
    Image image((std::istreambuf_iterator<char>(input)),{});
    assert(image.size()==65536);
    const auto original=image;
    Page data;
    std::uint32_t entry=0;
    unsigned checks=0;
    auto accept=[&](const Image& bytes,unsigned first){
        data.fill(0xcd);
        assert(!prepare(bytes.data(),bytes.size(),binding,data,entry));
        assert(entry==0x120008 && data[0]==first && data[4]==17);
        for(unsigned i=0;i<4096;i++)if(i!=0 && i!=4)assert(data[i]==0);
        ++checks;
    };
    auto reject=[&](const Image& bytes,const char* why){
        data.fill(0xcd);entry=0xdeadbeef;
        const auto before=data;
        auto status=prepare(bytes.data(),bytes.size(),binding,data,entry);
        assert(status && std::strcmp(status,why)==0);
        assert(entry==0xdeadbeef && data==before);
        ++checks;
    };
    constexpr unsigned sector=2048, pvd=16*sector, dir=20*sector, cnf=21*sector, elf=24*sector;
    accept(image,24);
    auto other=image;
    other[elf+8192]=65;
    accept(other,65); // actual RW bytes, not a compiled register initializer
    auto flip=[&](unsigned at,const char* why){
        auto b=image;b.at(at)^=1;reject(b,why);
    };
    reject(Image(65535),"DISC_SIZE");
    reject(Image(65537),"DISC_SIZE");
    for(unsigned at:{0u,1u,6u,80u,84u,120u,124u,128u,2048u})flip(pvd+at,"DISC_VOLUME");
    flip(pvd+156,"DISC_ROOT");
    flip(dir+33,"DISC_DOT");
    flip(dir+68,"DISC_DIRECTORY");
    flip(dir+2047,"DISC_PADDING");
    flip(cnf,"DISC_CONFIG");
    flip(cnf+16,"DISC_TARGET");
    auto decoy=image;
    std::memcpy(decoy.data()+cnf+16,"SKIP",4);
    reject(decoy,"BOOT_LENGTH");
    constexpr unsigned record=dir+68+46+44;
    assert(image[record+2]==24);
    auto setLba=[](Image& b,unsigned lba){b[record+2]=b[record+9]=static_cast<std::uint8_t>(lba);};
    auto moved=image;
    std::copy_n(image.begin()+elf,8200,moved.begin()+25*sector);
    setLba(moved,25);
    accept(moved,24);
    setLba(moved,21);reject(moved,"DISC_OVERLAP");
    setLba(moved,31);reject(moved,"DISC_DIRECTORY");
    auto duplicate=image;
    std::memcpy(duplicate.data()+record+33,"SKIP",4);
    reject(duplicate,"DISC_DIRECTORY");
    for(unsigned at:{0u,4u,5u,16u,18u,20u,28u,32u,36u,40u,42u,44u,48u})flip(elf+at,"BOOT_HEADER");
    flip(elf+24,"BOOT_ENTRY");
    for(unsigned at=0;at<32;at+=4){
        flip(elf+52+at,"BOOT_RX");
        flip(elf+84+at,"BOOT_RW");
    }
    for(unsigned i=0;i<72;i++)flip(elf+4096+i,"BOOT_TEXT_MISMATCH");
    assert(original==image);
    std::cout<<"PASS "<<checks<<" native disc checks\n";
}
