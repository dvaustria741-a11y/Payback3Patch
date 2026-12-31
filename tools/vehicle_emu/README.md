# Emulation tests for scripts/patch_vehicle_anim.py

The patch is ARM64 assembly appended to the library. These scripts run its pieces in Unicorn with fake game structures, so that mistakes show up before a build is installed on a phone:

* `emu_geo.py`: the door geometry (door position from the game's door function -> vehicle local -> vector door minus seat), for several vehicle headings.
* `emu_hook.py`: the anim builder hook during an enter: frame chosen over time, the character's attach offset moving from the door to the seat and being restored, driver clip 9 replaced by the extended clip 10, steering mapping unchanged.
* `emu_wrap.py`: the wrapper around the attach function end to end (driver, passenger, NPC): flags, seat side, geometry, stack and callee-saved registers.

Run from this folder: `P3_VEH_LOG=0 python3 emu_wrap.py` (or `P3_VEH_LOG=1`). Needs `pip install unicorn keystone-engine capstone`.
The first version of the new code had every absolute branch after the data table 112 bytes off (keystone does not count .byte data for absolute targets); this found it.
