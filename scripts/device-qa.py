"""Opt-in, local evidence harness for org.dot.ps2kit; no ADB on import/tests.

Offline verify-apk never accesses a device. Live modes require current user
authorization, a caller-pinned APK digest and --allow-device. UI is manual.
"""
from __future__ import annotations
import argparse
from dataclasses import dataclass
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = "org.dot.ps2kit"
ACTIVITY = PACKAGE + "/.MainActivity"
REPORTS = {"fixture": ("files/fixture-results.json", "FIXTURE"),
           "profile": ("files/diagnostic-profile.json", "PROFILE")}
MAX_REPORT = 2 * 1024 * 1024
MAX_OUTPUT = 4 * 1024 * 1024
MAX_WAIT = {"fixture": 240, "profile": 1080}
HEX64 = re.compile(r"[a-fA-F0-9]{64}")
COMMIT = re.compile(r"[a-fA-F0-9]{40}")
APK_PATH = re.compile(r"/data/app/[A-Za-z0-9_.~+/=-]+/base\.apk")


class QAError(RuntimeError):
    pass


class MissingReport(QAError):
    """Only explicit scoped stat ENOENT."""
class UnstableReport(QAError):
    """Report changed during bounded read."""


def digest(data):
    return hashlib.sha256(data).hexdigest()


def pinned(value):
    if not isinstance(value, str) or not HEX64.fullmatch(value):
        raise QAError("Expected full 64-hex SHA-256")
    return value.lower()


def apk_hash(path):
    if not path.is_file() or not 0 < path.stat().st_size <= 256*1024*1024:
        raise QAError("APK missing, empty or oversized")
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def decode(data):
    try:
        return data.decode("utf-8", errors="strict")
    except UnicodeError as exc:
        raise QAError("Invalid UTF-8 result") from exc


def unique_json(data):
    if not isinstance(data, bytes) or not 0 < len(data) <= MAX_REPORT:
        raise QAError("Empty or oversized JSON report")
    def pairs(items):
        out = {}
        for name, val in items:
            if name in out:
                raise ValueError("Duplicate JSON property")
            out[name] = val
        return out
    def nonfinite(_):
        raise ValueError("Non-finite JSON number")
    try:
        obj = json.loads(decode(data), object_pairs_hook=pairs, parse_constant=nonfinite)
    except (ValueError, RecursionError) as exc:
        raise QAError("Malformed JSON result (possible exit-0 shell error)") from exc
    if not isinstance(obj, dict):
        raise QAError("Expected JSON object")
    return obj


@dataclass(frozen=True)
class Result:
    code: int
    out: bytes
    err: bytes = b""


def system_runner(args, timeout):
    # Only fixed scoped commands below; known file-size checks and command
    # deadlines. Never arbitrary shell interpolation.
    try:
        p = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, timeout=timeout, check=False, shell=False, cwd=ROOT)
    except subprocess.TimeoutExpired as exc:
        raise QAError("Command timed out") from exc
    except OSError as exc:
        raise QAError("Command failed to start") from exc
    if max(len(p.stdout), len(p.stderr)) > MAX_OUTPUT:
        raise QAError("Command output exceeded evidence bound")
    return Result(p.returncode, p.stdout, p.stderr)


def ok(runner, args, timeout, label):
    r = runner(args, timeout)
    if r.code != 0 or r.err.strip() or len(r.out) > MAX_OUTPUT:
        # Raw stderr may include host paths/serials; do not print it.
        raise QAError(f"{label} failed (exit {r.code}, stderr or output bound)")
    return r.out


def select_device(data, expected=None):
    rows = [s.strip() for s in decode(data).splitlines() if s.strip()]
    if not rows or rows[0] != "List of devices attached" or len(rows) != 2:
        raise QAError("Expected exactly one device transport")
    parts = rows[1].split()
    if len(parts) < 2 or parts[1] != "device" or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}",parts[0]):
        raise QAError("Device not authorized/online")
    if expected is not None and parts[0] != expected:
        raise QAError("Authorized serial differs from caller's expected serial")
    return parts[0]


