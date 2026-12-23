# Adding your own HUD image (Payback 3 v3.0.5)

1. Put a PNG with a transparent background in `assets/hud/`.
2. Add an entry to `assets/hud/hud.json`, then push to `main`.

| key | meaning |
|---|---|
| `png` | file name in `assets/hud/` |
| `show` | `foot`, `vehicle` or `both` |
| `dx`, `dy` | offset from the pause button, in pause-button widths / heights (right / down) |
| `height` | pixels; the pause button is 100 |
| `colors` | number of flat colours (default 4). Gradients and photos get banded |
| `rgb` | optional, hex such as `FFFFFF`: one flat colour with smooth edges from the PNG's alpha (no banding) |

`show: scope` is the Scope button icon (`scope.png`, white): it is drawn inside the button box that `camera_btn.S` computes, shown only while armed, and drawn twice while Scope is on. The stock glyph 0x2a2 stays in the atlas only to size the tap area.

The Scope icon colour is its `rgb` in `hud.json` (`FFFFFF`). If it ever shows another colour, a debug tint is in `tools/hud/hud.c` (an older build had one: pink meant "aim hook entered").

Remove the test badge by deleting its entry (`"images": []` turns the feature off).

## Originals are kept in the .apks
The build copies every PNG and `hud.json` from `assets/hud/` untouched into `base.apk` at `assets/p3patch/hud/`. Unzip the `.apks`, then `base.apk`, to get them back exactly as uploaded. The atlas only holds shrunk masks.

## Rules for colour
- `FE.amct` is format 3: luminance + alpha only. **Never paste RGB art into it**, it turns grey.
- `scripts/patch_hud_images.py` stores one white mask per colour and tints it at draw time (vertex colour, ABGR).
- The images follow the HUD's alpha.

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
