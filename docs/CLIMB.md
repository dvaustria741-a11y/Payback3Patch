# Parkour / climbing: notes for the next person
Code: `tools/climb/climb.c` (build: `python3 tools/climb/build.py`, clang-18 + ld.lld), patch: `scripts/patch_climb.py`, clip: `tools/anim/make_climb.py`. v3.0.5 offsets, all read from the lib:
- Ped (OBJECT): pos `+0x1cc/1d0/1d4` (x, y up, z); velocity `+0x210/214/218` in m per physics tick; desired-move vector `+0x4f0/+0x4f8`; health i16 `+0x600`; vehicle `+0x648`. The game's jump sets vy `+0x214 = 0x3dc80577`.
- Player update `0x2d2a24`: physics step early (`0x2d3b80`), input code `0x2d4e5c`, `bl 0x364ac8` (store move vector) at `0x2d8260` = our tick hook, so a velocity written there is used by the next tick's step.
- Anim builder `0x125190`: moving-jump layer builder `0x364adc(ped, float* phase_frac, float* weight)` returns the clip id; called at `0x127314`. Hook returns clip 35, weight 1.0 (a weight > 0.9999 replaces all other layers), phase = frame/8.
- Rays: `0x50eec8(float origin[3], float dir[3], void** hit, s0 = tmin, s1 = tmax)` -> hit t (>= tmax = miss); hit record normal at `+4` (nx, ny up, nz). Static world only; dynamic objects `0x369ab0` are not used yet.
- State at BSS `0x537ed00` (free block up to `0x537ee58`). Clip frame map: `assets/climb.json` (run_jump 0-8, reach 9-28, hang 31-54, pull 57-91, stand 94-118, vault 119-140).
- Untested on a device: see README.
