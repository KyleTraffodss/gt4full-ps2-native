"""Compile the production report selector with instrumented synthetic rows."""
import argparse
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from aot_translate import emit_report_api

HEADER = """
#include <cassert>
#include <string>
#include <thread>
#include <algorithm>
namespace {
thread_local bool overflow=false;
thread_local unsigned calls=0;
"""
MAIN = r"""
int main(){
    const unsigned count=(fixture_total+95)/96;
    assert(ps2_aot_shard_count()==count);
    assert(!ps2_aot_run_shard(count) && !ps2_aot_run_shard(~0u) && !calls);
    if(fixture_total>192)assert(!ps2_aot_run_suite() && !calls);
    for(unsigned i=0;i<count;i++){
        calls=0;
        std::string actual(ps2_aot_run_shard(i));
        std::string expected="{\"fixtures\":[";
        for(unsigned k=i*96;k<fixture_total&&k<i*96+96;k++){
            if(k>i*96)expected+=',';
            expected+=std::to_string(k);
        }
        assert(actual==expected+"]}" && calls==std::min(96u,fixture_total-i*96));
    }
    overflow=true;
    assert(!ps2_aot_run_shard(0));
    overflow=false;
    const char* current=ps2_aot_run_shard(0);
    std::string first(current);
    std::thread other([&]{assert(ps2_aot_run_shard(count-1)!=current);});
    other.join();
    assert(first==current);
}
"""

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler",type=Path)
    args=parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        src=Path(tmp)/"selector.cpp"
        exe=Path(tmp)/"selector.exe"
        for count in (192,193,384):
            rows=[f'std::string run_{i}(){{++calls;return overflow?std::string(2097152,32):"{i}";}}'
                  for i in range(count)]
            src.write_text("\n".join([HEADER,*rows,*emit_report_api(count),MAIN]))
            subprocess.run([args.compiler,"-std=c++17","-static",src,"-o",exe],check=True)
            subprocess.run([exe],timeout=10,check=True)
            print("PASS C ABI",count)

if __name__=="__main__":
    main()
