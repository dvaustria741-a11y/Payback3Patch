#!/usr/bin/env python3
"""Rebuilds assets/radio_ui.bin (+ .json) from radio_ui.c. Needs aarch64-linux-gnu-gcc (apt: gcc-aarch64-linux-gnu).
The committed .bin is what patch_radio_ui.py injects, so CI does not need the cross compiler."""
import json, os, re, subprocess, sys, tempfile, hashlib
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
OUT = os.path.join(HERE, '..', '..', 'assets')


def main():
    import make_sprites
    make_sprites.write_header()      # sprites.h: sprite sizes + layout numbers for radio_ui.c
    t = tempfile.mkdtemp()
    elf, binf = os.path.join(t, 'r.elf'), os.path.join(t, 'r.bin')
    subprocess.check_call(['aarch64-linux-gnu-gcc', '-Os', '-mcmodel=tiny', '-fno-pic', '-fno-plt', '-ffreestanding', '-fno-builtin',
                           '-fno-stack-protector', '-fno-asynchronous-unwind-tables', '-fno-unwind-tables', '-fno-jump-tables', '-nostdlib', '-static',
                           '-Wall', '-Wl,--build-id=none', '-Wl,-T,' + os.path.join(HERE, 'link.ld'), '-o', elf, os.path.join(HERE, 'radio_ui.c')])
    subprocess.check_call(['aarch64-linux-gnu-objcopy', '-O', 'binary', elf, binf])
    nm = subprocess.check_output(['aarch64-linux-gnu-nm', elf]).decode()
    undef = [l for l in nm.splitlines() if re.match(r'\s+U ', l)]
    assert not undef, undef
    sym = {m.group(2): int(m.group(1), 16) for m in re.finditer(r'^([0-9a-f]+) \w (\w+)$', nm, re.M)}
    data = open(binf, 'rb').read()
    data += b'\0' * (-len(data) % 16)
    assert sym['radio_ui_hook'] == 0
    open(os.path.join(OUT, 'radio_ui.bin'), 'wb').write(data)
    meta = dict(size=len(data), cfg_swapv=sym['cfg_swapv'], cfg_swapt=sym['cfg_swapt'], cfg_vaddr=sym['cfg_vaddr'], tap_off=sym['radio_ui_tap'],
                tick_off=sym['radio_ui_tick'], cfg_table=sym['cfg_table'], cfg_rx=sym['cfg_rx'], cfg_ry=sym['cfg_ry'], cfg_rw=sym['cfg_rw'], cfg_rh=sym['cfg_rh'], sha1=hashlib.sha1(data).hexdigest())
    json.dump(meta, open(os.path.join(OUT, 'radio_ui.json'), 'w'), indent=1)
    print(meta)


if __name__ == '__main__':
    main()
