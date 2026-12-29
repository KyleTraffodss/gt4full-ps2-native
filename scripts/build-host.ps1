[CmdletBinding()]
param([string]$Revision='87c83b721182045d78af1b6395c752734e341717')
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
    # Restrict the snapshot to tracked synthetic inputs, translator, runner and independent oracle.
    Run 'git' @('archive','--format=zip',"--output=$archive",$Revision,'tools/build_aot_fixture.py','tools/aot_translate.py','runtime/aot','runtime/host_runner.cpp','fixtures/aot','tests/test_aot_fixtures.py')
    $extractCode=@"
import pathlib,re,stat,sys,zipfile
zpath,dest=map(pathlib.Path,sys.argv[1:])
if dest.exists(): raise SystemExit("snapshot destination exists")
with zipfile.ZipFile(zpath) as z:
    infos=z.infolist()
    if not infos or len(infos)>10000 or sum(x.file_size for x in infos)>25*1024*1024: raise SystemExit("snapshot budget")
    seen=set()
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
        if not x.is_dir() and not (name in {"tools/build_aot_fixture.py","tools/aot_translate.py","runtime/host_runner.cpp","tests/test_aot_fixtures.py"} or name.startswith("runtime/aot/") or (name.startswith("fixtures/aot/") and name.endswith(".json"))): raise SystemExit("non-allowlisted snapshot file")
    if z.testzip() is not None: raise SystemExit("snapshot CRC failure")
    dest.mkdir()
    z.extractall(dest)
print("snapshot entries:",len(infos))
"@
    Run 'python' @('-B','-c',$extractCode,$archive,$snapshot)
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
        $runner=Join-Path $snapshot 'runtime\host_runner.cpp'
        $exe=Join-Path $out 'ps2kit-host.exe'
        Run $compiler @('-std=c++17','-O2','-Wall','-Wextra','-static','-Wl,--no-insert-timestamp','-o',$exe,$runner,$generated)
        $headers=@(& $readobj '--file-headers' '--coff-imports' $exe 2>&1)
        if($LASTEXITCODE -ne 0 -or ($headers -join ' ') -notmatch 'IMAGE_FILE_MACHINE_AMD64'){throw 'Host binary is not verified AMD64 PE/COFF.'}
        $headers | Set-Content -LiteralPath (Join-Path $out 'native-pe-headers.txt') -Encoding utf8
        $result=Join-Path $out 'native-report.json'
        $stderr=Join-Path $out 'native-stderr.txt'
        # Preserve exact stdout bytes and exit code; no PowerShell redirection/re-encoding.
        $runCode=@"
import pathlib,subprocess,sys
exe,report,err=sys.argv[1:]
r=subprocess.run([exe],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=60,check=False)
if len(r.stdout)>4*1024*1024 or len(r.stderr)>1024*1024: raise SystemExit("native output budget exceeded")
with open(report,"xb") as f: f.write(r.stdout)
with open(err,"xb") as f: f.write(r.stderr)
print("native exit:",r.returncode,"stdout bytes:",len(r.stdout),"stderr bytes:",len(r.stderr))
sys.exit(r.returncode)
"@
        Run 'python' @('-B','-c',$runCode,$exe,$result,$stderr)
        Run 'python' @('-B','tests/test_aot_fixtures.py','--result',$result)
        $evidence=[ordered]@{
            revision=$Revision; target=$triple; executableMachine='AMD64 PE/COFF';
            snapshotSHA256=(Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash;
            generatedSourceSHA256=(Get-FileHash -LiteralPath $generated -Algorithm SHA256).Hash;
            executableSHA256=(Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash;
            reportSHA256=(Get-FileHash -LiteralPath $result -Algorithm SHA256).Hash;
            semanticOracle='PASS'; nativeExecution='PASS on Windows x86_64'; arm64Execution='NOT ESTABLISHED BY HOST TEST'; titleCompatibility='NOT TESTED'
        }
        $evidence | ConvertTo-Json -Depth 3 | Set-Content -LiteralPath (Join-Path $out 'host-evidence.json') -Encoding utf8
        Write-Output ("HOST_EVIDENCE="+(Join-Path $out 'host-evidence.json'))
        $evidence | ConvertTo-Json -Depth 3
    } finally { Pop-Location }
} finally { Pop-Location }