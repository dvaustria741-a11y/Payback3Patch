Animation viewer for ObjCharacterAnim{Male,Female}.dat (decompress the LZMA-alone file first).
`animlib.Anim(data)` decodes skeleton + clips; `fk2` gives world joint positions (convention verified on the run cycle);
`catalog.py out.png 4,5,6` renders stick-figure frames per clip. Needs numpy + matplotlib.
Clips: 4 walk, 5 jog, 6/7 sprint variants, 1-3 idle (custom), 29 = 9-frame arms-out/knee-raise (jump-like), 54/55 get-up.

Jump while moving (libpayback3.so v3.0.4): the character anim fn (0x124a90) appends clip 29 only if `0x362a64` returns true; that needs the
per-character jump event's "standing still" byte (entry+0x10, set at 0x362f9c by `cset w8,lt`). `scripts/patch_jump.py` stores 1 there.

Knife (weapon ids 0x64 / 0x65): `make_knife.py <male.dat> <ped.ifp> <knife.ifp> assets/knife.bin preview.png` retargets the GTA SA `knife_IDLE` hold pose and `knife_1`
slash onto clips 43/44/51 (hold -> slash -> hold) and a plain hold pose onto the second-layer clips 45/52. Game logic (lib v3.0.4, 0x124a90): the attack timer
[char+0x678] counts up to 0 and then stays 0, layer phase = clamp(1 + timer/88, 0, 1), so the last frame is the idle pose. `scripts/patch_knife.py` + `scripts/patch_anim.py` apply it.
