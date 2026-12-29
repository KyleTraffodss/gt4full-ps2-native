# W10 read-only card inspection

Run only on an authorized local image with
`python -B tools/inspect_memory_card_fat.py IMAGE`. Keep output private as
the report lists names from the root. W9 geometry and backup gates run first.
For the standard synthetic 8 MiB layout a single IFC addresses 32 distinct
FAT clusters. The inspector checks allocated links only inside the relative
allocation range, rejects merges and cycles (including disconnected cycles),
and demands exact chains rooted at free-standing heads for live root entries.

Only the root records are read. Declared child directory and file lengths
are checked against allocation without reading their content. Allocated
chains not claimed under a root with subdirectories are counted separately.
Deleted entries are ignored. This strict profile expects canonical dot
entries, ASCII names, no ambiguous duplicates, and at most 1024 root slots.
The total budget is 1107 reads and 566612 logical bytes, including W9.
The tool checks file identity and timestamps through a read-only handle.
The tests independently hash all bytes before and after success and failure
on both 512 and 528 byte transports.

No ECC correction, recursive ownership claim, card repair or game import.
