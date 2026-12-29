#include "../runtime/graphics/soft_raster.hpp"
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <utility>

using namespace compat::raster;
using Bytes = std::vector<std::uint8_t>;
using Word = std::uint64_t;
static unsigned checks;
#define CHECK(x) do { ++checks; if (!(x)) { std::fprintf(stderr,"FAIL line %d\n",__LINE__); std::exit(1); } } while(0)

static Bytes packet(std::initializer_list<std::pair<Word,Word>> writes) {
    Bytes out;
    auto put = [&](Word w) {
        for (int i=0;i<8;i++) out.push_back(static_cast<std::uint8_t>(w>>(8*i)));
    };
    put(0x1000000000008000ULL + writes.size());
    put(14);
    for (auto [address,value]:writes) { put(value); put(address); }
    return out;
}
static Word xy(int x,int y) {
    return Word((x+8)*16) | (Word((y+8)*16)<<16);
}
static const Viewport view{8,8,128,128,{0,0,0,255}};
static Result draw(const Bytes& bytes, Limits limits={}) {
    return render_packet(bytes.data(),bytes.size(),view,limits);
}
int main(int argc,char** argv) {
    constexpr Word red=0xff0000ff, green=0xff00ff00, blue=0xffff0000;
    auto data=packet({
        {0,3},{1,red},{5,xy(-2,0)},{5,xy(8,0)},{5,xy(-2,10)},
        {0,1},{1,green},{5,xy(-3,4)},{5,xy(10,4)},
        {0,0},{1,blue},{5,xy(2,4)},{5,xy(8,7)},{5,xy(-1,0)}
    });
    auto copy=data;
    auto frame=draw(data);
    CHECK(data==copy && frame.status==Status::ok && frame.pixels.size()==64);
    CHECK(frame.pixels_written==28+8+1 && frame.samples_tested==64+14+3);
    // Hand-authored scanline lengths. Diagonal through pixel centers is open.
    for(unsigned y=0;y<8;y++) for(unsigned x=0;x<8;x++) {
        Pixel expected={0,0,0,255};
        if (x+y<7) expected[0]=255;
        if (y==4) expected=x==2?Pixel{0,0,255,255}:Pixel{0,255,0,255};
        CHECK(frame.pixels[y*8+x]==expected);
    }
    CHECK(draw(data).pixels==frame.pixels);
    auto pair=draw(packet({{0,3},{1,red},{5,xy(0,0)},{5,xy(0,8)},{5,xy(8,0)},
                           {1,blue},{5,xy(8,8)},{5,xy(0,8)},{5,xy(8,0)}}));
    CHECK(pair.pixels_written==64);
    for(unsigned i=0;i<64;i++) CHECK(pair.pixels[i][i%8+i/8<7?0:2]==255);
    auto line=draw(packet({{0,9},{1,red},{5,xy(-2,0)},{1,blue},{5,xy(2,0)}}));
    CHECK(line.pixels_written==3 && line.pixels[0]==(Pixel{128,0,128,255}));
    auto tri=draw(packet({{0,11},{1,red},{5,xy(0,0)},{1,blue},{5,xy(0,4)},{1,green},{5,xy(4,0)}}));
    CHECK(tri.pixels[0]==(Pixel{191,32,32,255}));
    CHECK(draw(packet({{0,3},{1,blue},{5,0},{5,0},{5,0}})).pixels_written==0);
    CHECK(draw(packet({{0,0},{1,red},{5,0xffffffff}})).pixels_written==0);
    auto rejected=[](const Result& r, Status status) {
        CHECK(r.status==status && r.pixels.empty() && !r.pixels_written && !r.samples_tested && !r.width && !r.height);
    };
    rejected(draw(data,{63}),Status::pixel_budget);
    rejected(draw(data,{64,80}),Status::sample_budget);
    CHECK(draw(data,{64,81}).pixels==frame.pixels);
    rejected(draw(data,{64,81,4}),Status::primitive_budget);
    rejected(draw(data,{64,81,5,7}),Status::vertex_budget);
    rejected(draw(data,{hard_pixel_limit+1}),Status::invalid_limits);
    rejected(render_packet(data.data(),data.size(),{2049,1}),Status::invalid_viewport);
    rejected(draw(packet({{0,3},{1,red},{5,0}})),Status::gs_rejected);
    auto state=compat::gs::assemble(compat::gif::parse_packet(data.data(),data.size()));
    state.primitives[0].vertices[0].r++;
    rejected(render(state,view),Status::invalid_primitive);
    for(std::size_t i=0;i<data.size();i++)
        rejected(render_packet(data.data(),i,view),Status::gif_rejected);
    if(argc==2) {
        static_assert(sizeof(Pixel)==4);
        std::ofstream file(argv[1],std::ios::binary);
        file.write(reinterpret_cast<const char*>(frame.pixels.data()),256);
        file.close();
        CHECK(file.good());
    }
    std::printf("PASS %u raster checks\n",checks);
}
