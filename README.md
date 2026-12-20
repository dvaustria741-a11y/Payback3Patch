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
Manual run: Actions > Build patched Payback 3 > Run workflow.

## 120 FPS
`scripts/patch_fps.py` adds **120** to the in-game Graphics > Target FPS list (list becomes 120 / 60 / 40 / 30). It is only offered when the display runs at about 120 Hz (the game's own refresh-rate check), so other phones keep the old list. 120 is the first entry, so it is the default on a fresh install; pick another value in the menu if a setting was saved earlier. Patches the arm64 `libpayback3.so` (init list, label blocks, phrase lookup for the "120" text), no Phrases file change. Workflow input `fps120` (default on); `P3_FPS120=0` disables. Verified by emulating the patched code; not yet tested on a device.

## REMOVE GRAIN (in-game row)
`scripts/patch_menu.py` adds one row to Options > Graphics (after Shutter Angle): **REMOVE GRAIN** (Off / On, default Off). It replaces the old MIP BIAS / TAA FLOOR / INDIRECT BLEND rows and their mip-bias, TAA-floor and indirect-blend patches, which are gone. TAA, indirect-light blending and texture mips are the stock game again, so the setting adds no blur, lag or shimmer.
The grain comes from three per-frame random sources, and `scripts/patch_shaders.py` makes all of them switchable by one constant `S`: the stochastic motion-blur dither in the Tonemap shaders, the PCF/contact-shadow noise in the directional light shaders (30 modules) and the blue-noise seed of the indirect light (8 IndirectPass modules). Each noise value `x` becomes `x*S + C*(1-S)`: `S = 1.0` is bit-exact the original shader, `S = 0.0` is a constant, i.e. no noise. `S` is a sentinel float constant in the SPIR-V; a hook in front of both `vkCreateShaderModule` calls replaces it with 1.0 (Off) or 0.0 (On) from the saved setting. The choice is saved in `P3Patch.ini` next to the game's `Payback.ini` and applies after restarting the game (shader modules are created at launch). `P3Patch.ini` is now 12 bytes (magic `P3P2`, grain, Target FPS); an older file is ignored once. `P3_RUNTIME=0` removes the row and bakes grain removal into the shaders (`P3_REMOVE_GRAIN=0` leaves them untouched). Not tested on a device (checked by disassembling the generated code and by structural checks of every patched SPIR-V module).
Anti-aliasing is not part of this yet.

Beyond the sun shadows and motion-blur dither, REMOVE GRAIN also covers headlight shadow and fog jitter, leaf speckle on trees, terrain layer-pick noise, particle alpha dither, volumetric fog blue noise, and vehicle paint, glass, emissive and water dithers.

## SHARP IMAGE (in-game row)
Options > Graphics has a **SHARP IMAGE** row (Off / On, default Off, saved in `P3Patch.ini`, applied after restarting the game). On adds a stronger 4-tap sharpen step (taps 2 px away, strength 2.0) at the end of the frame in the Tonemap shaders. The result is clamped to the local min / max, so it cannot create halos, and Off leaves the stock output untouched. It costs only a little FPS. It also widens the clamp the TAA pass applies to the previous frame's colour (history clamp x2.5, stock = x1.0), which was throwing away fine detail; this costs no FPS and can leave slightly more trailing on fast motion. It sharpens soft edges, but cannot restore detail the game never rendered (the TAA upscale looks like it renders at 0.5 scale).

**TAA reconstruction (experimental, now OFF by default; `P3_TAA_RECON=1` enables it).** Device screenshots showed 2x2 point-sampled blocks in motion with it on, so it no longer ships by default. The TAA upscale (`TAA_frag_Opt`) only let 1 pixel in 4 take the new half-size sample each frame (a hard 0/1 gate from the jitter), so the picture converged slowly and softly even when standing still. With SHARP IMAGE On every pixel now takes the new sample of its own 2x2 block every frame, weighted by how close the jittered sample landed to the pixel centre (`exp(-14 * d^2)`); Off is the stock shader exactly. No extra texture reads, so almost no FPS cost. Not yet tested on a device. Build-time switch: `P3_TAA_RECON=0` removes it (the clamp widening stays). Only `TAA_frag_Opt` is patched (the variant the game prefers); `TAA_frag` and `TAA_frag_Plain` are untouched.

## NO JITTER (experimental, build-time, OFF by default)
`scripts/patch_no_jitter.py` removes the per-frame camera jitter. The game offsets the camera by a sub-pixel amount every frame (64-point sequence, amplitude 1.5 at the stock 0.5 TAA scale); the amplitude is computed by one instruction (`fmadd s1,s0,s2,s1` at 0x3a4e88 in v3.0.4), which becomes `movi d1,#0`, so the jitter is exactly 0 on every frame. With `P3_NO_JITTER=1` `patch_shaders.py` also makes the TAA upsample read the half-size frame bilinearly at each pixel's own uv (there is no sub-pixel sample position to snap to any more). Result: a picture that does not move between frames (no shimmer, no jitter dots). Trade-off: TAA can no longer gather sub-pixel detail, so edges are not anti-aliased by it and the half-size image looks like a plain bilinear upscale; it is meant to be combined with **native_res**. Tick **no_jitter** in a manual workflow run (or set `P3_NO_JITTER=1`). Only applied on v3.0.4 (site check, other versions are skipped). Not yet tested on a device.

## INDIRECT FULL (experimental, build-time, OFF by default)
`scripts/patch_indirect_full.py` raises the path tracing / indirect-light target size from 0.5 x the scene size (a quarter of the screen's pixels at the stock scale) to 1.0 x, by changing the hard-coded `INDIRECT_PASS_SCALE` 0.5 at its three places in v3.0.4 (`0x17305c` target creation, `0x177520` size asserts, `0x189c80` dynamic-resolution tier table; the three must stay equal). Path Tracing On is noisy and low-res and gets accumulated and upsampled, which is why it makes the image softer; this removes the low-res step. Cost: 4x the indirect pixels, a big FPS drop with Path Tracing On. Tick **indirect_full** in a manual workflow run (or `P3_INDIRECT_FULL=1`); best together with **native_res**. Site-checked, other versions are skipped. Not yet tested on a device.

## NATIVE RES (experimental, build-time, OFF by default)
`scripts/patch_native_res.py` sets the game's internal TAA scale (`AGAPI_screen_taa_scale`, stock 0.5) to 1.0, so the scene is drawn at full resolution instead of half size per axis and upsampled by TAA. This is the cause of the soft look at 100 % resolution. Cost: about 4x the pixels, so expect much lower FPS. The TAA shader's jitter pattern was written for 0.5, so check for shimmer or ghosting. Found by disassembly: the TAA shader hard-coded the 2x2 texel snap (constants 0.5 / 2.0), so a full-size source was sampled at the centre of a 2x2 block (a 2x2 box blur), which is why NATIVE RES stayed blurry. `patch_shaders.py` now takes the snap from the push constant `pc0.z` (= taa scale); at the stock 0.5 this is bit-exact, at 1.0 it samples each pixel's own texel. Not yet tested on a device. It costs a lot of FPS, so it is off by default. The call to `patch_native_res.py` had been dropped from `scripts/build.sh` by an earlier commit, so the native_res option did nothing in recent builds; it is wired in again. Tick **native_res** in a manual workflow run (or set `P3_NATIVE_RES=1`) to try it. Only applied on v3.0.4; other versions are skipped.

## Fixes: in-game rows and saved 120 FPS
`patch_menu.py` now also re-points the in-game (pause menu) Graphics page, so the REMOVE GRAIN row shows there too. The game saves Target FPS in a 6-bit field, so 120 was lost on restart; the chosen FPS is now also saved in `P3Patch.ini` (the file format is described under REMOVE GRAIN) and restored when the game loads its settings. Verified by emulation only; not tested on a device.

## v3.0.4 (versionCode 22)
`patch_fps.py` and `patch_menu.py` now carry site tables for both v3.0.3 and v3.0.4 (picked automatically from the library; any other build aborts). On v3.0.4 the 120 FPS option, the saved-FPS fix and the REMOVE GRAIN row (start menu and in-game) are active again. Sites were found by masked-signature search and verified by the scripts' own assertions; not tested on a device.

## Jump while walking/running (GTA V style)
Standing jump keeps the stock clip 29. A jump while moving plays a GTA V (Franklin pack) run-jump clip, `assets/jump_run.bin`, written into clip slot 10 (`P3_RUN_JUMP_CLIP`, default 10; 9 frames @30 fps like stock). `scripts/patch_jump.py` stores the real "standing" flag in a padding byte and makes the anim builder return the clip id (29 / slot), `scripts/patch_anim.py` fills the slot. `P3_RUNJUMP=0` disables both. Slot 57 was the first guess and was wrong: clips 56/57/58 are the per-weapon-state layers (57 = assault-rifle fire, weight ramped by a timer), so overwriting it made rifle shooting glitch (arms flailing). Slot 10 is not referenced by the character anim builder and is a 2-frame placeholder in the female file; if some pose looks wrong in game, try another id (never 56-58, 29). Verified by disassembly of the patched v3.0.4 lib and by decoding the patched anim files; not tested on a device.
Clip source: `tools/anim/make_gta_jump.py <male.dat> <ped.ifp> out.bin preview.png` (retargets JUMP_launch_R / JUMP_glide from ped.ifp via `gta_retarget.py`). Preview: `tools/anim/gta_jump_preview.png`.

## Render Distance (in-game slider)
`scripts/patch_menu.py` adds a second row to Options > Graphics (start menu and pause menu), after REMOVE GRAIN: **Render Distance**, a slider 25-100 % (default 100), same kind of row as Resolution (%). Same idea as the AdarshMPro mod: a hook on the entry of the perspective-projection builder (the function with the `far < 50000` assert; v3.0.3 `0x17bd28`, v3.0.4 `0x17c2c0`) scales the far plane: `far' = min(far, max(min(far, 50000) * pct / 100, 10000))`, so it never lengthens the view. The floor is 10000 (slider minimum 25 %) because the sky dome (radius about 4.2 km) and the sun are real geometry inside the far plane: with a far plane below that they get sliced (black band at the horizon, no sun, no far mountains). 100 % leaves the game untouched. It applies live. The percent is saved in `P3Patch.ini` (second byte of the grain word, so older files stay valid; 0 or out of range = 100). Verified by emulating the patched v3.0.4 code (table build, hook math); not tested on a device. `P3_MENU_PARTS` bit `0x20` is the hook (`P3_RUNTIME=0` removes the row and the hook).

## Render Distance also hides small objects (v3.0.4)
The Render Distance slider now also drives an object draw distance: a hook on the entry of the per-object batch adder (`0x1534d0`, `OBJ_AddToBatchInternal`) skips any object whose world bounding sphere (radius at `+0x8c4`, position = matrix translation `+0xa8`) is <= 15 m once its sphere edge is farther from the camera than `D = 150 + (pct-25) * 18.24` m (150 m at 25 %, ~1500 m at 99 %, off at 100 %). That covers small props (poles, bins, signs, fences), cars, people and any tree that is a normal object; buildings and other big objects are never culled. Trees that are baked into terrain blocks (`_GEOSTATE_AppendTreeImposter`) do not go through this path and are NOT hidden by it. Constants: `OBJ_R_MAX`, `OBJ_D0`, `OBJ_D100` in `scripts/patch_menu.py`; `P3_MENU_PARTS` bit `0x40` is the hook. v3.0.3 has no object hook (site not mapped). Verified by emulating the patched code (near/far/big/unset cases); not tested on a device.

Update: the far-plane scaling of Render Distance is now **off by default** (it cut the sky: the lower the slider, the bigger the black area). The slider now only drives the object draw distance (small props, trees, cars, people). `P3_MENU_PARTS=7f` turns the far-plane hook back on for testing.

## Scope button (FOV zoom) and stock Shoot icon
The custom bullet Shoot art is dropped: the Shoot button keeps its stock icon and the UI atlas `FE.amct` is no longer modified (`assets/glyphs/*` are unused leftovers). `scripts/patch_glyphs.py` now only adds one glyph to `Data/Additional/FE.dat`: id `0x2a2` (an empty entry in the stock file; no `mov/cmp/add/sub` immediate in `libpayback3.so` uses that id) gets the rect of the stock Shoot crosshair circle (atlas x 1461, y 23, 135x135, checked against the real atlas pixels). The `FE.dat` entry layout was read from the loader at `0x247a74`: u16 w, u16 h, then (if w is not 0xffff and w,h >= 1) s8 offset, u16 y, u16 x. `P3_GLYPHS=0` disables.

## FPS BOOST (in-game row, v3.0.4 only)
Options > Graphics has a fourth new row, **FPS BOOST** (Off / On, default Off, saved in `P3Patch.ini` as the 4th byte of the grain word, applied after restarting the game). Off = the stock shaders, bit-exact. On swaps a small set of shader modules for replacements built at patch time by `scripts/patch_licm.py` (run after `patch_shaders.py`, so the grain / sharpen sentinels are kept). `patch_menu.py` hooks the same place as the grain sentinel code (in front of both `vkCreateShaderModule` calls, loader `0x165c7c`): it looks the module up by (codeSize, FNV-1a of its words) in a table appended to the menu cave, mallocs a copy of the replacement (PLT `malloc` `0x5b3910`, `memcpy` `0x5b37f0`, both checked against the loader's own call sites), and points `pCode` / `codeSize` at it before the sentinel loop runs. The original buffer is untouched, so `_SpvNoteBindings` still sees the same Binding / DescriptorSet decorations (all decorations are checked identical). The copies are never freed (about 0.8 MB in total, once per module creation). The v3.0.4 sites are verified before patching; other versions skip it. `P3_LICM=0` removes the row and the swap code; `P3_CLOUD_STEP_SCALE` (default 0.75; 1.0 = no step change) is the step scale. The build needs `spirv-tools` (the workflow installs it).

What the On modules change (31 modules, listed in the build log):
1. **Fewer cloud march steps (look change), scale 0.75**, in `CloudTrace_comp[_Opt]` and `CloudPanorama_comp[_Opt]` (the names come from the debug info of the non-Opt modules):
   - `CloudMarch` main march: `numSteps` becomes `max(1, int(float(value) * 0.75))`. The value is the CPU-set uniform `steps.x` (CloudTrace) or push constant 0.2 (CloudPanorama), so the absolute count depends on the game's cloud quality: **25 % fewer main-march steps** (e.g. 16 becomes 12). The shader's step length is `1 / numSteps`, so the march covers the same distance with longer steps; the blue-noise jitter and TAA are unchanged. Expect slightly more noise / softer thin wisps at cloud edges.
   - CloudTrace fixed loops, only run for these weather effects: `CloudFunnel` 32 to 24 steps, `CloudAsh` 56 to 42, `CloudRainVeil` 12 to 9, with the step length constant (`range / N` or `1 / N`) changed to match, so the covered distance is the same.
   - Left alone on purpose: the light march (`numTaps` = `steps.y`; its step grows with the index, so fewer taps would shorten the shadow ray), `FogIntegrate` (every loop iteration writes its own image slice), `FogScatter` (only a 2-iteration loop), `CloudReconstruct` (neighbourhood filter loops, no march), `CloudShadow` (not requested).
2. **Loop-invariant code motion**: `spirv-opt --loop-invariant-code-motion` on every module where it moves at least 6 arithmetic / texture ops out of a loop (uniform loads, access chains and shuffles are not counted; instruction count unchanged). The measured gain on paper is small: e.g. `CloudTrace_comp_Opt` 29 ops, `DepthPyramid_comp_128_Opt` 34, `CloudNoiseShape_comp_Opt` 26, `FogIntegrate_comp_Opt` 20, `IndirectPass` only 2 (so it is not changed), and no texture fetches or divides are moved in the modules checked. Adreno's compiler may already hoist this (gain 0), and hoisting raises register pressure, which may slow some passes.

Every replacement is checked with `spirv-val`, and dropped (stock shader kept) if it is invalid, or if its decorations, entry points, execution modes, capabilities or sentinel constants differ. Verified: `spirv-val` on all 31, and emulation (Unicorn, `tools/licm/test_hook.py` and `test_row.py`) of the real patched code: every pack module with On / Off, swap by size + hash, no swap on a hash mismatch / missing table / malloc failure, the sentinel replacement on the copy, table build, and the ini load / save of the 4th byte. **Not verified: anything on a device** (the shaders are not compiled by a driver here, the FPS gain and the look change are untested).

Camera button (`tools/camera_btn/camera_btn.S`, injected by `scripts/patch_camera_btn.py`): the stock camera glyph `0x1a4`. In vehicles it sits right after the Radio button (hook at `0x20b1b8`) and cycles IN VEHICLE Third person -> First person -> Hood (`0x4272010`). On foot it is drawn next to the pause button (4.75 button widths right of it, hooks at `0x1ff624` and `0x1ff6b4`) and toggles ON FOOT Third person <-> First person (`0x4272014`). The on-foot button is hidden while driving: an in-vehicle flag byte is kept by hooks on the game's camera mode selector `0x26a02c` (its three value loads `0x26a054`, `0x26a0d4`, `0x26a0ec`, hooked with plain jumps because that function is a leaf that returns through x30; a `bl` there made it return into itself and froze the game on the splash screen), because the vehicle HUD function also runs on foot and cannot tell the two apart. Not tested on device yet.

Scope button (on foot, `tools/camera_btn/camera_btn.S`, injected by `scripts/patch_camera_btn.py`): drawn by the same on-foot HUD hook as the camera button, one slot right of it (1.25 button widths), with glyph `0x2a2`, centred on the camera button. Tap = toggle (same tap flag, hit test `0x203ae0` and click sound as the camera button; a second draw makes it look brighter while Scope is on). State byte: `0x537c498` (patch_menu zero page + 0x5c0), cleared when the vehicle HUD runs. Zoom: entry hook on the perspective projection builder `0x17c2c0` (s0 = FOV degrees, s1 aspect, s2 near, s3 far): while the state byte is 1 and near < 0.01, FOV is halved (about 2x zoom). Scene calls use near ~0.005, the HUD calls use near 10 (checked at the 10 callers), so the HUD is not zoomed. The hook is skipped if `P3_MENU_PARTS` has the 0x20 far-plane hook (it uses the same function entry).

Not done yet: Hold mode and the Customise entry with the Toggle/Hold popup (needs a 4th ON FOOT control slot), and removing the camera pull-in that happens while Shoot is held (the code for it is not found yet). Not built or tested on a device; verified only by running the patch chain on the stock v3.0.4 splits and disassembling the result.
