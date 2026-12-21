Animation viewer for ObjCharacterAnim{Male,Female}.dat (decompress the LZMA-alone file first).
`animlib.Anim(data)` decodes skeleton + clips; `fk2` gives world joint positions (convention verified on the run cycle);
`catalog.py out.png 4,5,6` renders stick-figure frames per clip. Needs numpy + matplotlib.
Clips: 4 walk, 5 jog, 6/7 sprint variants, 1-3 idle (custom), 29 = 9-frame arms-out/knee-raise (jump-like), 54/55 get-up.

Jump while moving (libpayback3.so v3.0.4): the character anim fn (0x124a90) appends clip 29 only if `0x362a64` returns true; that needs the
per-character jump event's "standing still" byte (entry+0x10, set at 0x362f9c by `cset w8,lt`). `scripts/patch_jump.py` stores 1 there.

<<<<<<< Updated upstream
Knife (held-weapon state 0, clip 50): `make_knife.py <male.dat> <ped.ifp> <knife.ifp> assets/knife.bin preview.png` retargets the GTA SA `knife_IDLE` hold pose and `knife_1` slash
onto clip 50 (hold -> slash -> hold). Game logic (lib v3.0.4, 0x124a90, confirmed with a P3Probe.bin): state [char+0x604] = 0 is the knife, one arm-layer clip with weight = aim ramp
=======
Knife (held-weapon state 0, clip 50): `make_knife.py <male.dat> <ped.ifp> <knife.ifp> assets/knife.bin preview.png` builds clip 50 (hold -> slash -> hold): custom low-ready hold pose for the right arm only, GTA SA `knife_1` slash motion applied on top (torso-relative deltas vs `knife_IDLE`). Game logic (lib v3.0.4, 0x124a90, confirmed with a P3Probe.bin): state [char+0x604] = 0 is the knife, one arm-layer clip with weight = aim ramp
>>>>>>> Stashed changes
[char+0x5de]; timer [char+0x678] counts up to 0 and stays 0, layer phase = clamp(1 + timer/100, 0, 1), so the last frame is the idle pose. `scripts/patch_knife.py` keeps the weight at 1.0 for state 0.
