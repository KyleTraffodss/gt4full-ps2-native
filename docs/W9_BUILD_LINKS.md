# W9: pinned native runtime build-link closure

**Scope:** source integration and targeted build-contract validation only. A3
owns `scripts/build-host.ps1`, `scripts/build-android.ps1`,
`tests/test_w9_build_contract.py` and this report. Full native compilation,
Android APK production and any physical run remain orchestrator-controlled.
No phone/ADB, commercial input, third-party acquisition or Git index/remote
writes were performed by A3. All test archives used tracked synthetic inputs.

## Host wrapper

The W9 generated AOT preamble references the W8 synthetic HLE guest adapter
and GIF parser. The host compiler now includes the pinned extracted
`runtime` directory and links exactly these three implementation units
once, alongside the existing generated suite and host runner:

- `runtime/hle/services.cpp`
- `runtime/hle/guest_bridge.cpp`
- `runtime/graphics/gif_packet.cpp`

The archive request includes only the five existing source items (fixture
builder, translator, preamble, host runner and independent fixture oracle),
those three exact sources and their corresponding `.hpp` files, plus
the tracked flat `fixtures/aot/*.json` corpus. It does not archive whole HLE
or graphics directories, self-test/device code, local private inputs or
untracked data. The extractor independently permits exactly the eleven
required source filenames, expected ancestors and flat synthetic JSON
fixture paths. It rejects absent mandatory inputs or a missing fixture
corpus before creating the destination, in addition to the pre-existing
size/count, CRC, regular-file, casefold-duplicate and path-traversal checks.

The old default revision (from before W8's runtime files existed) was
removed. The existing full lowercase 40-character SHA check now requires
explicit `-Revision`; a missing or malformed SHA fails before archive
creation. Reproduce W9 only from the *actual committed W9 source SHA*:

```powershell
pwsh -NoProfile -File scripts/build-host.ps1 -Revision <full-W9-source-SHA>
```

The pinned Git archive and actual generated output are still SHA-256
recorded. The Windows native target, PE AMD64 structure, native exit,
stdout/stderr bounds and exact independent fixture oracle remain required.

## Stronger source identity gate

A real W8 archive check initially found:

```text
git archive exit 0
actual W8 extractor exit 0 snapshot entries: 198
AssertionError: runtime/aot/runtime_preamble.inc
```

Git for Windows had `core.autocrlf=true`, and the archive changed that
preamble from 5,461 committed LF bytes to 5,569 bytes (108 CRLF pairs).
LF normalization matched, but exact bytes did not. A command-local
`git -c core.autocrlf=false archive` produces the 5,461 committed bytes
instead. No Git configuration was changed.

The wrapper now uses this command-local setting and performs an additional
actual post-extraction verification before running the generator. One
`git ls-tree -r -z` at the specified commit for the exact requested paths
provides every expected regular blob identity. The extracted file set must
match exactly, and each file's Git SHA-1 blob object identity (not a claim
of cryptographic security) must match the committed ID. Symbolic links,
junctions and unexpected modes or inventory fail closed. This catches
byte conversion, substitution, omission or extraneous extracted files;
there is no fallback to the mutable working tree or to uncommitted runtime
source. The existing SHA-256 archive evidence and source-snapshot semantics
are retained. This is not an assertion of protection against an unrelated
concurrent writer during compilation; the orchestrator freezes the source
before executing the full build.

## Android wrapper

The Android arm64-v8a compiler already included the project `runtime`
directory and linked `services.cpp`. The wrapper adds
`guest_bridge.cpp` and `gif_packet.cpp` once each, without duplicating the
existing HLE implementation. Both new headers and sources and the AOT
preamble are explicit required files and are included in the existing
pre/post SHA-256 source validation list. The recursive runtime/source hash
sweep, fresh per-build generation, generated C++ hash check,
`--no-undefined`, arm64 ELF64/AArch64 structure, target SDK/min SDK,
debug signing, ZIP alignment, packaged version/debug flags, final
APK payload/ARM64 verification and end-of-build source hash gates remain
unchanged. No ADB or installation command was added.

## Targeted evidence (2026-12-29)

| Gate | Result |
|---|---|
| PowerShell `Parser.ParseFile`, both assigned wrappers | 0 syntax errors each |
| `python -B -m unittest discover -s tests -p test_w9_build_contract.py -v` | 8/8 PASS, exit 0, 5.203 s |
| `git diff --check -- scripts/build-host.ps1 scripts/build-android.ps1` | exit 0 |
| Real W8 pinned archive + extractor + committed-blob verifier | PASS, all 190 files |
| Modified extracted `runtime/hle/guest_bridge.cpp` (one extra LF) | exit 1, `pinned snapshot blob mismatch: runtime/hle/guest_bridge.cpp` |
| Missing extracted runtime blob | exit 1, `pinned snapshot inventory mismatch` |
| Host script without `-Revision` | exit 1, `Pass a full pinned 40-character lowercase Git commit SHA.` |

The eight independent build-contract tests execute the actual embedded
archive extractor on authored ZIPs and verify exact returned bytes,
omission of each of the six native dependencies, unknown runtime and
nested fixtures/directories, no fixtures, existing destination, casefold
duplicate, traversal, symbolic-link mode, corrupt CRC and pinned
host/Android link and hash declarations. No test calls ADB or compiles the
project.

For real archive evidence, used the actual exact source closure from
commit `484aff1eeb8e9ff405a544f593e7d9c04b0bae06` (verified W8), with
the command-local archive setting and both production embedded checks.
The archive contained 198 entries (190 files, 8 directory entries), of
which 179 were existing synthetic fixture JSONs. Exact outputs:

```text
git archive exit 0
actual W8 extractor exit 0 snapshot entries: 198
actual W8 blob verifier exit 0 pinned snapshot blobs verified: 190
independent W8 archive source identity 11 / 11 fixture count 179 files 190
archive bytes 113034 sha256 d0c594525db34d8add622cfd3f0009f8630380828698157c4e750621b4e5ff35
mutated blob verifier exit 1 pinned snapshot blob mismatch: runtime/hle/guest_bridge.cpp
missing blob verifier exit 1 pinned snapshot inventory mismatch
exact archive check exit0
omitted revision exit 1
missing revision rejected before source archive
```

Independent `git show REV:path` comparisons matched all eleven mandatory
source files byte-for-byte, in addition to the 190-file blob gate.
Temporary validation archives were discarded. The real archive test is
W8 source identity proof, not W9 host execution or ARM64 proof.

**NOT RUN by A3:** full W9 host build/execution, Android APK build,
device install, physical ARM64 execution and retail title compatibility.
The bridge remains a synthetic compatibility diagnostic; GIF parsing is
not GS rendering. No game or FPS claim follows from link declarations.