def parse_pm_path(data):
    rows = [s.strip() for s in decode(data).splitlines() if s.strip()]
    if len(rows) != 1 or not rows[0].startswith("package:"):
        raise QAError("Expected one installed monolithic APK")
    path = rows[0].removeprefix("package:")
    if not APK_PATH.fullmatch(path):
        raise QAError("Unexpected package APK path")
    return path


def parse_sha_sum(data, path):
    m = re.fullmatch(r"([a-fA-F0-9]{64}) [ *](.+)", decode(data).strip())
    if not m or m.group(2) != path:
        raise QAError("Installed APK digest response mismatch")
    return m.group(1).lower()


def parse_badging(data):
    rows = decode(data).splitlines()
    pkg = [s for s in rows if s.startswith("package:")]
    abi = [s for s in rows if s.startswith("native-code:")]
    debug = [s for s in rows if s.strip()=="application-debuggable"]
    if len(pkg)!=1 or abi!=["native-code: 'arm64-v8a'"] or len(debug)!=1:
        raise QAError("Expected an unambiguous ARM64 debug APK")
    m = re.match(r"^package: name='([^']+)' versionCode='(\d+)' versionName='([^']+)'",pkg[0])
    if not m or m.group(1)!=PACKAGE:
        raise QAError("APK package is not org.dot.ps2kit")
    return {"package": PACKAGE, "version_code":int(m.group(2)), "version_name":m.group(3),
            "abi":"arm64-v8a", "debuggable":True}


def reject_reparse(path):
    s=path.lstat()
    if stat.S_ISLNK(s.st_mode) or getattr(s,"st_file_attributes",0) & getattr(stat,"FILE_ATTRIBUTE_REPARSE_POINT",0x400):
        raise QAError("Refusing symlink/reparse path")


def local_apk(path):
    path=path.absolute()
    try:
        rel=path.relative_to(ROOT/"build-tools")
    except ValueError as exc:
        raise QAError("APK must be under project build-tools") from exc
    if len(rel.parts)<2 or ".." in rel.parts or path.suffix.lower()!=".apk":
        raise QAError("Invalid project APK path")
    cur=ROOT/"build-tools"
    reject_reparse(cur)
    for part in rel.parts:
        cur=cur/part
        reject_reparse(cur)
    if path.resolve(strict=True)!=path or not path.is_file():
        raise QAError("APK resolved unexpected path")
    return path


def verify_apk(apk, expected, aapt2, java, jar, runner=system_runner):
    expected=pinned(expected)
    if apk_hash(apk)!=expected:
        raise QAError("Local APK SHA-256 mismatch")
    result=unique_json(ok(runner,[sys.executable,"-B",str(ROOT/"tests/verify_arm64.py"),"--apk",str(apk)],30,"structural verifier"))
    if (result.get("structural_check"),result.get("abi"),result.get("apk_sha256"))!=("PASS","arm64-v8a",expected):
        raise QAError("Structural result disagrees with caller's APK")
    lib=result.get("libraries",{}).get("lib/arm64-v8a/libps2kit.so",{})
    if lib.get("machine")!=183 or lib.get("structural_check")!="PASS":
        raise QAError("AArch64 JNI library missing")
    manifest=parse_badging(ok(runner,[aapt2,"dump","badging",str(apk)],20,"aapt2"))
    signature=decode(ok(runner,[java,"-jar",str(jar),"verify","--verbose",str(apk)],30,"apksigner"))
    if not re.search(r"(?m)^Verifies\s*$",signature):
        raise QAError("Signature verification marker missing")
    if apk_hash(apk)!=expected:
        raise QAError("APK changed during preflight")
    return {**manifest,"sha256":expected,"native_library_sha256":pinned(lib["sha256"]),
        "signature_check":"PASS","structural_check":"PASS","execution":"NOT_RUN"}



@dataclass(frozen=True)
class Snapshot:
    inode: int
    size: int
    epoch: int
    mtime: str
    sha256: str
    data: bytes

    @property
    def fingerprint(self):
        return (self.inode,self.size,self.epoch,self.mtime,self.sha256)


