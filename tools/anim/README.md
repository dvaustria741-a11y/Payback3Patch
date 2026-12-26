Animation viewer for ObjCharacterAnim{Male,Female}.dat (decompress the LZMA-alone file first).
`animlib.Anim(data)` decodes skeleton + clips; `fk2` gives world joint positions (convention verified on the run cycle);
`catalog.py out.png 4,5,6` renders stick-figure frames per clip. Needs numpy + matplotlib.
Clips: 4 walk, 5 jog, 6/7 sprint variants, 1-3 idle (custom), 29 = 9-frame arms-out/knee-raise (jump-like), 54/55 get-up.

Jump while moving (libpayback3.so v3.0.4): the character anim fn (0x124a90) appends clip 29 only if `0x362a64` returns true; that needs the
per-character jump event's "standing still" byte (entry+0x10, set at 0x362f9c by `cset w8,lt`). `scripts/patch_jump.py` stores 1 there.

Knife (held-weapon state 0, clip 50): `make_knife.py <male.dat> <ped.ifp> <knife.ifp> assets/knife_slash.bin` makes the pack slash, then `make_attacks.py <male.dat> assets/knife_slash.bin assets/knife.bin knife_preview.png` adds backhand, stab and overhead (4 x 30 frames). `scripts/patch_knife.py` plays one per attack; idle arms are stock.

Parkour (slot 35): `make_parkour.py <male.dat> assets/jump_run.bin assets/climb.bin [preview.png]` builds reach/hang/pull/stand/vault from scratch with `parkour_pose.py` (segment-angle poses solved onto the skeleton, forward = -y, up = +z).
