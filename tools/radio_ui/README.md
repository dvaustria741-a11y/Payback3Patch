# Radio panel (v3.0.5 addresses)

`radio_ui.c` is the in-game radio panel. It is compiled for arm64 (freestanding, position independent) into
`assets/radio_ui.bin` and injected by `scripts/patch_radio_ui.py`, so CI needs no cross compiler.

Rebuild after editing the C file or the sprite art: `sudo apt install gcc-aarch64-linux-gnu`, then `python3 tools/radio_ui/build.py`
and commit `assets/radio_ui.bin`, `assets/radio_ui.json`, `tools/radio_ui/sprites.h`.

All game addresses are listed at the top of `radio_ui.c` (lib-relative; the blob adds the load base at runtime).
Static analysis only, not tested in game. Known guesses: colour byte order (P3_RADIO_SWAPV / P3_RADIO_SWAPT at build time),
text height used for vertical centring (`TXT_H`), text layer (`LAYER`).
