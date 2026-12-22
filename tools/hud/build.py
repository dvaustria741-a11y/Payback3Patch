#!/usr/bin/env python3
"""Rebuilds assets/hud_images.bin/.json from hud.c (needs gcc-aarch64-linux-gnu). Only needed when hud.c changes."""
import hashlib, json, os, re, subprocess, tempfile
H = os.path.dirname(os.path.abspath(__file__)); A = os.path.join(H, '..', '..', 'assets')
t = tempfile.mkdtemp(); elf, raw = t + '/h.elf', t + '/h.bin'
flags = '-O2 -mcmodel=tiny -fno-pic -fno-plt -ffreestanding -fno-builtin -fno-stack-protector -fno-asynchronous-unwind-tables -fno-unwind-tables -fno-jump-tables -nostdlib -static -Wall -Wl,--build-id=none'
subprocess.check_call(['aarch64-linux-gnu-gcc', *flags.split(), '-Wl,-T,' + H + '/link.ld', '-o', elf, H + '/hud.c'])
subprocess.check_call(['aarch64-linux-gnu-objcopy', '-O', 'binary', elf, raw])
nm = subprocess.check_output(['aarch64-linux-gnu-nm', elf]).decode()
sym = {m[2]: int(m[1], 16) for m in re.finditer(r'^([0-9a-f]+) \w (\w+)$', nm, re.M)}
d = open(raw, 'rb').read(); d += b'\0' * (-len(d) % 16)
assert sym['hook_a'] == 0 and ' U ' not in nm
open(A + '/hud_images.bin', 'wb').write(d)
json.dump(dict(sym={k: v for k, v in sym.items() if k.startswith(('cfg_', 'hook_'))}, size=len(d), sha1=hashlib.sha1(d).hexdigest()), open(A + '/hud_images.json', 'w'), indent=1)
