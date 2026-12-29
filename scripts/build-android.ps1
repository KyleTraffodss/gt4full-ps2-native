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
$bootBuilder=Join-Path $root 'tools\synthetic_boot.py'
$discBoot=Join-Path $root 'runtime\boot\disc.cpp'
$discBootHeader=Join-Path $root 'runtime\boot\disc.hpp'
$fixtureBuilder=Join-Path $root 'tools\build_aot_fixture.py'
$translator=Join-Path $root 'tools\aot_translate.py'
$fixtures=Join-Path $root 'fixtures\aot'
$bridge=Join-Path $root 'android\native\jni_bridge.cpp'
$gpuTimer=Join-Path $root 'android\native\gpu_timer.cpp'
$gpuTimerRing=Join-Path $root 'android\native\gpu_timer_ring.h'
$hleBridge=Join-Path $root 'android\native\hle_bridge.cpp'
$hleServices=Join-Path $root 'runtime\hle\services.cpp'
$hleServicesHeader=Join-Path $root 'runtime\hle\services.hpp'
$hleGuestBridge=Join-Path $root 'runtime\hle\guest_bridge.cpp'
$hleGuestBridgeHeader=Join-Path $root 'runtime\hle\guest_bridge.hpp'
$gsState=Join-Path $root 'runtime\graphics\gs_state.cpp'
$gsStateHeader=Join-Path $root 'runtime\graphics\gs_state.hpp'
$softRaster=Join-Path $root 'runtime\graphics\soft_raster.cpp'
$softRasterHeader=Join-Path $root 'runtime\graphics\soft_raster.hpp'
$gifPacket=Join-Path $root 'runtime\graphics\gif_packet.cpp'
$gifPacketHeader=Join-Path $root 'runtime\graphics\gif_packet.hpp'
$runtimePreamble=Join-Path $root 'runtime\aot\runtime_preamble.inc'
$hleSelftest=Join-Path $root 'runtime\hle\selftest.cpp'
$hleSelftestHeader=Join-Path $root 'runtime\hle\selftest.hpp'
$pack=Join-Path $root 'scripts\package_apk.py'
foreach($path in @($jar,$clang,$readelf,$objdump,$javac,$keytool,$jarTool,$aapt,$d8,$zipalign,$signer,$manifest,$bootBuilder,$discBoot,$discBootHeader,$fixtureBuilder,$translator,$bridge,$gpuTimer,$gpuTimerRing,$hleBridge,$hleServices,$hleServicesHeader,$hleGuestBridge,$hleGuestBridgeHeader,$gsState,$gsStateHeader,$softRaster,$softRasterHeader,$gifPacket,$gifPacketHeader,$runtimePreamble,$hleSelftest,$hleSelftestHeader,$pack)) {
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
# From authored fixtures only, regenerate per run; do not trust stale ignored generated/.
[xml]$manifestXml=Get-Content -LiteralPath $manifest -Raw
$androidNs='http://schemas.android.com/apk/res/android'
$versionCode=$manifestXml.manifest.GetAttribute('versionCode',$androidNs)
$versionName=$manifestXml.manifest.GetAttribute('versionName',$androidNs)
if($manifestXml.manifest.package -ne 'org.dot.ps2kit' -or $versionCode -notmatch '^[1-9][0-9]*$' -or $versionName -notmatch '^[A-Za-z0-9._-]+$'){throw 'Explicit normal package/versionCode/versionName required in AndroidManifest.xml'}
$sourcePaths=@($manifest,$bridge,$gpuTimer,$gpuTimerRing,$hleBridge,$hleServices,$hleServicesHeader,$hleGuestBridge,$hleGuestBridgeHeader,$gsState,$gsStateHeader,$softRaster,$softRasterHeader,$gifPacket,$gifPacketHeader,$runtimePreamble,$hleSelftest,$hleSelftestHeader,$bootBuilder,$discBoot,$discBootHeader,$fixtureBuilder,$translator,(Join-Path $PSScriptRoot 'build-android.ps1'),$pack)+$javaSrc+@(Get-ChildItem -LiteralPath $fixtures -File -Filter '*.json' | Sort-Object FullName | ForEach-Object FullName)+@(Get-ChildItem -LiteralPath (Join-Path $root 'runtime') -Recurse -File | Sort-Object FullName | ForEach-Object FullName)
$resDir=Join-Path $app 'res'
if(Test-Path -LiteralPath $resDir -PathType Container){$sourcePaths+=@(Get-ChildItem -LiteralPath $resDir -Recurse -File | Sort-Object FullName | ForEach-Object FullName)}
$sourceHashes=$sourcePaths | Sort-Object -Unique | ForEach-Object { [PSCustomObject]@{path=$_.Substring($root.Length+1).Replace('\','/'); sha256=(Get-FileHash -LiteralPath $_ -Algorithm SHA256).Hash} }
$sourceHashes | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $out 'source-sha256.json') -Encoding utf8
Run 'python' @('--version')
Run $clang @('--version')
Run $javac @('-version')
$generatedDir=Join-Path $out 'generated\aot'
Run 'python' @($fixtureBuilder,'--fixtures',$fixtures,'--out',$generatedDir)
Run 'python' @($translator,'--input-dir',$generatedDir,'--out',$generatedDir)
$generated=Join-Path $generatedDir 'aot_suite.cpp'
$translation=Get-Content -LiteralPath (Join-Path $generatedDir 'translation_manifest.json') -Raw | ConvertFrom-Json
if((Get-FileHash -LiteralPath $generated -Algorithm SHA256).Hash -ne $translation.cpp_sha256){throw 'Generated source SHA mismatch'}
"Generated C++ SHA256=$($translation.cpp_sha256)" | Add-Content -LiteralPath $log
$lib=Join-Path $out 'libps2kit.so'
Run $clang @('--target=aarch64-linux-android28','-std=c++17','-O2','-shared','-fPIC','-fno-omit-frame-pointer',('-ffile-prefix-map='+$root+'=.'),('-ffile-prefix-map='+$out+'=./build'),'-static-libstdc++','-Wl,--no-undefined','-Wl,-z,max-page-size=16384','-o',$lib,'-I',(Split-Path -Parent $generated),'-I',(Join-Path $root 'runtime'),$bridge,$gpuTimer,$hleBridge,$hleServices,$hleGuestBridge,$gsState,$softRaster,$gifPacket,$discBoot,$hleSelftest,$generated,'-llog','-landroid','-lEGL','-lGLESv2')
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
# This script packages a local debug APK only; keep the source/release manifest untouched.
$linkArgs=@('link','--debug-mode','--manifest',$manifest,'-I',$jar,'--min-sdk-version','28','--target-sdk-version','35','--java',$rgen,'-o',$apkBase)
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
Run $jarTool @('--create','--file',$classJar,'--date=1980-01-01T00:00:02Z','-C',$classes,'.')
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
$badging=@(& $aapt 'dump' 'badging' $apk)
if($LASTEXITCODE -ne 0){throw 'APK version verification failed'}
$packageLine=@($badging | Where-Object {$_ -like 'package:*'})
if($packageLine.Count -ne 1 -or $packageLine[0] -notlike "package: name='org.dot.ps2kit' versionCode='$versionCode' versionName='$versionName'*"){throw 'APK manifest package/version does not match authored source'}
$debuggableLine=@($badging | Where-Object {$_ -match '^application-debuggable(?:\s|$)'})
if($debuggableLine.Count -ne 1){throw 'Local debug APK missing application-debuggable marker'}
$manifestTree=@(& $aapt 'dump' 'xmltree' $apk '--file' 'AndroidManifest.xml')
if($LASTEXITCODE -ne 0 -or ($manifestTree -join [Environment]::NewLine) -notmatch 'android\.com/apk/res/android:debuggable\(0x0101000f\)=true'){throw 'Actual packaged AndroidManifest.xml debuggable flag not verified true'}
'Local debug APK only: packaged android:debuggable=true verified' | Tee-Object -FilePath $log -Append
foreach($entry in $sourceHashes){
    if((Get-FileHash -LiteralPath (Join-Path $root $entry.path) -Algorithm SHA256).Hash -ne $entry.sha256){throw "Source changed during build: $($entry.path)"}
}
Run 'python' @($pack,'--verify',$apk)
Run 'python' @((Join-Path $root 'tests\verify_arm64.py'),'--apk',$apk)
"APK=$apk SHA256=$((Get-FileHash -LiteralPath $apk -Algorithm SHA256).Hash)" | Tee-Object -FilePath $log -Append
"LIB=$lib SHA256=$((Get-FileHash -LiteralPath $lib -Algorithm SHA256).Hash)" | Tee-Object -FilePath $log -Append
