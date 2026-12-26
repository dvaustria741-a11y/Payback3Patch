# Radio panel (v3.0.5 addresses)

`radio_ui.c` is the in-game radio panel. It is compiled for arm64 (freestanding, position independent) into `assets/radio_ui.bin`
and injected by `scripts/patch_radio_ui.py`, so CI needs no cross compiler.

v3 is a GTA-style top strip drawn from sprites in the UI atlas (art: `assets/radio_v3/sheet.png` + `cover.png`, cut by `make_sprites.py`; `assets/radio_v2` is the older window design):
- `make_sprites.py` turns the art into atlas-sized sprites, packs them, and writes `sprites.h` (enum, sizes, caps, layout numbers in design units, panel 940 x 456).
- `patch_radio_ui.py` writes the sprites into FE.amct (area `0,1752,1187x296`, asserted empty), appends a rect table to the blob and fills the cfg words (table, pause glyph atlas rect).
- `radio_ui.c` borrows the pause glyph's table entry for every sprite slice (same trick as `tools/hud/hud.c`) and draws text with the game's text function on top.

Rebuild after editing the C file or the art: `sudo apt install gcc-aarch64-linux-gnu`, then `python3 tools/radio_ui/build.py`
and commit `assets/radio_ui.bin`, `assets/radio_ui.json`, `tools/radio_ui/sprites.h`.
Check the layout without the game: `python3 tools/radio_ui/preview.py out.png screenshot.jpg`. Check the patcher: `python3 tools/radio_ui/test_patch.py`.

All game addresses are listed at the top of `radio_ui.c` (lib-relative; the blob adds the load base at runtime).
Static analysis only, not tested in game. Known guesses: glyph draw units = screen pixels (sprite sizes), colour byte order of text (P3_RADIO_SWAPT at build time),
text height used for vertical centring (`TXT_H`), text layer (`LAYER`), that text is drawn above the sprites.
