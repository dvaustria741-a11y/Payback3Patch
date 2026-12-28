#!/usr/bin/env python3
"""Rebuilds assets/helmet.bin/.json from helmet.c (python3 -m pip install ziglang pyelftools). Only needed when helmet.c changes."""
import hashlib, json, os, subprocess, sys, tempfile
from elftools.elf.elffile import ELFFile
H = os.path.dirname(os.path.abspath(__file__)); A = os.path.join(H, '..', '..', 'assets')
t = tempfile.mkdtemp(); elf, raw = t + '/m.elf', t + '/m.bin'
flags = '-O2 -mcmodel=tiny -fno-pic -fno-plt -ffreestanding -fno-builtin -fno-stack-protector -fno-asynchronous-unwind-tables -fno-unwind-tables -fno-jump-tables -nostdlib -static -Wall -DHELMET_DIAG=' + os.environ.get('HELMET_DIAG', '0')
subprocess.check_call([sys.executable, '-m', 'ziglang', 'cc', '-target', 'aarch64-freestanding-none', *flags.split(), '-Wl,-T,' + H + '/link.ld', '-Wl,--build-id=none', '-o', elf, H + '/helmet.c'], stderr=subprocess.DEVNULL)
subprocess.check_call([sys.executable, '-m', 'ziglang', 'objcopy', '-O', 'binary', elf, raw])
sym = {s.name: s['st_value'] for s in ELFFile(open(elf, 'rb')).get_section_by_name('.symtab').iter_symbols() if s.name.startswith(('cfg_', 'hook_'))}
d = open(raw, 'rb').read(); d += b'\0' * (-len(d) % 16)
assert sym['hook_hud'] == 0 and set(sym) == {'cfg_vaddr', 'cfg_next_hud', 'cfg_next_tick', 'cfg_next_anim', 'hook_hud', 'hook_tick', 'hook_anim'}, sym
open(A + '/helmet.bin', 'wb').write(d)
json.dump(dict(sym=sym, size=len(d), sha1=hashlib.sha1(d).hexdigest()), open(A + '/helmet.json', 'w'), indent=1)
print('helmet.bin', len(d), 'bytes', sym)