def parse_stat(data):
    m=re.fullmatch(r"(\d+):(\d+):(-?\d+):([^\r\n]{1,140})",decode(data).strip())
    if not m:
        raise QAError("Invalid scoped stat response")
    inode,size,epoch=map(int,m.group(1,2,3))
    if size>MAX_REPORT:
        raise QAError("Report exceeds bound")
    return inode,size,epoch,m.group(4)


class Device:
    """Fixed app-scoped ADB calls, not an arbitrary shell interface."""
    def __init__(self,adb,expected=None,runner=system_runner):
        self.adb,self.runner=adb,runner
        self.serial=select_device(ok(runner,[adb,"devices"],10,"adb devices"),expected)

    def _call(self,args,timeout=15):
        return self.runner([self.adb,"-s",self.serial,*args],timeout)

    def _ok(self,args,label,timeout=15):
        return ok(self.runner,[self.adb,"-s",self.serial,*args],timeout,label)

    def recheck(self):
        select_device(ok(self.runner,[self.adb,"devices"],10,"adb devices"),self.serial)

    def confirm_abi(self):
        raw=self._ok(["shell","getprop","ro.product.cpu.abilist"],"ABI property")
        if "arm64-v8a" not in decode(raw).strip().split(","):
            raise QAError("Device ABI arm64-v8a not advertised")

    def install(self,apk,expected):
        self.recheck()
        if apk_hash(apk)!=expected:
            raise QAError("APK changed before install")
        out=self._ok(["install","-r",str(apk)],"install project APK",120)
        if decode(out).strip().splitlines()[-1:]!=["Success"] or apk_hash(apk)!=expected:
            raise QAError("Installation success/exact input not verified")

    def confirm_installed(self,expected):
        path=parse_pm_path(self._ok(["shell","pm","path",PACKAGE],"project package path"))
        if parse_sha_sum(self._ok(["shell","sha256sum",path],"installed APK SHA-256",30),path)!=expected:
            raise QAError("Installed APK digest mismatch")

    def confirm_run_as(self):
        v=decode(self._ok(["shell","run-as",PACKAGE,"id","-u"],"project run-as")).strip()
        if not re.fullmatch(r"\d{4,9}",v) or int(v)<10000:
            raise QAError("App UID not verified (including exit-0 run-as error)")

    def launch(self):
        s=decode(self._ok(["shell","am","start","-W","-n",ACTIVITY],"project launch",30))
        if not re.search(r"(?m)^Status:\s*ok\s*$",s) or not re.search(
                r"(?m)^Activity:\s*org\.dot\.ps2kit/\.MainActivity\s*$",s):
            raise QAError("Launch target/status not verified")

    def _stat(self,path):
        r=self._call(["shell","run-as",PACKAGE,"stat","-c","%i:%s:%Y:%y",path])
        msg=decode(r.out+b"\n"+r.err)
        if (re.search(r"(?i)\bstat:",msg) and path in msg and "No such file or directory" in msg
                and not re.search(r"(?i)run-as:|permission denied|not debuggable",msg)):
            raise MissingReport("Scoped report absent")
        if r.code or r.err.strip():
            raise QAError("Scoped stat failed; not absence")
        return parse_stat(r.out)

    def snapshot(self,mode):
        path=REPORTS[mode][0]
        before=self._stat(path)
        if before[1]<=0:
            raise QAError("Scoped report empty")
        r=self._call(["exec-out","run-as",PACKAGE,"cat",path],25)
        if r.code or r.err.strip() or r.out.lstrip().lower().startswith(
                (b"run-as:",b"cat:",b"error:",b"adb:")):
            raise QAError("Scoped read error, including exit-0 shell error")
        if len(r.out)!=before[1]:
            raise UnstableReport("Report changed size during read")
        unique_json(r.out)
        try:
            after=self._stat(path)
        except MissingReport as exc:
            raise UnstableReport("Report replaced during read") from exc
        if before!=after:
            raise UnstableReport("Report metadata changed during read")
        return Snapshot(*before,digest(r.out),r.out)

    def pid(self):
        s=decode(self._ok(["shell","pidof",PACKAGE],"project PID")).strip()
        if not re.fullmatch(r"[1-9]\d{0,8}",s):
            raise QAError("Expected exactly one running project process")
        return int(s)

    def project_markers(self,mode):
        pid=self.pid()
        raw=decode(self._ok(["logcat",f"--pid={pid}","-d","-t","200","-v","epoch",
                             "-s","PS2Kit:I","*:S"],"scoped PS2Kit log",10))
        if self.pid()!=pid:
            return set()
        tag=REPORTS[mode][1]
        out=set()
        for row in raw.splitlines():
            m=re.search(rf"\b{tag}_RUN_(BEGIN|END) id=([A-Za-z0-9-]{{1,80}})"
                        r"(?: status=([A-Za-z0-9_:-]{1,40}))?\s*$",row)
            if m:
                out.add((m.group(1).lower(),m.group(2),m.group(3)))
        return out

    def sample_pss(self):
        raw=decode(self._ok(["shell","dumpsys","-t","5","meminfo",PACKAGE],"app memory",10))
        return parse_pss_kib(raw)

    def sample_frame_stats(self):
        raw=decode(self._ok(["shell","dumpsys","-t","5","gfxinfo",PACKAGE,"framestats"],
                            "app frame stats",10))
        return parse_framestats(raw)

    def sample_thermal(self):
        raw=decode(self._ok(["shell","dumpsys","-t","5","thermalservice"],"thermal status",10))
        # Retain only status, not raw sensor names or service data.
        return parse_thermal(raw)


