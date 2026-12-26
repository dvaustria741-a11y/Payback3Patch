# Payback3Patch

Builds a re-signed (and optionally patched) Payback 3 split APK set in GitHub Actions.

Target build: `net.apex_designs.pb3`, **versionCode 24 (v3.0.5)**. The build aborts on any other package or versionCode. For 3.0.3 / 3.0.4 use a commit from before the 3.0.5 port.

## 1. Place the original .apks (once)

1. Repo page > **Releases** > **Draft a new release**.
2. Tag: `base-apk` (create new tag on publish). Title: anything.
3. Attach `Payback_3_3_0_5_HQ.apks` (v3.0.5 with the HD textures bundled as `assets/hq_pack.zip`) (drag it in or use the attach box; GitHub allows 2 GB per asset).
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

## 3.0.5 port
All patches were moved from v3.0.4 to v3.0.5 by matching the two `libpayback3.so` files instruction by instruction (98.4 % matched). Sections below describe the patches; **addresses quoted in them are the 3.0.4 / 3.0.3 ones**, the scripts hold the current 3.0.5 addresses.
Changes besides addresses: the on-foot HUD pause-button draws are at `0x201210` / `0x2011e4`; the fog skip globals moved inside their page; the run-jump code now lives in the patch_menu cave (3.0.5 has no padding run big enough), so `patch_jump.py` runs after `patch_menu.py`; `radio_ui.bin` was built from `tools/radio_ui/radio_ui.c` with the 3.0.5 addresses.
Fix after the first 3.0.5 build crashed on start: the Target FPS list is at `+0x40c` of the settings block in 3.0.5 (`+0x408` in 3.0.4), so `patch_fps.py` now uses `ARR_OFF=0x40c` and asserts it against the game's own store. Checked by emulating the patched init code next to the stock code (same list on a 60 Hz display; 120 added first on a 120 Hz one). **Not tested on a device.**
Verified: `scripts/build.sh` completes on the 3.0.5 HQ set; patched words and embedded addresses compared against the patched 3.0.4 library. **Not tested on a device.** The `tools/licm/test_*.py` emulation tests still use 3.0.4 addresses and were not run.

