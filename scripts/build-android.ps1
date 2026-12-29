[CmdletBinding()]
param([string]$SdkRoot=$env:ANDROID_SDK_ROOT,[string]$JavaRoot=$env:JAVA_HOME)
Set-StrictMode -Version Latest
$ErrorActionPreference='Stop'
$root=(Resolve-Path (Join-Path $PSScriptRoot '..')).Path
if (-not $SdkRoot) {$SdkRoot=$env:ANDROID_HOME}
if (-not $SdkRoot -or -not $JavaRoot) {throw 'ANDROID_SDK_ROOT (or ANDROID_HOME) and JAVA_HOME required'}
$tools=Join-Path $SdkRoot 'build-tools\35.0.0'
$ndk=Join-Path $root 'toolchains\android-ndk-r28c'
$llvm=Join-Path $ndk 'toolchains\llvm\prebuilt\windows-x86_64\bin'
$jar=Join-Path $SdkRoot 'platforms\android-35\android.jar'
if ((Get-Content -LiteralPath (Join-Path $ndk 'source.properties') -Raw) -notmatch '(?m)^Pkg\.Revision\s*=\s*28\.2\.13676358\s*$'){throw 'Wrong NDK revision'}
if ((Get-Content -LiteralPath (Join-Path $tools 'source.properties') -Raw) -notmatch '(?m)^Pkg\.Revision\s*=\s*35\.0\.0\s*$'){throw 'Wrong SDK build tools revision'}
$clang=Join-Path $llvm 'clang++.exe'
$readelf=Join-Path $llvm 'llvm-readelf.exe'
$objdump=Join-Path $llvm 'llvm-objdump.exe'
$javac=Join-Path $JavaRoot 'bin\javac.exe'
$keytool=Join-Path $JavaRoot 'bin\keytool.exe'
$jarTool=Join-Path $JavaRoot 'bin\jar.exe'
$aapt=Join-Path $tools 'aapt2.exe'
$d8=Join-Path $tools 'd8.bat'
$zipalign=Join-Path $tools 'zipalign.exe'
$signer=Join-Path $tools 'apksigner.bat'
$app=Join-Path $root 'android\app\src\main'
$manifest=Join-Path $app 'AndroidManifest.xml'
$generated=Join-Path $root 'generated\aot\aot_suite.cpp'
$bridge=Join-Path $root 'android\native\jni_bridge.cpp'
$pack=Join-Path $root 'scripts\package_apk.py'
foreach($path in @($jar,$clang,$readelf,$objdump,$javac,$keytool,$jarTool,$aapt,$d8,$zipalign,$signer,$manifest,$generated,$bridge,$pack)) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {throw "Missing required file: $path"}
}
$javaSrc=@(Get-ChildItem -LiteralPath (Join-Path $app 'java') -Recurse -File -Filter '*.java' | Sort-Object FullName | ForEach-Object FullName)
if ($javaSrc.Count -eq 0){throw 'No Java source'}
$buildBase=Join-Path $root 'build-tools'
New-Item -ItemType Directory -Path $buildBase -Force | Out-Null
$out=Join-Path $buildBase ("android-"+(Get-Date -Format 'yyyyMMdd-HHmmss-fff'))
New-Item -ItemType Directory -Path $out | Out-Null
$log=Join-Path $out 'build.log'
function Run([string]$program,[string[]]$argv) {
    ("RUN "+$program+" "+($argv -join ' ')) | Add-Content -LiteralPath $log
    & $program @argv 2>&1 | Tee-Object -FilePath $log -Append | Out-Host
    if ($LASTEXITCODE -ne 0) {throw "$program exit $LASTEXITCODE (log: $log)"}
}
$lib=Join-Path $out 'libps2kit.so'
Run $clang @('--target=aarch64-linux-android28','-std=c++17','-O2','-shared','-fPIC','-fno-omit-frame-pointer','-static-libstdc++','-Wl,--no-undefined','-Wl,-z,max-page-size=16384','-o',$lib,'-I',(Split-Path -Parent $generated),'-I',(Join-Path $root 'runtime'),$bridge,$generated,'-llog','-landroid','-lEGL','-lGLESv2')
$elfHeader=@(& $readelf '-h' $lib 2>&1)
$elfHeader | Add-Content -LiteralPath $log
if($LASTEXITCODE -ne 0 -or ($elfHeader -join ' ') -notmatch 'Machine:\s+AArch64' -or ($elfHeader -join ' ') -notmatch 'Class:\s+ELF64'){throw 'Expected ELF64 AArch64 native library'}
& $readelf '-d' '-l' $lib | Set-Content -LiteralPath (Join-Path $out 'native-readelf.txt') -Encoding utf8
if($LASTEXITCODE -ne 0){throw 'readelf failed'}
& $objdump '-d' $lib | Set-Content -LiteralPath (Join-Path $out 'native-disassembly.txt') -Encoding utf8
if($LASTEXITCODE -ne 0){throw 'objdump failed'}
$classes=Join-Path $out 'classes'
$dex=Join-Path $out 'dex'
$rgen=Join-Path $out 'generated-r'
New-Item -ItemType Directory -Path $classes,$dex,$rgen | Out-Null
$apkBase=Join-Path $out 'base.apk'
$linkArgs=@('link','--manifest',$manifest,'-I',$jar,'--min-sdk-version','28','--target-sdk-version','35','--java',$rgen,'-o',$apkBase)
$res=Join-Path $app 'res'
if(Test-Path -LiteralPath $res -PathType Container){
    $resZip=Join-Path $out 'compiled-res.zip'
    Run $aapt @('compile','--dir',$res,'-o',$resZip)
    $linkArgs+=@('-R',$resZip)
}
Run $aapt $linkArgs
$javaSrc+=@(Get-ChildItem -LiteralPath $rgen -Recurse -File -Filter '*.java' | Sort-Object FullName | ForEach-Object FullName)
Run $javac (@('-encoding','UTF-8','-source','8','-target','8','-classpath',$jar,'-d',$classes)+$javaSrc)
$classJar=Join-Path $out 'classes.jar'
Run $jarTool @('cf',$classJar,'-C',$classes,'.')
Run $d8 @('--release','--min-api','28','--lib',$jar,'--output',$dex,$classJar)
$unsigned=Join-Path $out 'unsigned.apk'
Run 'python' @($pack,$apkBase,$dex,$lib,$unsigned)
$aligned=Join-Path $out 'aligned.apk'
Run $zipalign @('-P','16','-f','4',$unsigned,$aligned)
$keys=Join-Path $root 'build-tools\private'
New-Item -ItemType Directory -Path $keys -Force | Out-Null
$keystore=Join-Path $keys 'debug.keystore'
# Local debug key only. build-tools excluded from version control.
if(-not (Test-Path -LiteralPath $keystore -PathType Leaf)) {
    Run $keytool @('-genkeypair','-noprompt','-keystore',$keystore,'-storepass','android','-alias','androiddebugkey','-keypass','android','-keyalg','RSA','-keysize','2048','-validity','10000','-dname','CN=Android Debug,O=Android,C=US')
}
$apk=Join-Path $out 'ps2kit-arm64-debug.apk'
Run $signer @('sign','--ks',$keystore,'--ks-key-alias','androiddebugkey','--ks-pass','pass:android','--key-pass','pass:android','--out',$apk,$aligned)
Run $signer @('verify','--verbose','--print-certs',$apk)
Run $zipalign @('-c','-P','16','4',$apk)
Run $aapt @('dump','badging',$apk)
Run 'python' @($pack,'--verify',$apk)
Run 'python' @((Join-Path $root 'tests\verify_arm64.py'),'--apk',$apk)
"APK=$apk SHA256=$((Get-FileHash -LiteralPath $apk -Algorithm SHA256).Hash)" | Tee-Object -FilePath $log -Append
"LIB=$lib SHA256=$((Get-FileHash -LiteralPath $lib -Algorithm SHA256).Hash)" | Tee-Object -FilePath $log -Append
