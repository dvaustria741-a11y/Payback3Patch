# Adding your own HUD image (Payback 3 v3.0.5)

1. Put a PNG with a transparent background in `assets/hud/`.
2. Add an entry to `assets/hud/hud.json`, then push to `main`.

| key | meaning |
|---|---|
| `png` | file name in `assets/hud/` |
| `show` | `foot`, `vehicle` or `both` (also `health_fill`, `health_frame`, `vehicle_frame` (drawn below the health bar only while driving, with the vehicle's health; its fill is the health_fill sprite), and `wheel` = a weapon wheel sprite, never drawn as a normal layer; see README "Weapon wheel") |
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
- The pause glyph `0x1a2`'s entry is borrowed for each draw and restored. Its UVs are NOT used as the scale: that was off by about 2 % (measured in game, images 1700+ rows down the atlas lost their top 5-12 rows, e.g. the health fill showed an empty strip on top). The UV reference is the Scope glyph `0x2a2` (known rect 1190,1692,135,135): if its entry is plain pixel/2048 UVs the image UV is `x/2048`, `y/2048`, else the Scope entry's own scale, else the pause glyph as before. Same code in `tools/hud/hud.c` and `tools/radio_ui/radio_ui.c`.
- Free atlas area: x 0, y 1690, 1187 x 358, of which rows 1752..1892 belong to the radio panel sprites (`patch_hud_images.py` packs the layers into the rest with a rectangle packer, largest first; table order = hud.json order = draw order) (all layers must fit; the Scope icon sits right of it at 1190,1692, see `patch_glyphs.py`; `patch_radio_atlas.py`, not in the build, uses the same area).
- `tools/hud/hud.c` changed? Run `python3 tools/hud/build.py` and commit `assets/hud_images.*`.

## Not supported
Images only, no tap. For a button, copy the tap test in `tools/camera_btn/camera_btn.S`.

## Rules for AI agents
Read offsets from the real game files, never guess. Do not say it works until the owner has tested it.

## Minimap shape (GTA 6 style): tools/minimap/, scripts/patch_minimap.py

The minimap is not an image: the big HUD function (0x1fe300..0x205800) draws it as a 64 segment triangle fan (colour layer 0, `0x24d6e4`)
with the map tiles on top, rim point = centre + R * (x, y) where (x, y) comes from `sincosf(angle)` (0x5b5c00).
The patch redirects the two `sincosf` calls of that loop (0x1fed40, 0x1fed60) to `hook_fan`, which returns the point of a rounded rectangle
for the same angle (as a fraction of R; constants KX/KY/KR in minimap.c), so nothing else has to change. Same trick for the "N" badge (glyph 0x169,
`sincosf` at 0x2025b0 -> `hook_n`, fixed at the top-right corner) and the radius the icons are clamped to (0x1feffc / 0x1ff02c -> `hook_rad`).
Rebuild the blob: `python3 -m pip install ziglang pyelftools; python3 tools/minimap/build.py`. Test: `python3 tools/minimap/test_minimap.py <split_config.arm64_v8a.apk>` (runs the game's own loop in unicorn).
`P3_MINIMAP=0` disables the patch. `P3_MINIMAP_PROBE=1` (off by default) draws the fan in magenta to check how the map layers are clipped.

### The frame (ring)
The outline is glyph 1 (400 x 400 px at atlas 362,1), drawn only in the minimap code (`0x20100c` via `0x24b4a4`, `0x2010b8` via `0x24f004`; the other uses of glyph 1 only read its size). `scripts/patch_minimap_ring.py` rewrites its pixels as a rounded rectangle ring with the same KX / KY / KR and R = 175.5 glyph px as the fan (preview: `tools/minimap/ring_preview.png`). Glyph id, size and draw code are unchanged.

## Health bar layers
The vehicle bar (`vehicle_frame`) is drawn only while driving; its fill is the `health_fill` layer drawn again lower down in red. The health bar always shows the PED's health, also in a vehicle.
`show` `health_fill` (tinted mask, cropped to the health fraction) and `health_frame` (true colour) are drawn only while the local ped's health changed within the last 4.5 s (3 s full, then a fade). Draw the fill first, the frame over it. See README "Health bar".
