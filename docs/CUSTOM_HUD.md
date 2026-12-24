# Adding your own HUD image (Payback 3 v3.0.5)

1. Put a PNG with a transparent background in `assets/hud/`.
2. Add an entry to `assets/hud/hud.json`, then push to `main`.

| key | meaning |
|---|---|
| `png` | file name in `assets/hud/` |
| `show` | `foot`, `vehicle` or `both` |
| `dx`, `dy` | offset from the pause button, in pause-button widths / heights (right / down) |
| `height` | pixels; the pause button is 100 |
| `rgb` | optional, hex such as `FFFFFF`: use only the PNG's alpha and draw it in this one flat colour |
| `dither` | optional, `true`: ordered dither for gradients (colours have only 4 bits each, see below) |

Without `rgb` the image is shown **in its own colours**. `"images": []` turns the feature off.

The Scope button icon is the game glyph 0x2a2 (`assets/glyphs/scope_135.png`, written into the atlas by `scripts/patch_glyphs.py`), drawn by `camera_btn.S`; it is not a HUD image layer.

## The atlas pixel format (this was the Scope colour bug)
`FE.amct` (the UI atlas, AMCT format 3) is **RGBA4444**, not luminance + alpha. One little-endian u16 per pixel:
`bits 15..12 R, 11..8 G, 7..4 B, 3..0 A`, straight alpha. Evidence, all read from the v3.0.5 files:
- the loader (`0x17bc2c`) sends engine format 2 to the texture creation `0x195038`; Vulkan format 2 is `R4G4B4A4_UNORM_PACK16` (the RGBA8 path passes 0x25 = 37 = `R8G8B8A8_UNORM`, same numbering);
- the fallback loop for GPUs without that format (`0x17c894`) splits each word into four nibbles in this order;
- the stock glyphs (pause 0x1a2, camera 0x1a4) have R = G = B = 13..15 where the alpha nibble is 8..15 and R = G = B = 0 where it is 0..5;
- `Glyph_frag_Opt.spv` does `rgb = pow(texel.rgb, 2.2)`, `a = texel.a`, both multiplied by the vertex colour (the abgr passed to `0x24f004`).

The old tools wrote the same byte into both halves of the word ("luminance = alpha"). Byte `0xE9` is R=14 G=9 B=14 A=9: pink, half transparent. That is the pink Scope icon (measured in a screenshot: centre pixels about 240, 201, 232 where the camera icon next to it is 252, 251, 248). The same bug hit every custom HUD image.

`tools/atlas/rgba4444.py` is the one place that knows the layout (`pack`, `pack_mask`, `unpack`). Every script that writes the atlas uses it. Never write bytes into `FE.amct` yourself.

## Rules for colour
- Colours and alpha have 4 bits (16 levels). A flat colour is stored exactly only if each channel is a multiple of 17 (0x11); other values are rounded. Use `dither` for gradients.
- Fully transparent pixels are stored as 0 (like the stock art), so bilinear edges of coloured images can be slightly dark.
- The draw colour (vertex colour) multiplies the texel. True colour images are drawn with white; `rgb` images are a white mask tinted by the draw colour. The images follow the HUD's alpha (fade).
- `tools/camera_btn/test_hooks.py` emulates the on-foot hook chain (pause, camera, Scope) on the patched library with unicorn.

## Originals are kept in the .apks
The build copies every PNG and `hud.json` from `assets/hud/` untouched into `base.apk` at `assets/p3patch/hud/`. Unzip the `.apks`, then `base.apk`, to get them back exactly as uploaded.

## How it works (read from v3.0.5 libpayback3.so)
- Glyph draw `0x24f004(id, abgr, x, y)`; loaded glyph table `0x2f99e44`, 28 bytes each: yoff, u0, v0, u1, v1, w, h.
- Hooks chain onto the pause-button draws `0x201210` / `0x2011e4` (after `patch_camera_btn.py`, which keeps the in-vehicle flag `0x537e3d8`).
- UVs are derived from the pause glyph `0x1a2`, whose entry is borrowed for each draw and restored.
- Free atlas area: x 0, y 1690, 1187 x 358 (all layers must fit; the Scope icon sits right of it at 1190,1692, see `patch_glyphs.py`; `patch_radio_atlas.py`, not in the build, uses the same area).
- `tools/hud/hud.c` changed? Run `python3 tools/hud/build.py` and commit `assets/hud_images.*`.

## Not supported
Images only, no tap. For a button, copy the tap test in `tools/camera_btn/camera_btn.S`.

## Rules for AI agents
Read offsets from the real game files, never guess. Do not say it works until the owner has tested it.
