# Porting the native patches between libpayback3.so builds

`align.py` aligns two builds instruction by instruction (PC-relative operands masked); `vamap.py old.so new.so 0xADDR ...` maps code, .data.rel.ro and
.data addresses (and .bss through ADRP xrefs; unverified bss addresses assume the +0xe00 shift of 3.0.5 -> 3.0.6 and must be checked against code).
3.0.5 -> 3.0.6: 95% of the code is identical (masked) and only shifted (+0xc4 .. +0xe94); the ELF layout is the same (code segment +0xeb0, .bss +0xe00).
Every patch script keeps per-version tables (CFG303 / CFG304 ...) with guard words; a v3.0.6 table is made by mapping the 3.0.5 constants and
must pass the script's own guards before it is enabled in scripts/build.sh.
