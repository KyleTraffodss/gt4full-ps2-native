[CmdletBinding()]
param([string]$Revision)
Set-StrictMode -Version Latest
$ErrorActionPreference='Stop'
if ($Revision -notmatch '^[0-9a-f]{40}$') { throw 'Pass a full pinned 40-character lowercase Git commit SHA.' }
$root=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
Push-Location -LiteralPath $root
try {
    $gitRoot=(& git rev-parse --show-toplevel).Trim()
    if ($LASTEXITCODE -ne 0 -or (Resolve-Path -LiteralPath $gitRoot).Path -ne $root) { throw 'Unexpected Git root.' }
    $commit=(& git rev-parse --verify "$Revision^{commit}").Trim()
    if ($LASTEXITCODE -ne 0 -or $commit -cne $Revision) { throw 'Requested commit unavailable.' }
    $compilerRoot=Join-Path $root 'toolchains\host-only\llvm-mingw-20261020-ucrt-x86_64'
    $compiler=Join-Path $compilerRoot 'bin\x86_64-w64-mingw32-clang++.exe'
    $readobj=Join-Path $compilerRoot 'bin\llvm-readobj.exe'
    foreach ($path in @($compiler,$readobj)) { if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { throw "Missing pinned host tool: $path" } }
    $base=Join-Path $root 'build-tools'
    if (-not (Test-Path -LiteralPath $base)) { New-Item -ItemType Directory -Path $base | Out-Null }
    if ((Get-Item -LiteralPath $base).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Build output root is a reparse point.' }
    $out=Join-Path $base ("host-"+(Get-Date -Format 'yyyyMMdd-HHmmss-fff')+"-"+$Revision.Substring(0,8))
    if (Test-Path -LiteralPath $out) { throw 'Fresh output directory already exists.' }
    New-Item -ItemType Directory -Path $out | Out-Null
    $log=Join-Path $out 'build.log'
    function Run([string]$program,[string[]]$argv) {
        ("RUN "+$program+" "+($argv -join ' ')) | Add-Content -LiteralPath $log
        & $program @argv 2>&1 | Tee-Object -FilePath $log -Append | Out-Host
        if ($LASTEXITCODE -ne 0) { throw "$program exit $LASTEXITCODE (log: $log)" }
    }
    $archive=Join-Path $out 'source-snapshot.zip'
    $snapshot=Join-Path $out 'snapshot'
    # Restrict the snapshot to exact tracked synthetic inputs and native source dependencies.
    $snapshotFiles=@(
        'tools/synthetic_boot.py','runtime/boot/disc.hpp','runtime/boot/disc.cpp',
        'tools/build_aot_fixture.py','tools/aot_translate.py','runtime/aot/runtime_preamble.inc',
        'runtime/host_runner.cpp','tests/test_aot_fixtures.py',
        'runtime/hle/services.hpp','runtime/hle/services.cpp',
        'runtime/hle/guest_bridge.hpp','runtime/hle/guest_bridge.cpp',
        'runtime/graphics/gs_state.hpp','runtime/graphics/gs_state.cpp',
        'runtime/graphics/soft_raster.hpp','runtime/graphics/soft_raster.cpp',
        'runtime/graphics/gif_packet.hpp','runtime/graphics/gif_packet.cpp'
    )
    Run 'git' (@('-c','core.autocrlf=false','archive','--format=zip',"--output=$archive",$Revision)+$snapshotFiles+@('fixtures/aot'))
    $extractCode=@"
import pathlib,re,stat,sys,zipfile
zpath,dest=map(pathlib.Path,sys.argv[1:])
if dest.exists(): raise SystemExit("snapshot destination exists")
required={
    "tools/synthetic_boot.py","runtime/boot/disc.hpp","runtime/boot/disc.cpp",
    "tools/build_aot_fixture.py","tools/aot_translate.py","runtime/aot/runtime_preamble.inc",
    "runtime/host_runner.cpp","tests/test_aot_fixtures.py",
    "runtime/hle/services.hpp","runtime/hle/services.cpp",
    "runtime/hle/guest_bridge.hpp","runtime/hle/guest_bridge.cpp",
    "runtime/graphics/gs_state.hpp","runtime/graphics/gs_state.cpp",
    "runtime/graphics/soft_raster.hpp","runtime/graphics/soft_raster.cpp",
    "runtime/graphics/gif_packet.hpp","runtime/graphics/gif_packet.cpp",
}
allowed_dirs={"tools","tests","runtime","runtime/aot","runtime/boot","runtime/hle","runtime/graphics","fixtures","fixtures/aot"}
with zipfile.ZipFile(zpath) as z:
    infos=z.infolist()
    if not infos or len(infos)>10000 or sum(x.file_size for x in infos)>25*1024*1024: raise SystemExit("snapshot budget")
    seen=set()
    files=set()
    for x in infos:
        name=x.filename
        if x.orig_filename!=name or name.startswith("/") or "\\" in name or not name: raise SystemExit("unsafe snapshot name")
        parts=name.rstrip("/").split("/")
        if any(not re.fullmatch(r"[A-Za-z0-9_.-]+",p) or p in (".","..") for p in parts): raise SystemExit("unsafe snapshot path")
        key=name.rstrip("/").casefold()
        if key in seen: raise SystemExit("duplicate snapshot path")
        seen.add(key)
        mode=stat.S_IFMT(x.external_attr>>16)
        if mode not in (0,stat.S_IFREG,stat.S_IFDIR): raise SystemExit("nonregular archive member")
        if x.is_dir():
            if name.rstrip("/") not in allowed_dirs: raise SystemExit("non-allowlisted snapshot directory")
        else:
            if name not in required and not re.fullmatch(r"fixtures/aot/[A-Za-z0-9_.-]+[.]json",name): raise SystemExit("non-allowlisted snapshot file")
            files.add(name)
    if not required <= files: raise SystemExit("required snapshot file missing")
    if not files-required: raise SystemExit("snapshot fixtures missing")
    if z.testzip() is not None: raise SystemExit("snapshot CRC failure")
    dest.mkdir()
    z.extractall(dest)
print("snapshot entries:",len(infos))
"@
    Run 'python' @('-B','-c',$extractCode,$archive,$snapshot)
    # Compare each extracted regular file against its exact committed Git blob.
    # Archive conversion or export-substitution must not alter pinned source bytes.
    $verifySnapshotCode=@"
import hashlib,pathlib,re,subprocess,sys
dest,repo,rev=pathlib.Path(sys.argv[1]),sys.argv[2],sys.argv[3]
paths=sys.argv[4:]
tree=subprocess.run(["git","-C",repo,"ls-tree","-r","-z",rev,"--",*paths],capture_output=True,check=True).stdout
expected={}
for entry in tree.split(b"\0"):
    if not entry: continue
    meta,name=entry.split(b"\t",1)
    mode,kind,oid=meta.split()
    name=name.decode("ascii")
    if mode not in (b"100644",b"100755") or kind!=b"blob" or not re.fullmatch(rb"[0-9a-f]{40}",oid) or name in expected: raise SystemExit("nonregular or invalid pinned tree member")
    expected[name]=oid.decode("ascii")
actual={}
for p in dest.rglob("*"):
    if p.is_symlink() or getattr(p,"is_junction",lambda:False)(): raise SystemExit("nonregular extracted snapshot path")
    if not p.is_file(): continue
    name=p.relative_to(dest).as_posix()
    raw=p.read_bytes()
    actual[name]=hashlib.sha1(b"blob %d\0"%len(raw)+raw,usedforsecurity=False).hexdigest()
if not expected or expected.keys()!=actual.keys(): raise SystemExit("pinned snapshot inventory mismatch")
for name,oid in expected.items():
    if actual[name]!=oid: raise SystemExit("pinned snapshot blob mismatch: "+name)
print("pinned snapshot blobs verified:",len(expected))
"@
    Run 'python' (@('-B','-c',$verifySnapshotCode,$snapshot,$root,$Revision)+$snapshotFiles+@('fixtures/aot'))
    "REVISION=$Revision" | Add-Content -LiteralPath $log
    "SNAPSHOT_SHA256=$((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash)" | Add-Content -LiteralPath $log
    Run $compiler @('--version')
    $triple=(& $compiler '-dumpmachine').Trim()
    if($LASTEXITCODE -ne 0 -or $triple -notmatch '^x86_64-w64-(windows-gnu|mingw32)$') { throw "Wrong host compiler target: $triple" }
    "HOST_TARGET=$triple" | Add-Content -LiteralPath $log
    Push-Location -LiteralPath $snapshot
    try {
        Run 'python' @('-B','tools/build_aot_fixture.py','--fixtures','fixtures/aot','--out','generated/aot')
        Run 'python' @('-B','tools/aot_translate.py','--input-dir','generated/aot','--out','generated/aot')
        $generated=Join-Path $snapshot 'generated\aot\aot_suite.cpp'
        $runtime=Join-Path $snapshot 'runtime'
        $runner=Join-Path $runtime 'host_runner.cpp'
        $hleServices=Join-Path $runtime 'hle\services.cpp'
        $hleGuestBridge=Join-Path $runtime 'hle\guest_bridge.cpp'
        $gsState=Join-Path $runtime 'graphics\gs_state.cpp'
        $softRaster=Join-Path $runtime 'graphics\soft_raster.cpp'
        $discBoot=Join-Path $runtime 'boot\disc.cpp'
        $gifPacket=Join-Path $runtime 'graphics\gif_packet.cpp'
        $exe=Join-Path $out 'ps2kit-host.exe'
        Run $compiler @('-std=c++17','-O2','-Wall','-Wextra','-static','-Wl,--no-insert-timestamp','-I',$runtime,'-o',$exe,$runner,$generated,$hleServices,$hleGuestBridge,$gsState,$softRaster,$gifPacket,$discBoot)
        $headers=@(& $readobj '--file-headers' '--coff-imports' $exe 2>&1)
        if($LASTEXITCODE -ne 0 -or ($headers -join ' ') -notmatch 'IMAGE_FILE_MACHINE_AMD64'){throw 'Host binary is not verified AMD64 PE/COFF.'}
        $headers | Set-Content -LiteralPath (Join-Path $out 'native-pe-headers.txt') -Encoding utf8
        $result=Join-Path $out 'native-report.json'
        Run 'python' @('-B','tests/test_aot_fixtures.py','--native',$exe)
        $legacyHash=$null
        if(Test-Path -LiteralPath $result){
            Run 'python' @('-B','tests/test_aot_fixtures.py','--result',$result)
            $legacyHash=(Get-FileHash -LiteralPath $result -Algorithm SHA256).Hash
        }
        $evidence=[ordered]@{
            revision=$Revision; target=$triple; executableMachine='AMD64 PE/COFF';
            snapshotSHA256=(Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash;
            generatedSourceSHA256=(Get-FileHash -LiteralPath $generated -Algorithm SHA256).Hash;
            executableSHA256=(Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash;
            reportSHA256=$legacyHash;
            shardManifestSHA256=(Get-FileHash -LiteralPath (Join-Path $out 'shards.json') -Algorithm SHA256).Hash;
            semanticOracle='PASS'; nativeExecution='PASS on Windows x86_64'; arm64Execution='NOT ESTABLISHED BY HOST TEST'; titleCompatibility='NOT TESTED'
        }
        $evidence | ConvertTo-Json -Depth 3 | Set-Content -LiteralPath (Join-Path $out 'host-evidence.json') -Encoding utf8
        Write-Output ("HOST_EVIDENCE="+(Join-Path $out 'host-evidence.json'))
        $evidence | ConvertTo-Json -Depth 3
    } finally { Pop-Location }
} finally { Pop-Location }