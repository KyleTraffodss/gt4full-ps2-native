# PS2 ARM64 compatibility toolkit

An experimental generic static-recompilation and compatibility toolkit for authored or legally provided PS2 software. It is not a port of any commercial game.

Current status: see CHECKPOINT.md. Synthetic fixture acceptance, ARM64 execution, platform services, save compatibility, and performance are separate gates. No game binaries, BIOS, assets, soundtrack, personal saves or signing keys are included.

Baseline: Python 3, `python -m unittest discover -s tests -v`. See [build instructions](BUILD.md), [partition and raster checks](docs/W10_INTEGRATION.md) and [read-only card scope](docs/W10_MEMORY_CARD_FAT.md).

The [interactive homebrew test](docs/W11_HOMEBREW.md) connects an authored
ELF to input, software pixels and a private replay slot. Select each of the
three partitions on the CPU page for the full test corpus.
