"""Explicit, bounded, read-only phone ISO metadata inspection over ADB.

No device/file discovery beyond verifying exactly one ADB device. No ISO copy,
extraction, writes, hashing, upload, or application interaction.
"""
import argparse
import json
import re
import shlex
import subprocess

try:
    from .inspect_iso import SECTOR, MAX_METADATA_BYTES, inspect_stream
except ImportError:
    from inspect_iso import SECTOR, MAX_METADATA_BYTES, inspect_stream

ROOT = "/storage/emulated/0/gt4-native/game/"
MAX_SECTORS_PER_REQUEST = 128
MAX_TRANSPORT_BYTES = MAX_METADATA_BYTES
MAX_REQUESTS = 512
TIMEOUT_SECONDS = 30


def validate_path(path):
    # One explicitly named direct child, never a glob, a traversal or another path.
    if not isinstance(path, str) or not path.startswith(ROOT):
        raise ValueError("Specify an exact ISO path under the authorized game directory")
    filename = path[len(ROOT):]
    if (not filename or len(filename.encode("utf-8"))>255 or
            filename in (".","..") or any(x in filename for x in ("/","\\","*","?","[","]")) or
            any(ord(c)<32 or ord(c)==127 for c in filename) or
            not filename.lower().endswith(".iso")):
        raise ValueError("Only an exact direct-child ISO filename is supported")
    return path


def adb_command(args):
    result = subprocess.run(args, capture_output=True, timeout=TIMEOUT_SECONDS, check=False)
    if result.returncode:
        raise OSError("ADB exited {}: {}".format(result.returncode,
                     result.stderr.decode("utf-8", "replace").strip()))
    return result.stdout


def one_device(adb, expected=None, runner=adb_command):
    lines = runner([adb,"devices"]).decode("utf-8","strict").splitlines()
    if not lines or lines[0].strip()!="List of devices attached":
        raise ValueError("Unexpected ADB devices output")
    entries=[line.split() for line in lines[1:] if line.strip()]
    if len(entries)!=1 or len(entries[0])!=2 or entries[0][1]!="device":
        raise ValueError("Exactly one connected and authorized ADB device is required")
    device=entries[0][0]
    if not re.fullmatch(r"[A-Za-z0-9_.:-]+",device):
        raise ValueError("Unexpected ADB device identifier")
    if expected is not None and device!=expected:
        raise ValueError("Connected ADB device does not match the explicit device identifier")
    return device


class AdbMetadataStream:
    """Minimal seek/read implementation; finite aligned dd requests, no writes."""
    def __init__(self, adb, serial, path, runner=adb_command):
        self.adb,self.serial,self.runner=adb,serial,runner
        self.path=validate_path(path)
        self.quoted=shlex.quote(self.path)
        self.initial=self.stat_snapshot()
        self.size=self.initial[0]
        self.position=self.transport_bytes=self.requests=0
        if not self.size or self.size % SECTOR:
            raise ValueError("Only complete 2048-byte logical-block image supported")

    def command(self, command):
        return self.runner([self.adb,"-s",self.serial,"exec-out",command])

    def stat_snapshot(self):
        # A regular file at the exact path, never a final-component symlink.
        out=self.command("test -f {p} && test ! -L {p} && stat -c '%s %i %Y %y' {p}".format(p=self.quoted))
        raw=out.decode("utf-8","strict").strip()
        match=re.fullmatch(r"([0-9]+) ([0-9]+) (-?[0-9]+) ([^\r\n]+)",raw)
        if not match:
            raise ValueError("Unexpected regular-file stat metadata")
        return int(match[1]),int(match[2]),int(match[3]),match[4]

    def seek(self, offset):
        if not isinstance(offset,int) or not 0<=offset<=self.size:
            raise ValueError("ADB metadata seek outside image")
        self.position=offset

    def read(self, length):
        if not isinstance(length,int) or length<0 or self.position+length>self.size:
            raise ValueError("ADB metadata read outside image")
        if length==0:
            return b""
        begin=self.position//SECTOR
        end=(self.position+length+SECTOR-1)//SECTOR
        amount=(end-begin)*SECTOR
        requests=(end-begin+MAX_SECTORS_PER_REQUEST-1)//MAX_SECTORS_PER_REQUEST
        if (self.transport_bytes+amount>MAX_TRANSPORT_BYTES or
                self.requests+requests>MAX_REQUESTS):
            raise ValueError("ADB metadata transport budget exceeded")
        chunks=[]
        for i in range(begin,end,MAX_SECTORS_PER_REQUEST):
            count=min(MAX_SECTORS_PER_REQUEST,end-i)
            # 'if' and bounded read count only. stdout holds sector bytes transiently.
            self.requests+=1
            self.transport_bytes+=count*SECTOR
            data=self.command("dd if={} bs={} skip={} count={} 2>/dev/null".format(
                self.quoted,SECTOR,i,count))
            if len(data)!=count*SECTOR:
                raise ValueError("ADB metadata sector read returned an unexpected byte count")
            chunks.append(data)
        offset=self.position-begin*SECTOR
        self.position+=length
        return b"".join(chunks)[offset:offset+length]

    def verify_unchanged(self):
        if self.stat_snapshot()!=self.initial:
            raise ValueError("Phone ISO changed during inspection")


def inspect_phone(path, *, adb="adb", device=None, expected_serial=None,
                  expected_region=None, primary_only=False, runner=adb_command):
    # Validate before any device command.
    validate_path(path)
    serial=one_device(adb,device,runner)
    reader=AdbMetadataStream(adb,serial,path,runner)
    result=inspect_stream(reader,reader.size,expected_serial,expected_region,primary_only=primary_only)
    reader.verify_unchanged()
    result["transport"]={"type":"adb_bounded_metadata","sector_bytes":reader.transport_bytes,
                         "sector_requests":reader.requests}
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--path",required=True,help="exact authorized ISO file path")
    parser.add_argument("--adb",default="adb")
    parser.add_argument("--device",help="optional explicit ADB device identifier (still exactly one allowed)")
    parser.add_argument("--expected-serial")
    parser.add_argument("--expected-region")
    parser.add_argument("--primary-metadata-only",action="store_true")
    args=parser.parse_args()
    try:
        out=inspect_phone(args.path,adb=args.adb,device=args.device,
                          expected_serial=args.expected_serial,expected_region=args.expected_region,
                          primary_only=args.primary_metadata_only)
        print(json.dumps(out,indent=2))
        if out["serial_match"] is False or out["region_match"] is False:
            parser.exit(3,"ISO inspection completed but expected metadata mismatch\n")
    except (OSError,ValueError,subprocess.SubprocessError) as exc:
        parser.exit(2,f"Phone ISO inspection failed: {exc}\n")
