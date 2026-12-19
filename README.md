# Payback3Patch

Builds a re-signed (and optionally patched) Payback 3 split APK set in GitHub Actions.

Target build (read from the manifest of the `.apks` this repo was set up with):
`net.apex_designs.pb3`, versionCode 20 (v3.0.3) or 22 (v3.0.4). The build aborts on any other package or versionCode. On v3.0.4 the 120 FPS option and the in-game graphics rows are off (not ported yet); the workflow values are baked in instead.

## 1. Place the original .apks (once)

1. Repo page > **Releases** > **Draft a new release**.
2. Tag: `base-apk` (create new tag on publish). Title: anything.
3. Attach `Payback_3_3_0_4_HQ.apks` (v3.0.4 with the HD textures bundled as `assets/hq_pack.zip`) (drag it in or use the attach box; GitHub allows 2 GB per asset).
4. **Publish release**. Exactly one `.apks` file may be on that release.

The repo is public, so release assets are public too.

## 2. Signing secrets

Repo > Settings > Secrets and variables > Actions. Required: `KEYSTORE_BASE64`,
`KEYSTORE_PASSWORD`, `KEY_ALIAS`, `KEY_PASSWORD`. Keep a backup of the keystore: a later
build only installs over an earlier one if it is signed with the same key.

## 3. Build

Actions > **Build patched Payback 3** > **Run workflow**. Download the `Payback3-patched-signed`
artifact (a zip containing `Payback3-patched-signed.apks`) from the run page.

## 4. Install

Uninstall the original Payback 3 first (the signer differs), then install the `.apks` with
Split APKs Installer (SAI), or on a PC: unzip it and run `adb install-multiple *.apk`.

## Patches

`patches/*.patch`, see `patches/README.md`. `scripts/build.sh` is the whole build.


## Auto-build
Every push to `main` builds and signs the patched split set in GitHub Actions (no manual run needed).
Manual run: Actions > Build patched Payback 3 > Run workflow (optional `taa_min_weight`, default 0.7).
Mip bias (sharper textures): `mip_bias` input, default -0.5 (0 = off, -1.0 = sharpest). Patches `libpayback3.so` in the arm64 split, no per-frame cost. Untested on device.

## 120 FPS
`scripts/patch_fps.py` adds **120** to the in-game Graphics > Target FPS list (list becomes 120 / 60 / 40 / 30). It is only offered when the display runs at about 120 Hz (the game's own refresh-rate check), so other phones keep the old list. 120 is the first entry, so it is the default on a fresh install; pick another value in the menu if a setting was saved earlier. Patches the arm64 `libpayback3.so` (init list, label blocks, phrase lookup for the "120" text), no Phrases file change. Workflow input `fps120` (default on); `P3_FPS120=0` disables. Verified by emulating the patched code; not yet tested on a device.

## Adjustable graphics rows (in-game)
`scripts/patch_menu.py` adds three rows to Options > Graphics (after Shutter Angle): **MIP BIAS** (Off / -0.25 / -0.5 / -0.75 / -1.0), **TAA FLOOR** (0.1 soft ... 0.7 sharp) and **INDIRECT BLEND** (0.01 smooth ... 0.08 original). Defaults: Off / 0.1 / 0.02. Values are saved in `P3Patch.ini` next to the game's `Payback.ini` and apply after restarting the game (samplers and shaders are created at launch).
The shader values are sentinel constants in the TAA / indirect-history shaders that a hook in front of `vkCreateShaderModule` replaces with the chosen value. Workflow input `runtime_menu` (default on); off = old behaviour where `taa_min_weight`, `indirect_interp` and `mip_bias` are baked in at build time. The shadow/indirect noise-removal toggles stay build-time options. Verified by emulating the patched code (table build, load/save, phrase lookup, shader replacement, mip lookup); not tested on a device.

## Fixes: in-game rows and saved 120 FPS
`patch_menu.py` now also re-points the in-game (pause menu) Graphics page, so MIP BIAS / TAA FLOOR / INDIRECT BLEND show there too. The game saves Target FPS in a 6-bit field, so 120 was lost on restart; the chosen FPS is now also saved in `P3Patch.ini` (file grew from 16 to 20 bytes, an old file is ignored once) and restored when the game loads its settings. Verified by emulation only; not tested on a device.

## v3.0.4 (versionCode 22)
`patch_fps.py` and `patch_menu.py` now carry site tables for both v3.0.3 and v3.0.4 (picked automatically from the library; any other build aborts). On v3.0.4 the 120 FPS option, the saved-FPS fix and the MIP BIAS / TAA FLOOR / INDIRECT BLEND rows (start menu and in-game) are active again. Sites were found by masked-signature search and verified by the scripts' own assertions; not tested on a device.

## Jump while walking/running (GTA V style)
Standing jump keeps the stock clip 29. A jump while moving plays a GTA V (Franklin pack) run-jump clip, `assets/jump_run.bin`, written into clip slot 57 (`P3_RUN_JUMP_CLIP`, default 57; 9 frames @30 fps like stock). `scripts/patch_jump.py` stores the real "standing" flag in a padding byte and makes the anim builder return the clip id (29 / slot), `scripts/patch_anim.py` fills the slot. `P3_RUNJUMP=0` disables both. Slot 57 was an unverified guess (a 9-frame static arm pose); if some pose looks wrong in game, try another id. Verified by disassembly of the patched v3.0.4 lib and by decoding the patched anim files; not tested on a device.
Clip source: `tools/anim/make_gta_jump.py <male.dat> <ped.ifp> out.bin preview.png` (retargets JUMP_launch_R / JUMP_glide from ped.ifp via `gta_retarget.py`). Preview: `tools/anim/gta_jump_preview.png`.