## 120 FPS
`scripts/patch_fps.py` adds **120** to the in-game Graphics > Target FPS list (list becomes 120 / 60 / 40 / 30). It is only offered when the display runs at about 120 Hz (the game's own refresh-rate check), so other phones keep the old list. 120 is the first entry, so it is the default on a fresh install; pick another value in the menu if a setting was saved earlier. Patches the arm64 `libpayback3.so` (init list, label blocks, phrase lookup for the "120" text), no Phrases file change. Workflow input `fps120` (default on); `P3_FPS120=0` disables. Verified by emulating the patched code; not yet tested on a device.

## REMOVE GRAIN (in-game row)
`scripts/patch_menu.py` adds one row to Options > Graphics (after Shutter Angle): **REMOVE GRAIN** (Off / On, default Off). It replaces the old MIP BIAS / TAA FLOOR / INDIRECT BLEND rows and their mip-bias, TAA-floor and indirect-blend patches, which are gone. TAA, indirect-light blending and texture mips are the stock game again, so the setting adds no blur, lag or shimmer.
The grain comes from three per-frame random sources, and `scripts/patch_shaders.py` makes all of them switchable by one constant `S`: the stochastic motion-blur dither in the Tonemap shaders, the PCF/contact-shadow noise in the directional light shaders (30 modules) and the blue-noise seed of the indirect light (8 IndirectPass modules). Each noise value `x` becomes `x*S + C*(1-S)`: `S = 1.0` is bit-exact the original shader, `S = 0.0` is a constant, i.e. no noise. `S` is a sentinel float constant in the SPIR-V; a hook in front of both `vkCreateShaderModule` calls replaces it with 1.0 (Off) or 0.0 (On) from the saved setting. The choice is saved in `P3Patch.ini` next to the game's `Payback.ini` and applies after restarting the game (shader modules are created at launch). `P3Patch.ini` is now 12 bytes (magic `P3P2`, grain, Target FPS); an older file is ignored once. `P3_RUNTIME=0` removes the row and bakes grain removal into the shaders (`P3_REMOVE_GRAIN=0` leaves them untouched). Not tested on a device (checked by disassembling the generated code and by structural checks of every patched SPIR-V module).
REMOVE GRAIN On now also turns the camera jitter off (see NO JITTER below).

Beyond the sun shadows and motion-blur dither, REMOVE GRAIN also covers headlight shadow and fog jitter, leaf speckle on trees, terrain layer-pick noise, particle alpha dither, volumetric fog blue noise, and vehicle paint, glass, emissive and water dithers.

## SHARP IMAGE (in-game row)
Options > Graphics has a **SHARP IMAGE** row (Off / On, default Off, saved in `P3Patch.ini`, applied after restarting the game). On adds a stronger 4-tap sharpen step (taps 2 px away, strength 2.0) at the end of the frame in the Tonemap shaders. The result is clamped to the local min / max, so it cannot create halos, and Off leaves the stock output untouched. It costs only a little FPS. It also widens the clamp the TAA pass applies to the previous frame's colour (history clamp x2.5, stock = x1.0), which was throwing away fine detail; this costs no FPS and can leave slightly more trailing on fast motion. It sharpens soft edges, but cannot restore detail the game never rendered (the TAA upscale looks like it renders at 0.5 scale).

**TAA reconstruction (experimental, now OFF by default; `P3_TAA_RECON=1` enables it).** Device screenshots showed 2x2 point-sampled blocks in motion with it on, so it no longer ships by default. The TAA upscale (`TAA_frag_Opt`) only let 1 pixel in 4 take the new half-size sample each frame (a hard 0/1 gate from the jitter), so the picture converged slowly and softly even when standing still. With SHARP IMAGE On every pixel now takes the new sample of its own 2x2 block every frame, weighted by how close the jittered sample landed to the pixel centre (`exp(-14 * d^2)`); Off is the stock shader exactly. No extra texture reads, so almost no FPS cost. Not yet tested on a device. Build-time switch: `P3_TAA_RECON=0` removes it (the clamp widening stays). Only `TAA_frag_Opt` is patched (the variant the game prefers); `TAA_frag` and `TAA_frag_Plain` are untouched.

## NO JITTER (linked to REMOVE GRAIN)
NO JITTER is no longer a separate workflow checkbox: the in-game **REMOVE GRAIN** row now also switches the camera jitter off (On) or leaves the stock jitter (Off). Applies after a restart, like the grain itself.
The game offsets the camera by a sub-pixel amount every frame (64-point sequence, amplitude 1.5 at the stock 0.5 TAA scale); the amplitude is computed by one instruction (`fmadd s1,s0,s2,s1` at 0x3a4e88 in v3.0.4). `patch_menu.py` jumps from there to a cave hook (`h_jit`): it runs the original instruction, then `movi d1,#0` when the jitter latch is non-zero. The latch (`VAL_JIT`, .bss + 0x3f0) is a copy of the REMOVE GRAIN index that the shader hook writes every time it builds a shader module, so the jitter always agrees with the value the shaders were built with (shaders only change after a restart; the row value itself can change live).
`patch_shaders.py` changes only `TAA_frag_Opt`: with a jitter of 0 there is no sub-pixel sample position to snap to, so every pixel must read the half-size frame bilinearly at its own uv. The FMix weight `M` (1 - gate) becomes `M*S + (1,1)*(1-S)` with the same sentinel float `S` as the grain (`S = 1.0` Off is bit-exactly the stock weight, `S = 0.0` On is the plain bilinear upsample). Result with REMOVE GRAIN On: a picture that does not move between frames (no shimmer, no jitter dots). Trade-off: TAA no longer gathers sub-pixel detail, so edges are not anti-aliased by it and the half-size image looks like a plain bilinear upscale (best with **native_res**). Only v3.0.4 (site check of the instruction and its neighbour word; v3.0.3 has no jitter hook). `P3_JITTER_LINK=0` removes the link (REMOVE GRAIN is grain only again). `P3_NO_JITTER=1` is the old always-on build-time variant (`patch_no_jitter.py`, no row involved; the hook is then not installed) and is not offered in the workflow any more.
Verified: `spirv-val` passes on the patched TAA_frag_Opt, the SPIR-V diff shows exactly the weight change, the hook and latch disassemble as intended. NOT verified on a device.

## INDIRECT FULL (experimental, build-time, OFF by default)
`scripts/patch_indirect_full.py` raises the path tracing / indirect-light target size from 0.5 x the scene size (a quarter of the screen's pixels at the stock scale) to 1.0 x, by changing the hard-coded `INDIRECT_PASS_SCALE` 0.5 at its three places in v3.0.4 (`0x17305c` target creation, `0x177520` size asserts, `0x189c80` dynamic-resolution tier table; the three must stay equal). Path Tracing On is noisy and low-res and gets accumulated and upsampled, which is why it makes the image softer; this removes the low-res step. Cost: 4x the indirect pixels, a big FPS drop with Path Tracing On. Tick **indirect_full** in a manual workflow run (or `P3_INDIRECT_FULL=1`); best together with **native_res**. Site-checked, other versions are skipped. Not yet tested on a device.

## NATIVE RES (experimental, build-time, OFF by default)
`scripts/patch_native_res.py` sets the game's internal TAA scale (`AGAPI_screen_taa_scale`, stock 0.5) to 1.0, so the scene is drawn at full resolution instead of half size per axis and upsampled by TAA. This is the cause of the soft look at 100 % resolution. Cost: about 4x the pixels, so expect much lower FPS. The TAA shader's jitter pattern was written for 0.5, so check for shimmer or ghosting. Found by disassembly: the TAA shader hard-coded the 2x2 texel snap (constants 0.5 / 2.0), so a full-size source was sampled at the centre of a 2x2 block (a 2x2 box blur), which is why NATIVE RES stayed blurry. `patch_shaders.py` now takes the snap from the push constant `pc0.z` (= taa scale); at the stock 0.5 this is bit-exact, at 1.0 it samples each pixel's own texel. Not yet tested on a device. It costs a lot of FPS, so it is off by default. The call to `patch_native_res.py` had been dropped from `scripts/build.sh` by an earlier commit, so the native_res option did nothing in recent builds; it is wired in again. Tick **native_res** in a manual workflow run (or set `P3_NATIVE_RES=1`) to try it. Only applied on v3.0.4; other versions are skipped.

## Fixes: in-game rows and saved 120 FPS
`patch_menu.py` now also re-points the in-game (pause menu) Graphics page, so the REMOVE GRAIN row shows there too. The game saves Target FPS in a 6-bit field, so 120 was lost on restart; the chosen FPS is now also saved in `P3Patch.ini` (the file format is described under REMOVE GRAIN) and restored when the game loads its settings. Verified by emulation only; not tested on a device.

## v3.0.4 (versionCode 22)
`patch_fps.py` and `patch_menu.py` now carry site tables for both v3.0.3 and v3.0.4 (picked automatically from the library; any other build aborts). On v3.0.4 the 120 FPS option, the saved-FPS fix and the REMOVE GRAIN row (start menu and in-game) are active again. Sites were found by masked-signature search and verified by the scripts' own assertions; not tested on a device.

## Jump while walking/running (GTA V style)
Standing jump keeps the stock clip 29. A jump while moving plays a GTA V (Franklin pack) run-jump clip, `assets/jump_run.bin`, written into clip slot 35 (`P3_RUN_JUMP_CLIP`, default 35; slot 10 was used before, but it is the stock seated pose of vehicles, so passengers played the jump; 9 frames @30 fps like stock). `scripts/patch_jump.py` stores the real "standing" flag in a padding byte and makes the anim builder return the clip id (29 / slot), `scripts/patch_anim.py` fills the slot. `P3_RUNJUMP=0` disables both. Slot 57 was the first guess and was wrong: clips 56/57/58 are the per-weapon-state layers (57 = assault-rifle fire, weight ramped by a timer), so overwriting it made rifle shooting glitch (arms flailing). Slot 10 is not referenced by the character anim builder and is a 2-frame placeholder in the female file; if some pose looks wrong in game, try another id (never 56-58, 29). Verified by disassembly of the patched v3.0.4 lib and by decoding the patched anim files; not tested on a device.
Clip source: `tools/anim/make_gta_jump.py <male.dat> <ped.ifp> out.bin preview.png` (retargets JUMP_launch_R / JUMP_glide from ped.ifp via `gta_retarget.py`). Preview: `tools/anim/gta_jump_preview.png`.

## Knife: natural hold + 4 attacks (v3.0.4)
- **Holding:** the arms are the stock ones, same as with the pistol (no knife stance).
- **Attacking:** each attack plays the next move: slash, backhand, stab, overhead, then repeats. The arms blend in and out with the attack timer.
- **Smoother moves (v3.0.5):** backhand, stab and overhead now twist and lean the chest (spine bones 3/4/5, head counter-rotates), keep a bent elbow, and have wind-up, fast strike, follow-through and recover. Left arm raised as a guard. Overhead follow-through ends with the blade forward-down instead of straight down; the overhead is slower and heavier (longer wind-up, chop peaks later with a softer ease).

`tools/anim/make_attacks.py` builds `assets/knife.bin` (clip 50, 4 x 30 frames; slash from the GTA SA "Better Animations" pack, the other three posed by script). `scripts/patch_knife.py` hooks the knife block of the anim builder (`0x1261e0` phase, `0x12642c` weight) and keeps a per-character attack counter at `.bss + 0x600`. `P3_KNIFE=0` disables.

Verified: hooks emulated on the real v3.0.4 lib code addresses (phase/weight per attack, pistol unchanged), patch scripts apply, poses checked on stick figures (`tools/anim/knife_preview.png`), forward kinematics of the written quaternions matches the intended arm and blade directions (0.00 deg error). Only `assets/knife.bin` changed; the hooks are untouched. Not tested on a device. The moves are visual only; hit logic is the game's own.

## Render Distance (in-game slider)
`scripts/patch_menu.py` adds a second row to Options > Graphics (start menu and pause menu), after REMOVE GRAIN: **Render Distance**, a slider 25-100 % (default 100), same kind of row as Resolution (%). Same idea as the AdarshMPro mod: a hook on the entry of the perspective-projection builder (the function with the `far < 50000` assert; v3.0.3 `0x17bd28`, v3.0.4 `0x17c2c0`) scales the far plane: `far' = min(far, max(min(far, 50000) * pct / 100, 10000))`, so it never lengthens the view. The floor is 10000 (slider minimum 25 %) because the sky dome (radius about 4.2 km) and the sun are real geometry inside the far plane: with a far plane below that they get sliced (black band at the horizon, no sun, no far mountains). 100 % leaves the game untouched. It applies live. The percent is saved in `P3Patch.ini` (second byte of the grain word, so older files stay valid; 0 or out of range = 100). Verified by emulating the patched v3.0.4 code (table build, hook math); not tested on a device. `P3_MENU_PARTS` bit `0x20` is the hook (`P3_RUNTIME=0` removes the row and the hook).

## Render Distance also hides small objects (v3.0.4)
The Render Distance slider now also drives an object draw distance: a hook on the entry of the per-object batch adder (`0x1534d0`, `OBJ_AddToBatchInternal`) skips any object whose world bounding sphere (radius at `+0x8c4`, position = matrix translation `+0xa8`) is <= 15 m once its sphere edge is farther from the camera than `D = 150 + (pct-25) * 18.24` m (150 m at 25 %, ~1500 m at 99 %, off at 100 %). That covers small props (poles, bins, signs, fences), cars, people and any tree that is a normal object; buildings and other big objects are never culled. Trees that are baked into terrain blocks (`_GEOSTATE_AppendTreeImposter`) do not go through this path and are NOT hidden by it. Constants: `OBJ_R_MAX`, `OBJ_D0`, `OBJ_D100` in `scripts/patch_menu.py`; `P3_MENU_PARTS` bit `0x40` is the hook. v3.0.3 has no object hook (site not mapped). Verified by emulating the patched code (near/far/big/unset cases); not tested on a device.

Update: the far-plane scaling of Render Distance is now **off by default** (it cut the sky: the lower the slider, the bigger the black area). The slider now only drives the object draw distance (small props, trees, cars, people). `P3_MENU_PARTS=7f` turns the far-plane hook back on for testing.

## Scope button (real aim) and stock Shoot icon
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

Radio panel v3 (`tools/radio_ui/`, injected by `scripts/patch_radio_ui.py`, art in `assets/radio_v3/`): a GTA-style strip at the top of the screen that the stock radio button opens. A dark top fade sits behind five square tiles that all show one shared cover (the current song has the white frame and a number badge; tapping a tile plays that song), prev/next arrows, a thin position bar, the song title with an animated equalizer, an ON/OFF switch, a next-station disc and a close button. Everything is drawn with vertex-colour alpha (fades in, side tiles are see-through). The 19 sprites are packed by `patch_radio_ui.py` into the free UI atlas area `0,1752,1187x296`; text uses the game's own text function. The game is not paused or blurred (only dimmed by the fade). Regenerate `sprites.h` with `python3 tools/radio_ui/make_sprites.py`, rebuild the blob with `python3 tools/radio_ui/build.py`, preview with `tools/radio_ui/preview.py`, check the patcher with `tools/radio_ui/test_patch.py`. Not tested in game.

**Real aim:** tap Scope to toggle aiming (brighter while on; cleared in a vehicle). Scope acts as a held Shoot with the shot removed: `aim_hook` (`0x2e18fc`, button input) marks Shoot as held for the local player in the game's fire table, so camera, aim drag, facing and player update all see it, and `fire_hook` (`0x2c9d98`, weapon update) clears the fire flag right after the shot timer is reset, before anything is fired. Holding the real Shoot button shoots normally. No effect unarmed, with the knife or with weapon ids 3, 0xe and 0x14. Checked by emulating the hooks and applying the patch chain; not yet tested on a phone.

Scope button (on foot, `tools/camera_btn/camera_btn.S`, injected by `scripts/patch_camera_btn.py`): drawn by the same on-foot HUD hook as the camera button, one slot right of it (1.25 button widths), with glyph `0x2a2`, centred on the camera button. Tap = toggle aim (same tap flag, hit test and click sound as the camera button).

Not done yet: Hold mode and the Customise entry with the Toggle/Hold popup (needs a 4th ON FOOT control slot), and removing the camera pull-in that happens while Shoot is held (the code for it is not found yet). Not built or tested on a device; verified only by running the patch chain on the stock v3.0.4 splits and disassembling the result.

### FPS BOOST: fog volume every 2nd frame (v3.0.4 only)
Same FPS BOOST On/Off value (read from the menu cave's data page and latched on the first fog frame, so it also applies after a restart). `scripts/patch_fogskip.py` (runs after `patch_licm.py`, appends ~120 bytes to the menu cave) hooks the fog function `0x3c3630`: on every 2nd frame it jumps from `0x3c36b8` to the function epilogue `0x3c3724`, skipping both fog volume passes (FogScatter pipeline `0x5e`, FogIntegrate `0x5f`) including the ping-pong flip `[0x448f3f4]`, so the volume and its index stay exactly as the last run left them. A second hook at `0x3c3794` (where the game clears flag `0x448f259` after the pipeline `0x60` pass) forces the next frame to run, and frames on the `0x448f272` event path never reach the first hook, so they always run. Off = unchanged game code. Original words at all sites and jump targets are checked before patching; other versions skip it. `tools/licm/test_fogskip.py` emulates the real patched bytes (Off = stock, On alternates, latch, force-run, registers preserved).

Known trade-off: FogScatter reprojects its history with the previous frame's matrix, so on the run frame after a skipped frame the history blend is one frame of camera motion off, and the skipped frame shows the previous fog volume. The volume is very coarse (24x12x16), so this should be hard to see, but it has not been looked at on a device.

Clouds are NOT skipped: CloudReconstruct reprojects its history with per-update values from the cloud uniforms (`camDelta`, `windDelta`, `frame`, `dynResTierPrev`), and its output is a full-resolution screen-space image. Skipping Trace / Reconstruct would show screen-glued clouds on camera rotation and misregister the history on the next run frame, which would be a visible change. CloudPanorama (the sky capture) feeds a 4-slot CPU readback ring that advances every frame, so it is also left alone.

### SHADOWS: new "Off" option on the real Shadows row (v3.0.4 only)

Options > Graphics > SHADOWS now cycles Low / Normal / Contact hardening (sun only) / Contact hardening (sun+moon) / **Off**. Off is stored in
`P3Patch.ini` (bit 31 of the last word), because the game's own `Payback.ini` loader clamps the saved value to 1..3. Like FPS BOOST it takes effect after a restart.

What Off does (all sites checked against the v3.0.4 bytes, any other lib is left alone):
- **Row** (`patch_menu.py`): the stock row `0xf3f` (value `0x42720dc`) gets a 5-entry option list ending with the game's own "Off" text (`0x820`); Off = value 4.
- **Loader** `0x37dd04` (`str w8,[x21,#0x1dc]`): when `P3Patch.ini` says Off, 4 is stored instead of the clamped saved value.
- **Apply function** `0x180bac`: its `flag == 0` path clamps the value to <= 1; the hook keeps 4. Every other reader treats 4 like Normal.
- **Shaders** (`shadow_variants.py`, table in `patch_licm.py`): the 38 modules that sample a shadow map with hardware depth compare
  (Light_Directional*, Light_Spot_Single_*Shadowed, Light_PortraitSky; all variants) get a copy where every `OpImageSampleDref*` result is 1.0 (fully lit) and the
  "every tap blocked" paths (phi inputs / returns of 0.0 next to Dref values) are 1.0 too. All pass `spirv-val`. Swapped at start-up when Off was read from `P3Patch.ini`.
- **Casters** `0x154c80` (`OBJ_AddToShadowMap`): returns at once when Off was latched at start-up, so no shadow casters are queued (this is where the FPS comes from).

Not touched: screen-space contact shadows (`ScreenShadow` in the Light_Directional shaders) and baked / ambient occlusion. Tests: `tools/licm/test_shadowoff.py`, `test_hook.py` (both gates), `test_row.py`.
Verified here: spirv-val, Unicorn emulation of the real patched bytes. Not verified: on a device (look, FPS gain).

## Custom HUD images
PNGs listed in `assets/hud/hud.json` are drawn on the HUD, on foot and/or in vehicle, in their own flat colours. A test badge (red, green, blue dots) is enabled under the camera button. The original PNGs and `hud.json` are also stored untouched in `base.apk` at `assets/p3patch/hud/`. Guide: `docs/CUSTOM_HUD.md`. Verified by emulation and patch run only; not tested on a device.

## Scope button icon
The Scope button now uses its own crosshair (`assets/glyphs/scope_135.png`, white + alpha) instead of the stock Shoot crosshair; `scripts/patch_glyphs.py` writes it into `FE.amct`. The Shoot button is unchanged. Patch run checked; not tested on a device.

## Fix: Scope icon colour, atlas is RGBA4444 (3.0.5)
The UI atlas `FE.amct` is RGBA4444, not luminance + alpha (details and evidence in `docs/CUSTOM_HUD.md`). The old code wrote one byte into both halves of every 16-bit pixel, so the Scope icon got R=B high and G low: pink with green edges. `tools/atlas/rgba4444.py` now writes the pixels; the Scope icon and the HUD image feature use it, and HUD images are shown in their real colours. The LOG button (frame time recorder) is removed, the lag investigation is paused. Checked: atlas pixels decoded back after the patch (white, alpha only), a temporary red / green / blue test image, and an emulation of the on-foot hook chain (`tools/camera_btn/test_hooks.py`). **Not tested on a device.**

### Health bar
A thin bar with a heart disc under the minimap (art from `assets/hud/src/bars_sheet.png`, cut by `tools/hud/make_health_art.py`), fill colour `#E58AA5`. The game has no health bar of its own.
- Health is the `int16` at `+0x600` of the local ped (full value is not fixed: spawn gives 125 through `0x38baec`, other spawn branches 100 or 800, so the bar divides by the highest value seen on that ped, minimum 100); the ped is found like the Scope code does it: slot `0x2faeb70`, table `0x2fb2d40`, ped pointers `0x2faed38`.
- The ped pointer and its health are read through a non-blocking pipe (`pipe2`/`write`/`read` raw syscalls, EFAULT on a bad address) so a freed or stale ped cannot crash the game; any failed read draws no bar.
- The bar is always visible while there is a local ped (the earlier show-on-change timing is not used). Nothing is drawn without a local ped.
- Art is generated by `python3 tools/hud/make_health_art.py`, which also writes `assets/hud/hud.json`: the frame has a transparent margin (the heart disc is not clipped), the bar is 75% of the sheet's length, frame and fill are drawn at their exact PNG size (one scale), and the fill covers the whole inside of the bar plus 1 px under the outline (no gap below it). The bar sits 0.9 pause-button heights closer to the minimap than before (`LIFT` in the script).
- `tools/hud/hud.c` layers `health_fill` (5, cropped to the health fraction) and `health_frame` (6); position and size are in `assets/hud/hud.json` (`dx`/`dy` in pause-button sizes, `height` in px). Test: `python3 tools/hud/test_health.py <split_config.arm64_v8a.apk>`.

## Helmet shop (step 1 of 5, work in progress)
Goal: a helmet shop (keeper NPC, buy screen with preview, helmet pin on the pause map, HUD helmet button with put-on animation, less damage, bikes only, off again when you get off the bike). Step 1 only adds the **shop spot**.
`scripts/patch_helmet_shop.py` (code: `tools/helmet_shop/helmet_shop.c`, blob `assets/helmet_shop.bin`) redirects the `bl SHOP_Init` (`0x3fddbc`) at `0x3d26bc` in the level loader to `hook_shop_init`. At that moment the level's loc lists are filled and `SHOP_Init` has not yet sized its keeper table. The hook appends one entry to each of the four shop lists (loc types 10 Shop counter spot, 11 ShopWeapon (first float = weapon id), 12 Shopkeeper, 13 ShopkeeperFacing; pointer table `0x455f8e0`, counts `0x455f950`, capacities `0x455f988`, 12 byte entries, grown like the game does it with `realloc` `0x5b5bc0`), copied from shop 0 (the keeper = the one nearest to its counter) and moved by `SHOP_DX` / `SHOP_DZ` (7 m east, constants in `helmet_shop.c`), then runs the real `SHOP_Init`. It does nothing if the lists are empty or if the copy is already there.
For now the new spot is a **copy of the gun shop** (same weapon, same pin). It does not sell helmets yet. Open questions that only a device test answers: does a keeper ped appear at the new spot, is the spot inside a wall (7 m east is a guess), and does the map show a second gun pin.
Verified: patch chain applies on the v3.0.5 set, `python3 tools/helmet_shop/test_helmet_shop.py <patched split_config.arm64_v8a.apk>` (unicorn, real patched bytes, fake lists: new entries, second call adds nothing, empty lists, real `SHOP_Init` reached). **Not tested on a device.** Rebuild the blob with `python3 tools/helmet_shop/build.py` (needs `ziglang pyelftools`).

### Helmet core (`scripts/patch_helmet.py`, `tools/helmet/helmet.c`)
- A **helmet icon button** (glyph `0x2a3`, `assets/glyphs/helmet_100.png`, 100 x 100 like the stock Camera glyph, atlas rect 1190,1840; added by `patch_glyphs.py`; left side, 47% down, below the health bar); tap toggles it. White while off, green and drawn twice while on. It exists only while the local ped is driving: the game's own test from `0x26be3c` (ped `+0x648` vehicle not null and byte `+0x7e4` == 2), read fault-safe like the health bar. The vehicle HUD call `0x215230` also runs on foot, so its vehicle argument is not used. Not driving = button hidden and helmet off (checked in the frame loop too).
- While on, 2/5 of every health loss of the local ped (int16 at ped `+0x600`) is given back each frame; a hit that takes health to 0 is not undone.
- **Probe line** under the button, `V a b c`: three bytes of the vehicle's type info (vehicle = ped `+0x648`, type info = `vehicle+0x18`: `+0x4a0`, `+0x4b6`, `+0x41`), to be read on a device on a bike and in a car so the bike-only rule can be written. It is removed once the rule is known.
- Chains onto the two sites `patch_radio_ui.py` already redirects (`0x215230` vehicle HUD, `0x329ea4` frame loop): the existing `bl` target is read at patch time. State at patch_menu zero page + `0x700`.
- No put-on animation, no helmet model, no shop item yet. Rebuild the blob: `python3 tools/helmet/build.py` (needs `ziglang pyelftools`). Emulation test on the patched lib: `python3 tools/helmet/test_helmet.py <patched split_config.arm64_v8a.apk>`. **Not tested on a device.**

## Parkour and climbing (v7)
Hand-authored parkour (new clip, nothing from GTA). **Run at a low obstacle (0.55-1.15 m) and the character vaults it by itself** (no jump needed). **Jump towards a ledge or wall up to 2.8 m**: reach, hang, pull up by itself (muscle-up, knee onto the ledge) and stand on top; Jump while hanging pulls up at once. Walking into walls, curbs, cars and props do nothing. `P3_CLIMB=0` disables.
- **Animation** (`tools/anim/make_parkour.py`, `parkour_pose.py`, preview `tools/anim/parkour_preview.png`, `assets/climb.bin/.json`): 97 frames in slot 35 (frames 0-8 stay the moving-jump clip): reach 9-20, hang 21-33, pull 34-56, stand 57-75, vault 76-96, written pose by pose and checked as stick figures. `scripts/patch_anim.py` writes it.
- **Code** (`tools/climb/climb.c`, `build.py`, blob `assets/climb_code.bin`, `scripts/patch_climb.py`, `docs/CLIMB.md`): same hooks as before (tick `0x2d8260`, anim `0x127314`, jump `0x2d6c40`). The body path is derived from the clip (hand position per frame, `assets/climb_tab.json`) so the hands stay on the ledge.
- Verified: unicorn test `python3 tools/climb/test_climb.py [wall_height]` (ledges 1.3 / 1.9 / 2.7 m, running jump, auto vault, no climb when walking / on a curb / on a too-high wall, no wall penetration, registers preserved). **Not tested on a device.**
