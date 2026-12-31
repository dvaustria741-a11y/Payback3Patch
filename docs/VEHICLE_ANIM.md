# Vehicle enter / exit animations (work in progress)

Request: GTA V style get-in / get-out for every vehicle, and NPCs that walk back to a car you pulled them out of.

## Done (v3.0.6, not tested in game)
* **Car ENTER** (left or right door by the seat side). `P3_VEH_ANIM=0` disables.

## How it works
* Clips: `tools/anim/make_vehicle.py` retargets the GTA V (Franklin pack) `CAR_open / CAR_getin / CAR_closedoor / CAR_getout / CAR_close` clips to the game skeleton.
  Root motion is baked relative to the seat and the last frame of ENTER is the stock seat pose at straight-ahead steering. Previews: `docs/vehicle_anim/*.png`
  (stick figure, three views, rough car outline). Output in `assets/vehicle/`.
* Slot: the seat clip (slot 10) is 16 steering poses (builder frame = (steer + 0.5) * 15). `patch_anim.py` makes it 213 frames: the 16 stock ones, then
  ENTER_L 16..78, ENTER_R 79..125, EXIT_L 126..176, EXIT_R 177..212 (`assets/vehicle/vehicle_clips.json`).
* `scripts/patch_vehicle_anim.py`: hook 1 at 0x1e8b38 (the call that attaches the character to the seat) starts a timer and picks the side from the sign of ped+0x650 (seat x);
  hook 2 at 0x1257f8 (builder, seated pose phase) plays the ENTER segment by time, steering frames otherwise. Only clip 10 with 213 frames is touched.

## Known limits of this first step
* The character is attached to the seat at once; the body is shown walking in because the clip has the door-side offset baked in. The vehicle can be driven during the 1.6-2.1 s.
* Character heading and position pop to the vehicle frame when the clip starts (the character was walking up to the door).
* Only cars that use seat clip 10. Bikes, trucks, boats, aircraft: unchanged.
* EXIT clips are in the file but not played yet; the exit code path is not traced yet. NPC re-entry: not started.

## Diagnostic build (P3VEH log lines, P3_VEH_LOG=0 turns them off)
First test: the enter still looked like a teleport (screen recording). To find out which step does not run the patch logs to logcat (the game log file holds it):
* `action type=N ped=...` : the action handler 0x1e8a10 saw an enter-type action (9, 12 or 17). Tells which type the steering-wheel / seat buttons create.
* `enter9 ...` / `enter17 ...` : the hooked attach call ran. veh = vehicle pointer, seatx = ped+0x650 as int, mode 1 = left door clip, 2 = right door clip, 0 = not in a vehicle.
* `builder clip10 F-1=212 ...` : the anim builder reached the seated-pose hook with the extended clip (F-1 must be 212; 15 would mean the animation file was not extended).
* `anim mode=M frame=N` : the animation segment is being played (frames 16..78 left, 79..125 right).

## Result of the diagnostic build (log of 2026-12-29)
* The anim builder hook runs and the animation file is extended (`builder clip10 F-1=212`).
* The animation plays (`anim mode=2 frame=79..`) but only for an NPC: `enter9` came from ped ...e3518, a type-9 action. The player's own enter never reached the type 9 / 17 calls; the player's action type is 12 (movement request, no attach). So the player enters through another caller of the attach function 0x351b0c (14 functions call it, several are spawn code).
* Fix in this version: the attach function itself is wrapped (entry 0x351b0c). The wrapper checks whether the ped being attached is the local player (SLOT 0x2faf970 -> PEDTAB 0x2fb3b40 entry (+0xc2, or +0xc0 when 0xffff) -> object table) and, after the original returns, starts the ENTER clip for the player. The log line `attach caller=<static address> ped=.. player=1 seated=1` shows which caller the player's enter goes through (non-player attaches: first 40 only).

