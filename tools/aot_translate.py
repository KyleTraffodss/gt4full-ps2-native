"""Validate synthetic ELF fixtures and translate the supported MIPS subset to C++."""
import argparse
import synthetic_boot
import hashlib
import json
import re
import struct
from pathlib import Path
from build_aot_fixture import strict_json, bounded_read, plain, invalidate, atomic_write, json_bytes, MAX_FIXTURES, SHARD_FIXTURES, LEGACY_FIXTURES, MAX_REPORT_BYTES, MAX_JSON, MAX_TOTAL_WORDS, valid_ident, BRIDGE_MODE, bridge_mode

TEXT=0x00100000
DATA=0x00200000
SIZE=4096
RETURN=0x00300000
SCHEMA="synthetic-aot-v1"
ROOT=Path(__file__).resolve().parents[1]

def sha(data): return hashlib.sha256(data).hexdigest()

def parse_elf(b):
    if len(b)<116: raise ValueError("truncated ELF")
    h=struct.unpack_from("<16sHHIIIIIHHHHHH",b)
    if h[0]!=b"\x7fELF\x01\x01\x01"+bytes(9) or h[1:5]!=(2,8,1,TEXT) or h[5:]!=(52,0,0,52,32,2,0,0,0): raise ValueError("not canonical synthetic MIPS ELF32")
    segs=[struct.unpack_from("<8I",b,52+i*32) for i in range(2)]
    ct,co,cv,cp,cf,cm,cflags,ca=segs[0]
    dt,do,dv,dp,df,dm,dflags,da=segs[1]
    if (ct,co,cv,cp,cflags,ca)!=(1,4096,TEXT,TEXT,5,4096) or cf!=cm or cf%4 or not 4<=cf<=65536: raise ValueError("invalid RX segment")
    if (dt,dv,dp,df,dm,dflags,da)!=(1,DATA,DATA,SIZE,SIZE,6,4096) or do!=((co+cf+4095)&~4095) or do+df!=len(b): raise ValueError("invalid RW segment")
    if co+cf>do or any(b[116:co]) or any(b[co+cf:do]): raise ValueError("invalid padding or overlap")
    return list(struct.unpack_from("<"+"I"*(cf//4),b,co)),b[do:do+df]

class Reject(Exception):
    def __init__(self,pc,word,reason):
        self.pc=pc;self.word=word;self.reason=reason
        super().__init__(f"{reason} pc={pc:08x} word={word:08x}")

# Exact synthetic harness BREAK words, recognized ONLY by explicit
# fixture mode. Every other BREAK and syscall remains unsupported.
HARNESS_WORDS={0x03fffecd:("HARNESS_FRAME","s.harness_frame();if(s.faulted)goto fault;"),
               0x03fffe0d:("HARNESS_HLE","s.harness_hle();if(s.faulted)goto fault;"),
               0x03fffe4d:("HARNESS_GIF","s.harness_gif();if(s.faulted)goto fault;")}
HARNESS_OPS={name for name,_ in HARNESS_WORDS.values()}

def dec(word,pc,mode=None):
    if mode is not None and (type(mode) is not str or mode!=BRIDGE_MODE):
        raise ValueError("invalid synthetic bridge_mode")
    if mode==BRIDGE_MODE and word in HARNESS_WORDS:
        return HARNESS_WORDS[word]
    op=word>>26; rs=(word>>21)&31; rt=(word>>16)&31; rd=(word>>11)&31; sh=(word>>6)&31; fn=word&63
    imm=word&65535; si=imm if imm<32768 else imm-65536
    get=lambda n:f"s.get({n})"
    a,b=get(rs),get(rt)
    setr=lambda n,x:f"s.set({n},{x});"
    sx32=lambda x:f"sx(u32({x}),32)"
    # The width and operation flags are constants in the emitted native code.
    trapping=lambda dest,left,right,word,sub:f"if(!s.signed_arith({dest},{left},{right},{str(word).lower()},{str(sub).lower()}))goto fault;"
    err=lambda reason: (_ for _ in ()).throw(Reject(pc,word,reason))
    if word==0: return ("nop","")
    if op==0:
        if fn==4:
            if sh: err("RESERVED_ENCODING")
            return "SLLV",setr(rd,sx32(f"u32({b})<<u32({a}&31u)"))
        if fn in (0,2,3):
            if rs: err("RESERVED_ENCODING")
            val={0:f"u32({b})<<{sh}",2:f"u32({b})>>{sh}",3:f"sar32(u32({b}),{sh})"}[fn]
            return (["SLL","SRL","SRA"][{0:0,2:1,3:2}[fn]],setr(rd,sx32(val)))
        # The R5900 encodes a 64-bit immediate shift as either sa or sa+32.
        if fn in (0x38,0x3a,0x3b,0x3c,0x3e,0x3f):
            if rs: err("RESERVED_ENCODING")
            n=sh+32 if fn in (0x3c,0x3e,0x3f) else sh
            val={0x38:("DSLL",f"{b}<<{n}"),0x3a:("DSRL",f"{b}>>{n}"),
                 0x3b:("DSRA",f"sar64({b},{n})"),0x3c:("DSLL32",f"{b}<<{n}"),
                 0x3e:("DSRL32",f"{b}>>{n}"),0x3f:("DSRA32",f"sar64({b},{n})")}
            name,expr=val[fn];return name,setr(rd,expr)
        if fn in (0x14,0x16,0x17):
            if sh: err("RESERVED_ENCODING")
            n=f"u32({a}&63u)"
            val={0x14:("DSLLV",f"{b}<<{n}"),0x16:("DSRLV",f"{b}>>{n}"),
                 0x17:("DSRAV",f"sar64({b},{n})")}
            name,expr=val[fn];return name,setr(rd,expr)
        # Pipeline 0 scalar HI/LO, see W7_CPU.md for hardware-test evidence.
        if fn in (0x10,0x12):
            if rs or rt or sh: err("RESERVED_ENCODING")
            n,v=("MFHI","s.hi") if fn==0x10 else ("MFLO","s.lo")
            return n,setr(rd,v)
        if fn in (0x11,0x13):
            if rt or rd or sh: err("RESERVED_ENCODING")
            n,v=("MTHI","hi") if fn==0x11 else ("MTLO","lo")
            return n,f"s.{v}={a};"
        if fn in (0x18,0x19):
            if sh: err("RESERVED_ENCODING")
            return ("MULT" if fn==0x18 else "MULTU",f"s.multiply_word({rd},{a},{b},{str(fn==0x18).lower()});")
        if fn in (0x1a,0x1b):
            if rd or sh: err("RESERVED_ENCODING")
            return ("DIV" if fn==0x1a else "DIVU",f"s.divide_word({a},{b},{str(fn==0x1a).lower()});")
        if fn in (0x20,0x22,0x2c,0x2e):
            if sh: err("RESERVED_ENCODING")
            name={0x20:"ADD",0x22:"SUB",0x2c:"DADD",0x2e:"DSUB"}[fn]
            return name,trapping(rd,a,b,fn in (0x20,0x22),fn in (0x22,0x2e))
        if fn==8:
            if rt or rd or sh: err("RESERVED_ENCODING")
            return ("JR",rs)
        if fn==9:
            if rt or sh: err("RESERVED_ENCODING")
            # Same-register alias is undefined on EE, not a supported encoding
            # whose behavior the synthetic runner may guess.
            if rd==rs: err("UNDEFINED_JALR_ALIAS")
            return "JALR",(rs,rd)
        if fn in (0x21,0x23,0x24,0x25,0x26,0x27,0x2a,0x2b,0x2d,0x2f):
            if sh: err("RESERVED_ENCODING")
            data={
                0x21:("ADDU",sx32(f"u32({a})+u32({b})")),0x23:("SUBU",sx32(f"u32({a})-u32({b})")),
                0x24:("AND",f"{a}&{b}"),0x25:("OR",f"{a}|{b}"),0x26:("XOR",f"{a}^{b}"),0x27:("NOR",f"~({a}|{b})"),
                0x2a:("SLT",f"slt({a},{b})"),0x2b:("SLTU",f"{a}<{b}"),0x2d:("DADDU",f"{a}+{b}"),0x2f:("DSUBU",f"{a}-{b}")}
            n,v=data[fn];return n,setr(rd,v)
        err("UNSUPPORTED_SPECIAL")
    if op in (8,0x18):
        return ("ADDI" if op==8 else "DADDI",trapping(rt,a,f"u64({si})",op==8,False))
    if op==9:return ("ADDIU",setr(rt,sx32(f"u32({a})+u32({si})")))
    if op==0x19:return ("DADDIU",setr(rt,f"{a}+u64({si})"))
    if op==0xf:
        if rs:err("RESERVED_ENCODING")
        return ("LUI",setr(rt,sx32(f"{imm}u<<16")))
    if op in (0xc,0xd,0xe):
        n,o={0xc:("ANDI","&"),0xd:("ORI","|"),0xe:("XORI","^")}[op]
        return n,setr(rt,f"{a}{o}{imm}u")
    if op in (0xa,0xb):
        return ("SLTI" if op==0xa else "SLTIU",setr(rt,f"slt({a},u64({si}))" if op==0xa else f"{a}<u64({si})"))
    if op in (0x20,0x21,0x23,0x24,0x25,0x27,0x37):
        name,n,signed={0x20:("LB",1,True),0x21:("LH",2,True),0x23:("LW",4,True),0x24:("LBU",1,False),0x25:("LHU",2,False),0x27:("LWU",4,False),0x37:("LD",8,False)}[op]
        value=f"sx(v,{n*8})" if signed else "v"
        return name,f"{{u64 v=s.load({a}+u64({si}),{n});if(s.faulted) goto fault; {setr(rt,value)} }}"
    if op in (0x28,0x29,0x2b,0x3f):
        name,n={0x28:("SB",1),0x29:("SH",2),0x2b:("SW",4),0x3f:("SD",8)}[op]
        return name,f"s.store({a}+u64({si}),{n},{b}); if(s.faulted) goto fault;"
    if op in (4,5,0x14,0x15):
        name={4:"BEQ",5:"BNE",0x14:"BEQL",0x15:"BNEL"}[op]
        return name,(rs,rt,pc+4+si*4)
    if op in (6,7,0x16,0x17):
        if rt:err("RESERVED_ENCODING")
        name={6:"BLEZ",7:"BGTZ",0x16:"BLEZL",0x17:"BGTZL"}[op]
        return name,(rs,rt,pc+4+si*4)
    if op==1 and rt in (0,1,2,3):
        return ("BLTZ","BGEZ","BLTZL","BGEZL")[rt],(rs,rt,pc+4+si*4)
    # Other REGIMM operations (including link and link-likely) are not modeled.
    if op in (2,3):return ("J" if op==2 else "JAL",((pc+4)&0xf0000000)|((word&0x03ffffff)<<2))
    err("UNSUPPORTED_OPCODE")

LIKELY_BRANCH={"BEQL","BNEL","BLEZL","BGTZL","BLTZL","BGEZL"}
BRANCH={"BEQ","BNE","BLEZ","BGTZ","BLTZ","BGEZ"}|LIKELY_BRANCH
INDIRECT={"JR","JALR"}
CONTROL={"J","JAL"}|BRANCH|INDIRECT

def predicate(name,rs,rt):
    a,b=f"s.get({rs})",f"s.get({rt})"
    # Compare the represented low 64-bit pattern with zero using unsigned
    # bit-based signed-less-than. No conversion to a host signed integer.
    # Likely differs in execution of the slot, never in the predicate.
    if name in LIKELY_BRANCH:name=name[:-1]
    return {
        "BEQ":f"{a}=={b}", "BNE":f"{a}!={b}",
        "BLEZ":f"!slt(0ULL,{a})", "BGTZ":f"slt(0ULL,{a})",
        "BLTZ":f"slt({a},0ULL)", "BGEZ":f"!slt({a},0ULL)",
    }[name]

def emit(id,idx,words,regs,data,mode=None,disc=None,layout=None):
    base=layout["text"] if layout else TEXT if disc is None else synthetic_boot.TEXT
    if mode is not None and (type(mode) is not str or mode!=BRIDGE_MODE):
        raise ValueError("invalid synthetic bridge_mode")
    pcs=[base+4*i for i in range(len(words))]
    if layout:
        split=layout["split"]
        pcs[split:]=[layout["second"]+4*i for i in range(len(words)-split)]
    target=set(pcs).__contains__
    label=lambda pc:f"L_{pc:08x}"
    names=[]
    # The source has explicit actual state initializers, never reads expected results.
    setup=[f"State s;"]+[f"s.set({i},0x{v:016x}ULL);" for i,v in enumerate(regs) if v]
    if disc is None:
        setup += [f"s.mem[{i}]={v};" for i,v in enumerate(data) if v]
    else:
        # Embed only the bounded authored image. No translated RW initializer
        # is emitted: the native loader must supply the actual bytes and BSS.
        setup += ["static const auto disc=[](){std::array<std::uint8_t,65536> d{};"]
        setup += [f"d[{i}]={v};" for i,v in enumerate(disc) if v]
        setup += ["return d;}();",
                  "static constexpr u32 text[]={"+",".join(f"{w}u" for w in words)+"};",
                  "s.mem.fill(0xa5);"]
        if layout:
            setup.append(f"const char* err=compat::boot::prepare_mapped(disc.data(),disc.size(),"
                         f"{{text,{len(words)}u,{split}u,{base}u,{layout['second']}u,{layout['entry']}u}},"
                         "s.mem,s.pc,s.mapping);")
        else:
            setup.append(f"const char* err=compat::boot::prepare(disc.data(),disc.size(),"
                         f"{{text,{len(words)}u,{base}u,{synthetic_boot.ENTRY}u}},s.mem,s.pc);")
        setup.append(f'if(err){{s.fail(err,0);return record("{id}",s,"fault");}}')
    try:
        decoded=[dec(w,pcs[i],mode) for i,w in enumerate(words)]
        for i,(name,arg) in enumerate(decoded):
            pc=pcs[i]
            if name in CONTROL:
                if i+1==len(words) or pcs[i+1]!=pc+4:raise Reject(pc,words[i],"MISSING_DELAY_SLOT")
                if decoded[i+1][0] in CONTROL:raise Reject(pc+4,words[i+1],"CONTROL_IN_DELAY_SLOT")
                if decoded[i+1][0] in HARNESS_OPS:raise Reject(pc+4,words[i+1],"HARNESS_IN_DELAY_SLOT")
                dest=arg[2] if name in BRANCH else arg if name in {"J","JAL"} else None
                if dest is not None and not target(dest):raise Reject(pc,words[i],"STATIC_TARGET_UNMAPPED")
        frame=any(op=="HARNESS_FRAME" for op,_ in decoded)
        signature=f"frame_{idx}(FrameIO* io)" if frame else f"run_{idx}()"
        lines=[f"std::string {signature}{{"]+setup
        if frame: lines.append("s.output=io;")
        # Do not initialize services on the static rejection path or any
        # legacy fixture. Mount exactly once before an enabled fixture runs.
        if mode==BRIDGE_MODE:
            lines.append(f'if(!s.enable_bridge())return record("{id}",s,"fault");')
        if frame:
            lines.append(f'if(!s.inject_axis()){{s.fail("FRAME_INPUT",0x00100000u);return record("{id}",s,"fault");}}')
        lines+=["u64 indirect=0; u32 indirect_pc=0; bool taken=false;"]
        if disc is None:
            lines.append(f"goto {label(base)};")
        else:
            lines.append("indirect=s.pc;goto dispatch_indirect;")
        def jump(pc):
            return f"goto {label(pc)};" if target(pc) else f's.fail("FALLTHROUGH_UNMAPPED",{pc}u);goto fault;'
        for i,(name,arg) in enumerate(decoded):
            pc=pcs[i]
            lines.append(f"{label(pc)}: if(!s.tick({pc}u))goto fault; // {name}")
            names.append({"pc":pc,"word":f"{words[i]:08x}","op":name})
            if name not in CONTROL:
                lines.extend([arg,jump(pc+4)])
                continue
            d=decoded[i+1][1]
            if name in BRANCH:
                a,b,dest=arg
                lines.append(f"taken={predicate(name,a,b)};")
                # Annulment must bypass even tick(): an untaken likely branch
                # neither observes nor faults on the delay instruction.
                if name in LIKELY_BRANCH:lines.append("if(!taken){"+jump(pc+8)+"}")
            elif name=="JR": lines.append(f"indirect=s.get({arg}); indirect_pc={pc}u;")
            elif name=="JALR":
                src,link=arg
                lines.append(f"indirect=s.get({src}); indirect_pc={pc}u;")
                lines.append(f"s.set({link},{pc+8}u);")
            elif name=="JAL":lines.append(f"s.set(31,{pc+8}u);")
            lines.extend([f"if(!s.tick({pc+4}u))goto fault;",d])
            if name in BRANCH:lines.extend(["if(taken){"+jump(dest)+"}",jump(pc+8)])
            elif name in INDIRECT:
                # RET is a synthetic harness exit protocol for JR only, not a
                # mapped callee that JALR may claim to invoke successfully.
                if name=="JR":lines.append(f"if(indirect==RET)return record(\"{id}\",s,\"ok\");")
                lines.append("goto dispatch_indirect;")
            else: lines.append(jump(arg))
        if disc is not None or any(n in INDIRECT for n,_ in decoded):
            lines.append("dispatch_indirect: switch(indirect){")
            lines += [f"case {p}u: goto {label(p)};" for p in pcs]
            lines.append('default:s.fail("INDIRECT_TARGET_UNMAPPED",indirect_pc);goto fault;}')
        lines += [f'fault:return record("{id}",s,"fault");','}']
        if frame: lines.append(f"std::string run_{idx}(){{return frame_{idx}(nullptr);}}")
        return "\n".join(lines),{"id":id,"status":"translated","instructions":names}
    except Reject as e:
        lines=[f"std::string run_{idx}(){{"]+setup+[f"s.pc={e.pc}u;",f'return record("{id}",s,"rejected","{e.reason}");','}']
        return "\n".join(lines),{"id":id,"status":"rejected","fault_pc":e.pc,"word":f"{e.word:08x}","fault":e.reason}

def emit_report_api(count):
    """Emit bounded report selection, preserving the legacy row schema/order."""
    if type(count) is not int or not 0<count<=MAX_FIXTURES:
        raise ValueError("invalid report fixture count")
    # Static table references already translated native functions. Index selection
    # is a harness-only dispatch; no guest words or dynamic instruction decoder.
    lines=[
        "using FixtureRun=std::string(*)();",
        f"constexpr unsigned fixture_total={count}u;",
        f"constexpr unsigned shard_size={SHARD_FIXTURES}u;",
        f"constexpr unsigned legacy_count_limit={LEGACY_FIXTURES}u;",
        f"constexpr std::string::size_type report_byte_limit={MAX_REPORT_BYTES}u;",
        "constexpr FixtureRun fixture_runs[]={",
    ]
    lines += [f"&run_{i}," for i in range(count)]
    lines += [
        "};",
        "static_assert(sizeof(fixture_runs)/sizeof(fixture_runs[0])==fixture_total);",
        # Exactly one reusable report buffer per thread, not one per shard.
        # Caller must copy before another shard/legacy report call on this thread.
        "thread_local std::string report_buffer;",
        "const char* run_fixture_range(unsigned begin,unsigned end){",
        'report_buffer.assign("{\\"fixtures\\":[");',
        "for(unsigned i=begin;i<end;++i){",
        "const auto row=fixture_runs[i]();",
        # Include optional separator + closing bracket/brace in the byte guard.
        "const std::string::size_type trailing=(i==begin?2u:3u);",
        "if(row.empty()||report_buffer.size()>report_byte_limit-trailing||",
        "   row.size()>report_byte_limit-trailing-report_buffer.size()){",
        "  report_buffer.clear();return nullptr;",
        "}",
        "if(i!=begin)report_buffer+=',';",
        "report_buffer+=row;",
        "}",
        'report_buffer+="]}";return report_buffer.c_str();',
        "}",
        "} // namespace",
        'extern "C" unsigned ps2_aot_shard_count(){',
        "return (fixture_total+shard_size-1u)/shard_size;",
        "}",
        'extern "C" const char* ps2_aot_run_shard(unsigned index){',
        # Check before multiplication so an invalid large index cannot wrap.
        "if(index>=ps2_aot_shard_count())return nullptr;",
        "const unsigned begin=index*shard_size;",
        "const unsigned end=begin+shard_size<fixture_total?begin+shard_size:fixture_total;",
        "return run_fixture_range(begin,end);",
        "}",
        'extern "C" const char* ps2_aot_run_suite(){',
        # Legacy all-fixture reports remain byte-identical up to 192 rows.
        "if(fixture_total>legacy_count_limit)return nullptr;",
        "return run_fixture_range(0u,fixture_total);",
        "}",
    ]
    return lines

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input-dir",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    plain(a.out).mkdir(exist_ok=True,parents=True)
    for name in ("translation_manifest.json","aot_suite.cpp"): invalidate(a.out/name)
    raw=bounded_read(a.input_dir/"fixture_manifest.json",MAX_JSON);m=strict_json(raw)
    if type(m) is not dict or set(m)!={"schema","fixture_count","fixtures"} or m["schema"]!=SCHEMA or type(m["fixture_count"]) is not int or type(m["fixtures"]) is not list or m["fixture_count"]!=len(m["fixtures"]) or not 0<len(m["fixtures"])<=MAX_FIXTURES:raise ValueError("bad fixture manifest")
    preamble_raw=(ROOT/"runtime/aot/runtime_preamble.inc").read_bytes()
    preamble=preamble_raw.decode("utf-8")
    source=[preamble]; report=[]; boot_indices=[]; mapped_indices=[]; ids=set(); total_words=0
    required={"id","elf","elf_sha256","source_sha256","initial_regs"}
    for i,f in enumerate(m["fixtures"]):
        if type(f) is not dict or not required<=f.keys() or set(f)-(required|{"bridge_mode","boot_profile","disc_sha256"}):
            raise ValueError("bad fixture manifest entry")
        mode=bridge_mode(f)
        if any(type(f[key]) is not str or not re.fullmatch(r"[a-f0-9]{64}",f[key])
               for key in ("elf_sha256","source_sha256")):
            raise ValueError("invalid manifest digest")
        ident=f["id"]
        if not valid_ident(ident) or ident.casefold() in ids or f["elf"]!=ident+".elf":raise ValueError("invalid fixture ID/path")
        ids.add(ident.casefold())
        rawelf=bounded_read(a.input_dir/f["elf"], 4096+65536+4096)
        if sha(rawelf)!=f["elf_sha256"]:raise ValueError("fixture hash mismatch")
        disc=layout=None
        if synthetic_boot.enabled(f):
            mapped=f["boot_profile"]==synthetic_boot.MAPPED
            if (mapped and len(mapped_indices)>=8) or (not mapped and boot_indices):
                raise ValueError("too many boot profiles")
            disc=bounded_read(a.input_dir/(ident+".disc-fixture"),65536)
            if sha(disc)!=f.get("disc_sha256") or disc!=synthetic_boot.image(rawelf,f["boot_profile"]):
                raise ValueError("synthetic disc binding mismatch")
            if mapped:
                words,data,layout=synthetic_boot.decode_mapped(rawelf)
                mapped_indices.append(i)
            else:
                words,data=synthetic_boot.decode(rawelf)
                boot_indices.append(i)
        else:
            if "disc_sha256" in f: raise ValueError("unexpected disc digest")
            words,data=parse_elf(rawelf)
        total_words+=len(words)
        if total_words>MAX_TOTAL_WORDS: raise ValueError('total instruction budget exceeded')
        if type(f["initial_regs"]) is not list or len(f["initial_regs"])!=32 or not all(type(v) is str and re.fullmatch(r"[a-f0-9]{16}",v) for v in f["initial_regs"]):raise ValueError("invalid init regs")
        regs=[int(v,16) for v in f["initial_regs"]]
        if regs[0]:raise ValueError("nonzero r0")
        if disc is not None and regs!=[0]*31+[RETURN]:
            raise ValueError("unexpected boot registers")
        cpp,entry=emit(ident,i,words,regs,data,mode,disc,layout)
        if disc is not None:
            if entry["status"]!="translated": raise ValueError("boot text not translatable")
            entry.update(boot_profile=f["boot_profile"],entry_pc=layout["entry"] if layout else synthetic_boot.ENTRY,
                         disc_sha256=sha(disc))
        if mode is not None: entry["bridge_mode"]=mode
        source.append(cpp);report.append({**entry,"elf_sha256":f["elf_sha256"]})
    source+=emit_report_api(len(report))
    for suffix,indices in (("",boot_indices),("_mapped",mapped_indices)):
        source.append('extern "C" const char* ps2_aot_boot'+suffix+'(){')
        if indices:
            n=indices[0]
            source.append(f"return run_fixture_range({n}u,{n+1}u);")
        else:
            source.append("return nullptr;")
        source.append("}")
    frames=[i for i,row in enumerate(report)
            if any(ins["op"]=="HARNESS_FRAME" for ins in row.get("instructions",[]))]
    source.append('extern "C" bool ps2_aot_frame(unsigned x,unsigned char* dst,unsigned size){')
    if len(frames)==1:
        source+=[
            "static_assert(sizeof(compat::raster::Pixel)==4);",
            "if(!dst||size!=2560||x>24)return false;",
            "FrameIO io{x,{},false};",
            f"frame_{frames[0]}(&io);",
            "if(!io.complete)return false;",
            "std::memcpy(dst,io.frame.pixels.data(),size);return true;"]
    else:
        source.append("return false;")
    source.append("}")
    a.out.mkdir(exist_ok=True,parents=True)
    payload=("\n".join(source)+"\n").encode("utf-8")
    atomic_write(a.out/"aot_suite.cpp",payload)
    atomic_write(a.out/"translation_manifest.json",json_bytes({"schema":SCHEMA,"input_manifest_sha256":sha(raw),"translator_sha256":sha(Path(__file__).read_bytes()),"runtime_sha256":sha(preamble_raw),"cpp_sha256":sha(payload),"fixtures":report}))
    print(f"{len(report)} fixtures: {sum(e['status']=='translated' for e in report)} translated, {sum(e['status']=='rejected' for e in report)} rejected")
if __name__=="__main__":main()
