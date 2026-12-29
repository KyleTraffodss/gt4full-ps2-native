"""Exercise the actual pinned host snapshot extraction gate and W9 link contract."""
import re
import stat
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOST = (ROOT / "scripts/build-host.ps1").read_text(encoding="utf-8")
ANDROID = (ROOT / "scripts/build-android.ps1").read_text(encoding="utf-8")
EXTRACT = re.search(r'(?ms)^    \$extractCode=@"\n(.*?)\n"@$', HOST).group(1)

REQUIRED = {
    "runtime/boot/disc.cpp", "runtime/boot/disc.hpp",
    "tools/build_aot_fixture.py", "tools/aot_translate.py", "tools/synthetic_boot.py",
    "runtime/aot/runtime_preamble.inc", "runtime/host_runner.cpp",
    "tests/test_aot_fixtures.py",
    "runtime/hle/services.hpp", "runtime/hle/services.cpp",
    "runtime/hle/guest_bridge.hpp", "runtime/hle/guest_bridge.cpp",
    "runtime/graphics/gs_state.hpp", "runtime/graphics/gs_state.cpp",
    "runtime/graphics/soft_raster.hpp", "runtime/graphics/soft_raster.cpp",
    "runtime/graphics/gif_packet.hpp", "runtime/graphics/gif_packet.cpp",
}
RUNTIME = {
    "discBoot": r"boot\disc.cpp",
    "softRaster": r"graphics\soft_raster.cpp",
    "gsState": r"graphics\gs_state.cpp",
    "hleServices": r"hle\services.cpp",
    "hleGuestBridge": r"hle\guest_bridge.cpp",
    "gifPacket": r"graphics\gif_packet.cpp",
}
ANDROID_NEW = {
    "bootBuilder": r"tools\synthetic_boot.py",
    "discBoot": r"runtime\boot\disc.cpp",
    "discBootHeader": r"runtime\boot\disc.hpp",
    "softRaster": r"runtime\graphics\soft_raster.cpp",
    "softRasterHeader": r"runtime\graphics\soft_raster.hpp",
    "gsState": r"runtime\graphics\gs_state.cpp",
    "gsStateHeader": r"runtime\graphics\gs_state.hpp",
    "hleGuestBridge": r"runtime\hle\guest_bridge.cpp",
    "hleGuestBridgeHeader": r"runtime\hle\guest_bridge.hpp",
    "gifPacket": r"runtime\graphics\gif_packet.cpp",
    "gifPacketHeader": r"runtime\graphics\gif_packet.hpp",
    "runtimePreamble": r"runtime\aot\runtime_preamble.inc",
}
DIRS = {
    "tools/", "tests/", "runtime/", "runtime/aot/", "runtime/boot/", "runtime/hle/",
    "runtime/graphics/", "fixtures/", "fixtures/aot/",
}
FIXTURE = "fixtures/aot/A00_synthetic.json"