## Result of the wrapper build (log of 2026-12-29 16:30)
* Player enters go through two callers of the attach: `0x2b94b8` (fn 0x2b8ea4, flagged as player, animated: ENTER_L frames 17..76 played, ~1.5 s) and `0x2bac60` (fn 0x2ba068, the same ped pointer, but my player check said 0 because by then the player's entry already points at the vehicle). The second one is the driver path: no animation, instant teleport = "works on passenger only".
* The press happens from several metres away (the icons show at that range) and the game attaches at once, so there is nothing that walks the player to the door; the clip starts at the door offset, so the body pops there. NPCs (type 9 action) do walk. An automatic walk for the player needs the movement input / goto of a ped (not found yet).
* This version: the player flag is now a bit mask (1 = player entry id, 2 = object 0 of the ped table, 4 = caller 0x2b94b8 / 0x2bac60), so the driver path animates too; the log line shows `flag=`, `seat=` (the seat id passed to the attach) and `x100=` (seat x * 100).

## Result of the driver-path build (log of 2026-12-29 19:21)
* Driver attach (caller 0x2bac60, seat 188) was recognised (flag=106) but no `anim` frames followed: the driver's seat clip id is `vehicle+0x4a2` itself (0x351aa8: seat 0xbc returns the byte unchanged), the passenger falls back to 10, so the driver of this car uses another clip than the extended clip 10. Fix: while an enter is running, clip ids 10..22 are replaced by the extended clip 10 in the builder hook (the log says `builder: clip N replaced`). The seated pose after the enter is still the vehicle's own clip, so a small snap at the end is possible.
* The left/right side was wrong: ped+0x650 (-382.69 for driver and passenger alike) is not the seat side. The attach (0x351b0c) takes the seat from the vehicle type's seat records (`[x22+0x14]*0x54 + [0x30ac4e8]`, record = id u16 at +0, position x,y,z at +0x24.. i.e. x28+0x1c): the wrapper now reads that record (same loop as the game) and uses the sign of its x: < 0 left door clip, else right door clip. Logged as `seat record x100=..`.
* Also logged before / after the attach (player only): ped and vehicle positions (`+0x1cc`), the ped's local attach position (`+0x650`), to find the units and build the automatic walk to the door.
* Not done yet: automatic walk to the door; a variant for a missing door; exits; other vehicle classes.

## Result of the 2026-12-30 09:28 log
* Seat record (the vehicle type's 0x54 byte seat record, floats at +0x44.. +0x4c): driver (seat 188) (-382.69, 139.46, 134.2), passenger (seat 190) (-382.69, -821.26, 112.86). The first field is the same for both, so the seat side is in the SECOND field (lateral); the ped's local attach position is the same three numbers. Driver y > passenger y; this car has the passenger on the left (seen in the video), so +y = right of the vehicle and the origin is not on the centre line (mean of the two seats is -341). The side is now the seat's lateral value minus the mean of all seat records of the vehicle.
* The enter clip played with the left-door clip for the passenger, and you saw the door pulled on the right side: the game's seated frame is mirrored relative to the clip frame, so left seats now use the right-door clip (and the body started on the wrong side of the car = the glitch: it passed through the car body).
* Driver entries (caller 0x2bac60, seat 188) never reached the builder hook with an active enter (no `anim` lines, no hook-active lines), so the driver's seat clip id (vehicle+0x4a2) is not 10 / 10..22, or its pose is not made through the hooked branch. The hook now logs `hook active: seat clip id N` for any clip id while an enter is active and substitutes ids 10..28 (except 24 and 27); the attach log also gives vehicle class bytes.
* New logging for the door position / automatic walk: the whole seat record (as hex words), the vehicle matrix rows (+0x19c..), positions before the attach.

## Result of the 2026-12-30 16:41 log + screenshot ("door pulling is right now, the entering is wrong")
* The door side is right now. The entering part was wrong because the clip's start offset was a guess: in this car the passenger seat 190 is a rear seat and the body began partly inside the car (legs already in the seat while the torso leans out, see the screenshot).
* The driver of this car uses seat clip **id 9** (31 frames, `vehicle+0x4a2`), which the replacement range 10..28 did not include, so the driver never animated. The range is now 9..28 (except the bike clips 24 and 27).
* New: the real door position. `0x285dd8(vehicle, door 0/1, out, 0)` returns the world position of a door; the vehicle transform is at `vehicle+0x78` (columns x y z, origin at +0x30). At the attach, the patch converts both doors to vehicle-local coordinates, takes the one whose lateral position is nearest to the seat, and stores `delta = (door - seat) * 1.3` (x, y). While the ENTER clip plays, the character's attach offset (ped+0x650 / 0x654) is `seat + delta * r(t)`, where r is the clip's own horizontal progress profile (1 at the door while it opens, 0 in the seat); at the end it is restored. The clips now only hold pose and vertical motion (`make_vehicle.py`, `flat`), the profiles are in `vehicle_clips.json` (`profile_u8`) and in the cave (`rtab`).
* The units of the seat vector and of the door record are the model's own (the seat vectors are in the hundreds); the conversion uses the matrix's own scale, so the vector is in the same units as the seat vector.
* Tested with Unicorn (`tools/vehicle_emu`).
* Still to do: the automatic walk (run clip + move to the door first), a version without the door pull when a door is missing, exits, other vehicle classes.
