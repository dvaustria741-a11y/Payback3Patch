# Native menu reverse-engineering notes (v3.0.3, versionCode 20, arm64 libpayback3.so)

## Where the menu text lives
- NOT in libpayback3.so rodata. Labels are phrases in `assets/Data/Additional/Phrases_data.dat`
  (LZMA "alone" format: props 5d, dict 0x01000000, 8-byte size) = NUL-separated strings, all languages.
- `Phrases_main.dat` (LZMA too) = u32 table: offset into decompressed Phrases_data per (language, phraseId).
  0xffffffff = missing. Stride 3050 entries per language; English block starts at entry 3050
  (so English phraseId = table index - 3050). Changing a string length means rewriting offsets.
- English phrase IDs (confirmed from table): Automatic 236, Resolution(%) 237, HDR 2228, Display res 2241,
  DRS 2244, Reflections 2245, Path tracing 2248, Lamp highlights 2335, Shadows 2552, Volumetric fog 2594,
  Target FPS 2639, Shutter angle 2782 (0xade).

## Native code
- Phrase lookup: `bl 0x2fc988` (w0 = phraseId -> returns string ptr).
- Text row draw: `bl 0x30d414` (args: text, x, y, w, h, colour(-1), size params, stack size).
- Graphics page row code is in 0x314200-0x316900 (IDs 2749..2789 used there). "Shutter angle" label uses
  `mov w0,#0xade; bl 0x2fc988` at 0x314f64, 0x314fc4, 0x31626c, 0x3162e8 (inside a big switch-style renderer).
- Helper scripts: scripts/re/dis.py (capstone disasm: `dis.py <hexaddr> <ninsn>`),
  scripts/re/scan_phrase_ids.py (movz scan for phrase IDs; some hits are false positives, e.g. assert line numbers).

## Not yet found / not done
- Where the slider/enum values are stored and persisted, and the input handler per row.
- Which native fields feed TAA / TAAPrePass1 push constants.
- Any shader or native change for runtime tunables (nothing on this branch changes the build yet).
