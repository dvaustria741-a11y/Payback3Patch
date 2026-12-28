#!/usr/bin/env python3
"""Rebuilds assets/layout.bin/.json from layout.c (gcc-aarch64-linux-gnu + binutils-aarch64-linux-gnu). Only needed when layout.c changes."""
import hashlib, json, os, subprocess, tempfile
from elftools.elf.elffile import ELFFile
H = os.path.dirname(os.path.abspath(__file__)); A = os.path.join(H, '..', '..', 'assets')
t = tempfile.mkdtemp(); elf, raw = t + '/l.elf', t + '/l.bin'
flags = '-O2 -mcmodel=tiny -fno-pic -fno-plt -ffreestanding -fno-builtin -fno-stack-protector -fno-asynchronous-unwind-tables -fno-unwind-tables -fno-jump-tables -nostdlib -static -Wall'.split()
subprocess.check_call(['aarch64-linux-gnu-gcc', *flags, '-Wl,-T,' + H + '/link.ld', '-Wl,--build-id=none', '-o', elf, H + '/layout.c'])
subprocess.check_call(['aarch64-linux-gnu-objcopy', '-O', 'binary', elf, raw])
sym = {s.name: s['st_value'] for s in ELFFile(open(elf, 'rb')).get_section_by_name('.symtab').iter_symbols() if s.name.startswith(('cfg_', 'tramp', 'disp', 'ret', 'sc'))}
d = open(raw, 'rb').read(); d += b'\0' * (-len(d) % 16)
assert sym['tramp0'] == 0, sym
open(A + '/layout.bin', 'wb').write(d)
json.dump(dict(sym=sym, size=len(d), sha1=hashlib.sha1(d).hexdigest()), open(A + '/layout.json', 'w'), indent=1)
print('layout.bin', len(d), 'bytes', sym)
