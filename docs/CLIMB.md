# Parkour / climbing: notes for the next person
Code: `tools/climb/climb.c` (build: `python3 tools/climb/build.py`, clang-18 + ld.lld), patch: `scripts/patch_climb.py`, clip: `tools/anim/make_climb.py`. v3.0.5 offsets, all read from the lib:
- Ped (OBJECT): pos `+0x1cc/1d0/1d4` (x, y up, z); velocity `+0x210/214/218` in m per physics tick; desired-move vector `+0x4f0/+0x4f8`; health i16 `+0x600`; vehicle `+0x648`. The game's jump sets vy `+0x214 = 0x3dc80577`.
- Player update `0x2d2a24`: physics step early (`0x2d3b80`), input code `0x2d4e5c`, `bl 0x364ac8` (store move vector) at `0x2d8260` = our tick hook, so a velocity written there is used by the next tick's step.
- Anim builder `0x125190`: moving-jump layer builder `0x364adc(ped, float* phase_frac, float* weight)` returns the clip id; called at `0x127314`. Hook returns clip 35, weight 1.0 (a weight > 0.9999 replaces all other layers), phase = frame/8.
- Rays: `0x50eec8(float origin[3], float dir[3], void** hit, s0 = tmin, s1 = tmax)` -> hit t (>= tmax = miss); hit record normal at `+4` (nx, ny up, nz). Static world only; dynamic objects `0x369ab0` are not used yet.
- State at BSS `0x537ed00` (free block up to `0x537ee58`). Clip frame map: `assets/climb.json` (run_jump 0-8, reach 9-28, hang 31-54, pull 57-91, stand 94-118, vault 119-140).
- Untested on a device: see README.

## v4 (ledge climb changes; read from the lib, emulated only)
- Hang: after the reach the climb stays in mode 2 (hang clip frames 31-54 ping-pong, ped held still) until Jump is pressed again (>15 ticks into the hang), then the pull-up runs. Jump press = byte `w1` of the player jump call `bl 0x365044` at `0x2d6c40` (the game clears the byte right after), recorded by `hook_jump` into `State.jmp`.
- Weapon: the ped's displayed weapon id is `+0xadc` (synced from the selected weapon `+0x604`); the game holsters with `+0xadc = 0x14`, `+0xb08 = 0`, `+0xb10 = 0` (see `0x3e27d4`) and restores by copying `+0x604` back (`0x3e173c`). The climb does the same every tick and restores at the end.
- Motion: cubic Hermite path (speed continuous, tangent 0 at holds) and `v = path speed + 0.6 * error` instead of a stop-and-go smoothstep per segment, to remove the camera shake.
- State fields appended after `nk`: `jmp`, `wpn`, `hang` (size 184 of the 0x118 free block).

## v5
- Trigger: after the game's jump starts the climb checks every 2nd tick for 44 ticks (until landing), tries the move direction and +-23 degrees, wall rays at 0.5 m and 1.3 m, 1.5 m long, top up to 2.9 m above the ground as long as the hands reach it (top - feet <= 2.15 m). The top must continue to the stand point (a thin railing no longer starts a climb).
- Facing: the desired-move vector (+0x4f0/+0x4f8) is zeroed every tick of the climb, so the stick does not turn the character (emulated only; if it still turns, the facing is read from another field).
- State: `air` appended after `hang`.

## v6: running jump climb
- A jump while running (horizontal speed > 0.06 m/tick at the jump start) sets `State.quick`: the climb starts in the leap (clip frame 16, skipping the crouch) and plays at rate 1.3 instead of 0.8 (about 50 ticks from reach to standing, plus the hang wait). The hang still waits for Jump. A standing jump is unchanged. There is no climb without a jump (an earlier try with that was removed).
- Uses the existing clip frames; no new bone data (the GTA pack is not in the repo). `RUNV=0.09 python3 tools/climb/test_climb.py 1.6` emulates the running jump.

## v7: new animation, easy triggers, auto vault (current)
- **Clip** (`tools/anim/make_parkour.py` + `parkour_pose.py`, preview `tools/anim/parkour_preview.png`): slot 35 = the 9 moving-jump frames + 88 NEW frames authored from scratch (no GTA data): reach 9-20, hang 21-33, pull 34-56, stand 57-75, vault 76-96 (`assets/climb.json`). Poses are limb segment angles, solved onto the 33-bone skeleton by aiming every bone at a world direction. Reference: parkour video (leap, hang, chest to the ledge, knee up, press, stand; speed vault with one hand plant). `python3 tools/anim/make_parkour.py assets/ObjCharacterAnimMale.dat assets/jump_run.bin assets/climb.bin` rewrites the clip, `climb.json` and `climb_tab.json`.
- **Hand anchored path**: `climb_tab.json` holds, per clip frame, how far the hands are in front of the pelvis and how high above the feet. `tools/climb/build.py` turns it into `climb_tab.h` (`HF[]`, `HU[]`), and `climb.c` puts the pelvis so the hands sit on the ledge edge in every pull frame (pelvis never closer than `SO_MIN` = 0.32 m to the wall; low ledges keep the feet on the ground). After the press the body rises along the wall, then moves forward over the top (no cutting through the edge).
- **Triggers**: (1) after the game's jump, 60 ticks (was 44) of checks every 2nd tick, wall rays at knee/waist/chest up to 2.0 m (was 1.5), ledges up to 2.8 m (was 2.15 m reach test; the body may be lifted 1.1 m towards the hang spot). (2) AUTO VAULT: running (> ~0.055 m/tick, stick pushed the same way as the velocity) into an obstacle 0.55-1.15 m high within 1.0 m vaults it with no jump press. Walking, curbs (< 0.55 m), cars/props (not static world) and anything higher are left alone (high walls still need the jump).
- **Flow**: no second Jump press needed: the hang lasts 16 ticks (8 after a running jump) and pulls up by itself; Jump during the hang pulls up at once. Running jumps skip the first launch frames and play 1.25x, vaults play at 1.1x-1.3x (slower over a long way, the body speed is limited to 0.11 m/tick). The end of a climb waits (max 14 ticks) until the body has arrived.
- State block is now 0x100 bytes at `0x537ed00`: `nk, jmp, wpn, hang, air, quick, tk` then 10 keys (`KMAX`). Emulation: `python3 tools/climb/test_climb.py <wall_height>`; `RUNV=0.09` = running jump; `AUTO=1 RUNV=0.09` = auto vault (no jump). Still **not tested on a device**.
