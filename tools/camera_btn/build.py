#!/usr/bin/env python3
"""Rebuilds assets/camera_btn.bin (+ .json) from camera_btn.S. Needs aarch64-linux-gnu-as/objcopy (apt: binutils-aarch64-linux-gnu).
The committed .bin is what patch_camera_btn.py injects, so CI does not need the assembler."""
import hashlib, json, os, re, subprocess, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, '..', '..', 'assets')


def main():
    t = tempfile.mkdtemp()
    obj, binf = os.path.join(t, 'c.o'), os.path.join(t, 'c.bin')
    subprocess.check_call(['aarch64-linux-gnu-as', '-o', obj, os.path.join(HERE, 'camera_btn.S')])
    subprocess.check_call(['aarch64-linux-gnu-objcopy', '-O', 'binary', '-j', '.text', obj, binf])
    nm = subprocess.check_output(['aarch64-linux-gnu-nm', obj]).decode()
    sym = {m.group(2): int(m.group(1), 16) for m in re.finditer(r'^([0-9a-f]+) \w (\w+)$', nm, re.M)}
    data = open(binf, 'rb').read()
    assert sym['camera_btn_hook'] == 0 and len(data) % 16 == 0
    open(os.path.join(OUT, 'camera_btn.bin'), 'wb').write(data)
    meta = dict(size=len(data), cfg_vaddr=sym['cfg_vaddr'], sel_foot=sym['sel_foot'], sel_veh=sym['sel_veh'], sel_pick=sym['sel_pick'], sel_foot_tail=sym['sel_foot_tail'], sel_veh_tail=sym['sel_veh_tail'], sel_pick_tail=sym['sel_pick_tail'], foot_hook=sym['foot_hook'], foot_hook2=sym['foot_hook2'], aim_hook=sym['aim_hook'], fire_hook=sym['fire_hook'], clr_hud=sym['clr_hud'], clr_ped=sym['clr_ped'], clr_hud2=sym['clr_hud2'], sha1=hashlib.sha1(data).hexdigest())
    json.dump(meta, open(os.path.join(OUT, 'camera_btn.json'), 'w'), indent=1)
    print(meta)


if __name__ == '__main__':
    main()