def parse_pss_kib(text):
    matches=re.findall(r"(?m)^\s*TOTAL PSS:\s*(\d+)(?:\s|$)",text)
    return int(matches[0]) if len(matches)==1 else None


def parse_thermal(text):
    matches=re.findall(r"(?mi)^\s*Thermal Status:\s*([0-6])(?:\s|$)",text)
    return int(matches[0]) if len(matches)==1 else None


def metrics_ms(values,interval=True):
    """Arithmetic for supplied samples, not a presentation timing claim."""
    if not values:
        return {"count":0,"median_ms":None,"p95_ms":None,"p99_ms":None,
            **({"median_interval_fps":None,"one_percent_low_fps":None} if interval else {})}
    if any(type(v) not in (int,float) or not math.isfinite(v) or v<0 or
           (interval and v<=0) for v in values):
        raise QAError("Invalid metric sample")
    items=sorted(values)
    n=len(items)
    med=(items[(n-1)//2]+items[n//2])/2
    out={"count":n,"median_ms":med,"p95_ms":items[math.ceil(n*.95)-1],
         "p99_ms":items[math.ceil(n*.99)-1]}
    if interval:
        tail=items[-math.ceil(n*.01):]
        out.update(median_interval_fps=1000/med,one_percent_low_fps=1000/(sum(tail)/len(tail)))
    return out


def parse_framestats(text):
    # FrameCompleted - IntendedVsync is rolling app pipeline duration;
    # not presentation interval, GPU time or FPS.
    durations,in_table,header=[],False,None
    for line in text.splitlines():
        line=line.strip()
        if line=="---PROFILEDATA---":
            in_table=not in_table
            header=None
            continue
        if not in_table or not line:
            continue
        cells=line.rstrip(",").split(",")
        if cells[0]=="Flags":
            names=("Flags","IntendedVsync","FrameCompleted")
            if all(s in cells for s in names):
                header=[cells.index(s) for s in names]
            continue
        if header is None or len(cells)<=max(header):
            continue
        try:
            flags,start,end=[int(cells[i]) for i in header]
        except ValueError:
            continue
        if flags==0 and 0<start<end<(1<<63)-1:
            durations.append((end-start)/1e6)
    return {"series":"rolling gfxinfo pipeline duration, not GPU/presentation",
            "status":"AVAILABLE" if durations else "UNAVAILABLE",
            **metrics_ms(durations,False)}



def valid_profile(obj):
    status=obj.get("status")
    target,elapsed=obj.get("target_ms"),obj.get("elapsed_ms")
    if obj.get("schema")!="canvas-diagnostic-v1" or status not in ("timer_completed","interrupted","cancelled"):
        raise QAError("Unknown profile schema or missing explicit outcome")
    if target!=900000 or type(elapsed) not in (int,float) or not math.isfinite(elapsed) or elapsed<0:
        raise QAError("Invalid profile timer")
    if status=="timer_completed" and elapsed<target:
        raise QAError("Premature 15-minute completion")
    if (obj.get("logical_width"),obj.get("logical_height")) not in (
            (854,480),(960,540),(1280,720),(1920,1080)):
        raise QAError("Unexpected logical resolution")
    for key in ("presentation_fps","gpu_timing_ms","touch_to_photon_ms","retail_game_performance"):
        if key not in obj or obj[key] is not None:
            raise QAError("Canvas report claims unmeasured pipeline metrics")
    for key in ("callback_count","draw_count","input_events"):
        if type(obj.get(key)) is not int or obj[key]<0:
            raise QAError("Invalid profile counter")
    for key in ("callback_arrival_interval_ms","draw_arrival_interval_ms",
                "draw_work_elapsed_ms","latest_input_to_draw_begin_ms"):
        s=obj.get(key)
        if not isinstance(s,dict):
            raise QAError("Missing metric series")
        n,k=s.get("count"),s.get("sample_count")
        if (type(n) is not int or type(k) is not int or not 0<=k<=min(n,120000)
                or s.get("approximate_quantiles") is not (n>k)):
            raise QAError("Invalid sample counts")
        vals=[s.get(v) for v in ("median","p95","p99","max","mean")]
        if k==0:
            if any(v is not None for v in vals):
                raise QAError("Empty series must report null")
        elif (any(type(v) not in (int,float) or not math.isfinite(v) or v<0 for v in vals)
              or not vals[0]<=vals[1]<=vals[2]<=vals[3]):
            raise QAError("Invalid profile quantiles")
        if "arrival_interval" in key:
            med,low=s.get("median_fps"),s.get("one_percent_low_fps")
            if k==0:
                if med is not None or low is not None:
                    raise QAError("Empty interval FPS must be null")
            elif (not vals[0]>0 or type(med) not in (int,float) or type(low) not in (int,float)
                  or not math.isfinite(med) or not math.isfinite(low) or min(med,low)<=0
                  or not math.isclose(med,1000/vals[0],rel_tol=2e-5,abs_tol=2e-5)):
                raise QAError("Interval FPS disagrees with median definition")
    if status=="timer_completed" and min(obj["callback_count"],obj["draw_count"])<2:
        raise QAError("Timer elapsed without enough actual diagnostic frames")
    return {"status":status,"elapsed_ms":elapsed,"target_ms":target,
            "logical_resolution":[obj["logical_width"],obj["logical_height"]],
            "callback_arrival_interval_ms":obj["callback_arrival_interval_ms"],
            "draw_arrival_interval_ms":obj["draw_arrival_interval_ms"],
            "presentation_fps":None,"gpu_timing_ms":None,"retail_game_performance":None,
            "claim":"Canvas diagnostic; timer completion is not performance acceptance"}


def oracle_revision_gate(revision,runner=system_runner):
    if not COMMIT.fullmatch(revision):
        raise QAError("Full source revision required")
    exact=decode(ok(runner,["git","rev-parse","--verify",revision+"^{commit}"],10,"source commit")).strip()
    if exact.lower()!=revision.lower():
        raise QAError("Commit mismatch")
    paths=["tests/test_aot_fixtures.py","fixtures/aot"]
    r=runner(["git","diff","--quiet",revision,"--",*paths],10)
    if r.code!=0 or r.err.strip():
        raise QAError("Independent oracle/corpus differs from source revision")
    extra=ok(runner,["git","ls-files","--others","--exclude-standard","--",*paths],10,"untracked oracle check")
    if extra.strip():
        raise QAError("Untracked oracle/corpus files")


def check_oracle(report,revision,runner=system_runner):
    oracle_revision_gate(revision,runner)
    out=ok(runner,[sys.executable,"-B",str(ROOT/"tests/test_aot_fixtures.py"),
                    "--result",str(report)],60,"independent oracle")
    m=re.fullmatch(r"PASS: (\d+) actual fixture states matched independent expected outcomes",decode(out).strip())
    if not m or int(m.group(1))<1:
        raise QAError("Exact Oracle verdict missing")
    return {"semantic_oracle":"PASS","fixture_count":int(m.group(1)),
            "source_revision":revision.lower(),"execution_scope":"authored synthetic fixtures"}


class Evidence:
    def __init__(self):
        base=ROOT/"private"
        for p in (base,base/"device-qa"):
            p.mkdir(exist_ok=True)
            reject_reparse(p)
            if not p.is_dir():
                raise QAError("Private path not directory")
        self.path=base/"device-qa"/(time.strftime("%Y%m%d-%H%M%S",time.gmtime())+"-"+uuid.uuid4().hex[:12])
        self.path.mkdir(exist_ok=False)
        reject_reparse(self.path)

    def put(self,name,contents):
        if not re.fullmatch(r"[a-z0-9_.-]{1,80}",name):
            raise QAError("Unsafe evidence basename")
        p=self.path/name
        with p.open("xb") as f:
            f.write(contents)
        if digest(p.read_bytes())!=digest(contents):
            raise QAError("Evidence readback mismatch")
        return p

    def json(self,name,payload):
        return self.put(name,(json.dumps(payload,indent=2,sort_keys=True,allow_nan=False)+"\n").encode())


def wait_for_fresh(device,mode,baseline,baseline_markers,wait_seconds,
                   *,monotonic=time.monotonic,sleep=time.sleep,announce=print):
    if not 0<wait_seconds<=MAX_WAIT[mode]:
        raise QAError("Wait deadline out of range")
    start=monotonic()
    deadline=start+wait_seconds
    next_sample=start
    samples,started,transient=[],False,0
    announce("BASELINE_READY: manually start the project "+mode+" action now.")
    while monotonic()<deadline:
        try:
            fresh=device.snapshot(mode)
        except (MissingReport,UnstableReport):
            fresh=None
            transient+=1
        if fresh is not None and (baseline is None or fresh.fingerprint!=baseline.fingerprint):
            return fresh,{"start_marker_observed":started,"poll_transient_count":transient,
                "host_wait_seconds":max(0,monotonic()-start),"app_samples":samples}
        now=monotonic()
        if now>=next_sample:
            next_sample=now+(10 if mode=="fixture" else 30)
            try:
                markers=device.project_markers(mode)-baseline_markers
                if any(m[0]=="begin" for m in markers) and not started:
                    started=True
                    announce("START_MARKER_OBSERVED (app-owned log)")
            except QAError:
                pass
            if mode=="profile":
                row={"host_offset_s":round(now-start,3)}
                for key,fn in (("app_pss_kib",device.sample_pss),("thermal_status",device.sample_thermal),
                               ("app_framestats",device.sample_frame_stats)):
                    try:
                        row[key]=fn()
                    except QAError:
                        row[key]=None
                if len(samples)<40:
                    samples.append(row)
        remaining=deadline-monotonic()
        if remaining>0:
            sleep(min(2,remaining))
    raise QAError("No fresh app-owned report by deadline; stale report is not evidence")


def resolve_tools(ns):
    sdk=os.environ.get("ANDROID_SDK_ROOT") or os.environ.get("ANDROID_HOME")
    tools=Path(sdk)/"build-tools"/"35.0.0" if sdk else None
    aapt=ns.aapt2 or (str(tools/"aapt2.exe") if tools else shutil.which("aapt2"))
    jar=ns.apksigner_jar or (tools/"lib"/"apksigner.jar" if tools else None)
    java=ns.java or shutil.which("java")
    if not aapt or not jar or not Path(jar).is_file() or not java:
        raise QAError("Supply official SDK aapt2/apksigner.jar and Java paths")
    return aapt,java,Path(jar)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mode",choices=("verify-apk","fixture","profile"),required=True)
    p.add_argument("--apk",type=Path,required=True)
    p.add_argument("--sha256",required=True)
    p.add_argument("--revision",help="Full source SHA for independent oracle")
    p.add_argument("--allow-device",action="store_true",help="Confirm current user's device authorization")
    p.add_argument("--install",action="store_true",help="Update only org.dot.ps2kit")
    p.add_argument("--launch",action="store_true",help="Launch only org.dot.ps2kit")
    p.add_argument("--adb")
    p.add_argument("--expected-serial",help="Local serial constraint; not logged")
    p.add_argument("--aapt2")
    p.add_argument("--apksigner-jar",type=Path)
    p.add_argument("--java")
    p.add_argument("--wait-seconds",type=float)
    ns=p.parse_args(argv)
    summary={"mode":ns.mode,"status":"NOT_RUN","retail_game_compatibility":"NOT_TESTED"}
    evidence=None
    try:
        if ns.mode!="verify-apk" and not ns.allow_device:
            raise QAError("Live QA requires --allow-device and current user authorization")
        if ns.mode=="verify-apk" and (ns.install or ns.launch):
            raise QAError("Offline verify-apk cannot install or launch")
        apk=local_apk(ns.apk)
        aapt,java,jar=resolve_tools(ns)
        summary["apk"]=verify_apk(apk,ns.sha256,aapt,java,jar)
        if ns.mode=="verify-apk":
            summary["status"]="PASS_OFFLINE_STRUCTURE_ONLY"
            print(json.dumps(summary,sort_keys=True))
            return 0
        if not ns.revision:
            raise QAError("Live QA requires exact --revision")
        oracle_revision_gate(ns.revision)
        evidence=Evidence()
        adb=ns.adb or shutil.which("adb")
        if not adb:
            raise QAError("Supply official platform-tools adb path")
        device=Device(adb,ns.expected_serial)
        device.confirm_abi()
        if ns.install:
            device.install(apk,summary["apk"]["sha256"])
        summary["install_command"]="SUCCESS" if ns.install else "NOT_REQUESTED"
        device.confirm_installed(summary["apk"]["sha256"])
        summary["installed_apk_sha256_match"]=True
        device.confirm_run_as()
        if ns.launch:
            device.launch()
        summary["launch_command"]="STATUS_OK_NOT_EXECUTION" if ns.launch else "NOT_REQUESTED"
        try:
            baseline=device.snapshot(ns.mode)
        except MissingReport:
            baseline=None
        try:
            markers=device.project_markers(ns.mode)
        except QAError:
            markers=set()
        summary["baseline_exists"]=baseline is not None
        summary["baseline_sha256"]=baseline.sha256 if baseline else None
        fresh,wait=wait_for_fresh(device,ns.mode,baseline,markers,
            ns.wait_seconds if ns.wait_seconds is not None else MAX_WAIT[ns.mode],
            announce=lambda s:print(s,flush=True))
        device.recheck()
        device.confirm_installed(summary["apk"]["sha256"])
        summary["fresh_report"]={"bytes":fresh.size,"sha256":fresh.sha256,
            "metadata_changed_or_previously_absent":True,**wait}
        raw=evidence.put("actual-"+ns.mode+".json",fresh.data)
        if ns.mode=="fixture":
            summary.update(check_oracle(raw,ns.revision))
            summary["status"]="PASS_NATIVE_FIXTURE_ORACLE"
        else:
            summary["profile"]=valid_profile(unique_json(fresh.data))
            summary["status"]={"timer_completed":"DIAGNOSTIC_TIMER_COMPLETED",
                "interrupted":"DIAGNOSTIC_INTERRUPTED","cancelled":"DIAGNOSTIC_CANCELLED"}[summary["profile"]["status"]]
        evidence.json("result.json",summary)
        print(json.dumps({"status":summary["status"],"evidence":evidence.path.name,
                          "bytes":fresh.size,"sha256":fresh.sha256,
                          "fixture_count":summary.get("fixture_count")},sort_keys=True))
        return 0 if summary["status"] in ("PASS_NATIVE_FIXTURE_ORACLE","DIAGNOSTIC_TIMER_COMPLETED") else 3
    except KeyboardInterrupt:
        summary.update(status="HARNESS_CANCELLED",error="Host stopped waiting; app untouched")
        exit_code=3
    except (QAError,OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as exc:
        summary.update(status="BLOCKED_OR_FAILED",error=str(exc) if isinstance(exc,QAError) else type(exc).__name__)
        exit_code=2
    if evidence:
        evidence.json("result.json",summary)
    print(json.dumps({"status":summary["status"],"error":summary.get("error"),
                      "evidence":evidence.path.name if evidence else None},sort_keys=True))
    return exit_code


if __name__=="__main__":
    sys.exit(main())
