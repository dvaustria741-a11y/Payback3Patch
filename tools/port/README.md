# Porting the native patches between libpayback3.so builds

`align.py` aligns two builds instruction by instruction (PC-relative operands masked); `vamap.py old.so new.so 0xADDR ...` maps code, .data.rel.ro and
.data addresses (and .bss through ADRP xrefs; unverified bss addresses assume the +0xe00 shift of 3.0.5 -> 3.0.6 and must be checked against code).
3.0.5 -> 3.0.6: 95% of the code is identical (masked) and only shifted (+0xc4 .. +0xe94); the ELF layout is the same (code segment +0xeb0, .bss +0xe00).
Every patch script keeps per-version tables (CFG303 / CFG304 ...) with guard words; a v3.0.6 table is made by mapping the 3.0.5 constants and
must pass the script's own guards before it is enabled in scripts/build.sh.

## Split address constants (fixed 2026-12-27)
`build306.py` remaps whole `0x` literals AND addresses built from two halves (`movz/mov xN, #lo` + `movk xN, #hi, lsl #16`, also inside `.macro`s and the inline asm strings of minimap.c).
Before, split pairs kept their 3.0.5 value: the Scope aim hook called `0x3013d8` (the middle of a function in 3.0.6, real target `0x301610`) and crashed the main menu with
`strh w11,[x8,#0xe4]` on a garbage index (SIGSEGV, fault address = low half of a pointer << 8). An address-like pair (0x100000..0x5ffffff) that is not in `map306.json` now aborts the build.
Check after a rebuild: disassemble the new blob and compare its movz/movk values with the 3.0.5 blob mapped through `map306.json` (derived `TABLE+offset` values move with their base).