class BuildLinkContractTests(unittest.TestCase):
    def archive_entries(self, missing=(), fixtures=True):
        entries = [(name, ("bytes:" + name).encode("ascii"))
                   for name in sorted(REQUIRED - set(missing))]
        entries += [(name, b"") for name in sorted(DIRS)]
        if fixtures:
            entries += [(FIXTURE, b"authored fixture only")]
        return entries

    def extract(self, entries, mutate=None, dest_exists=False):
        # Run the actual embedded Python extraction gate, not a copy of it.
        with tempfile.TemporaryDirectory(prefix="ps2kit-w9-snapshot-") as tmp:
            archive = Path(tmp) / "source.zip"
            dest = Path(tmp) / "snapshot"
            if dest_exists:
                dest.mkdir()
            with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_STORED) as z:
                for name, data in entries:
                    z.writestr(name, data)
            if mutate is not None:
                archive.write_bytes(mutate(archive.read_bytes()))
            result = subprocess.run(
                [sys.executable, "-B", "-c", EXTRACT, str(archive), str(dest)],
                capture_output=True, text=True, timeout=30, check=False,
            )
            got = {p.relative_to(dest).as_posix(): p.read_bytes()
                   for p in dest.rglob("*") if p.is_file()} if dest.exists() else {}
            return result, dest.exists(), got

    def assert_rejected(self, entries, reason, mutate=None):
        result, exists, got = self.extract(entries, mutate=mutate)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(reason, result.stderr)
        self.assertFalse(exists, "rejection must occur before snapshot creation")
        self.assertEqual(got, {})

    def test_exact_archive_success(self):
        entries = self.archive_entries()
        result, exists, got = self.extract(entries)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(exists)
        self.assertEqual(got, {n: data for n, data in entries if not n.endswith("/")})

    def test_each_native_dependency_required(self):
        native = REQUIRED - {
            "tools/build_aot_fixture.py", "tools/aot_translate.py", "tools/synthetic_boot.py",
            "runtime/aot/runtime_preamble.inc", "runtime/host_runner.cpp",
            "tests/test_aot_fixtures.py",
        }
        self.assertEqual(len(native), 12)
        for path in sorted(native):
            with self.subTest(path=path):
                self.assert_rejected(self.archive_entries([path]),
                                     "required snapshot file missing")

    def test_unknown_runtime_and_nested_fixture_rejected(self):
        for name in ("runtime/hle/selftest.cpp", "runtime/hle/other.hpp",
                     "runtime/graphics/other.cpp", "runtime/aot/extra.inc",
                     "fixtures/aot/nested/A01.json", "fixtures/aot/archive.iso",
                     "private/fixture.json"):
            with self.subTest(name=name):
                self.assert_rejected(self.archive_entries() + [(name, b"")],
                                     "non-allowlisted snapshot file")
        self.assert_rejected(self.archive_entries() + [("private/", b"")],
                             "non-allowlisted snapshot directory")

    def test_require_fixture_and_new_destination(self):
        self.assert_rejected(self.archive_entries(fixtures=False),
                             "snapshot fixtures missing")
        result, exists, got = self.extract(self.archive_entries(), dest_exists=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("snapshot destination exists", result.stderr)
        self.assertTrue(exists)
        self.assertEqual(got, {})

    def test_duplicate_unsafe_and_nonregular_rejected(self):
        self.assert_rejected(self.archive_entries() + [(FIXTURE.upper(), b"")],
                             "duplicate snapshot path")
        self.assert_rejected(self.archive_entries() + [("fixtures/aot/../private.json", b"")],
                             "unsafe snapshot path")
        entries = self.archive_entries(["runtime/hle/guest_bridge.hpp"])
        link = zipfile.ZipInfo("runtime/hle/guest_bridge.hpp")
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        self.assert_rejected(entries + [(link, b"../../private")],
                             "nonregular archive member")

    def test_crc_failure_before_output(self):
        def corrupt(raw):
            original = b"authored fixture only"
            self.assertEqual(raw.count(original), 1)
            return raw.replace(original, b"Authored fixture only", 1)
        self.assert_rejected(self.archive_entries(), "snapshot CRC failure", mutate=corrupt)

    def test_host_archive_and_link_exact(self):
        archive_list = re.search(r"(?ms)^    \$snapshotFiles=@\((.*?)\n    \)", HOST).group(1)
        self.assertEqual(set(re.findall(r"'([^']+)'", archive_list)), REQUIRED)
        self.assertEqual(len(re.findall(r"'([^']+)'", archive_list)), len(REQUIRED))
        self.assertIn("$Revision)+$snapshotFiles+@('fixtures/aot')", HOST)
        self.assertIn("'-c','core.autocrlf=false','archive'", HOST)
        self.assertIn("pinned snapshot blob mismatch", HOST)
        self.assertLess(HOST.index("pinned snapshot blobs verified:"), HOST.index("Run 'python' @('-B','tools/build_aot_fixture.py'"))
        self.assertIn("param([string]$Revision)", HOST)
        self.assertIn("$Revision -notmatch '^[0-9a-f]{40}$'", HOST)
        self.assertIn("$runtime=Join-Path $snapshot 'runtime'", HOST)
        for var, path in RUNTIME.items():
            self.assertIn(f"${var}=Join-Path $runtime '{path}'", HOST)
        link = next(line for line in HOST.splitlines()
                    if "Run $compiler @('-std=c++17'" in line)
        self.assertIn("'-I',$runtime", link)
        for var in ("runner", "generated", *RUNTIME):
            self.assertEqual(re.findall(r"\$[A-Za-z]+", link).count("$" + var), 1)
        self.assertNotIn("$root", link)
        self.assertIn("IMAGE_FILE_MACHINE_AMD64", HOST)
        self.assertIn("tests/test_aot_fixtures.py','--result',$result", HOST)

    def test_android_links_and_hashes_exact(self):
        for var, path in ANDROID_NEW.items():
            self.assertIn(f"${var}=Join-Path $root '{path}'", ANDROID)
        inputs = next(line for line in ANDROID.splitlines() if line.startswith("foreach($path in @("))
        hashes = next(line for line in ANDROID.splitlines() if line.startswith("$sourcePaths=@("))
        for var in ("hleServices", "hleServicesHeader", *ANDROID_NEW):
            self.assertIn("$" + var, re.findall(r"\$[A-Za-z]+", inputs))
            self.assertIn("$" + var, re.findall(r"\$[A-Za-z]+", hashes))
        link = next(line for line in ANDROID.splitlines() if "Run $clang @('--target=" in line)
        self.assertIn("aarch64-linux-android28", link)
        self.assertIn("'-I',(Join-Path $root 'runtime')", link)
        self.assertIn("-Wl,--no-undefined", link)
        for var in ("generated", "hleBridge", "hleSelftest", *RUNTIME):
            # The generated path occurs once as an include-dir derivation and once as source.
            expected = 2 if var == "generated" else 1
            self.assertEqual(re.findall(r"\$[A-Za-z]+", link).count("$" + var), expected)
        for header in ("hleServicesHeader", "hleGuestBridgeHeader", "gifPacketHeader", "runtimePreamble"):
            self.assertNotIn("$" + header, link)
        for gate in ("Generated source SHA mismatch", "ELF64 AArch64", "Source changed during build",
                     "application-debuggable", "Run $signer @('verify'", "'--verify',$apk",
                     "verify_arm64.py"):
            self.assertIn(gate, ANDROID)
        self.assertNotRegex(ANDROID, r"(?i)\badb(?:\.exe)?\b")


if __name__ == "__main__":
    unittest.main()
