#!/usr/bin/env python3
"""Rebuilds assets/climb_code.bin/.json from climb.c (needs clang + ld.lld with aarch64 support, or: python3 -m pip install ziglang pyelftools). Only needed when climb.c changes."""
import hashlib, json, os, shutil, subprocess, sys, tempfile
H = os.path.dirname(os.path.abspath(__file__)); A = os.path.join(H, '..', '..', 'assets')
t = tempfile.mkdtemp(); obj, elf, raw = t + '/m.o', t + '/m.elf', t + '/m.bin'
flags = '-O2 -mcmodel=tiny -fno-pic -fno-plt -ffreestanding -fno-builtin -fno-stack-protector -fno-asynchronous-unwind-tables -fno-unwind-tables -fno-jump-tables -Wall'.split()
cc = shutil.which('clang-18') or shutil.which('clang')
subprocess.check_call([cc, '--target=aarch64-none-elf', *flags, '-c', H + '/climb.c', '-o', obj])
subprocess.check_call([shutil.which('ld.lld'), '-T', H + '/link.ld', '--build-id=none', '-o', elf, obj])
subprocess.check_call([shutil.which('llvm-objcopy-18') or shutil.which('llvm-objcopy'), '-O', 'binary', elf, raw])
out = subprocess.check_output([shutil.which('llvm-nm-18') or shutil.which('llvm-nm'), elf]).decode()
sym = {l.split()[2]: int(l.split()[0], 16) for l in out.splitlines() if len(l.split()) == 3 and l.split()[2].startswith(('cfg_', 'hook_'))}
d = open(raw, 'rb').read(); d += b'\0' * (-len(d) % 16)
assert sym['hook_tick'] == 0 and set(sym) == {'cfg_vaddr', 'hook_tick', 'hook_anim', 'hook_jump'}, sym
open(A + '/climb_code.bin', 'wb').write(d)
json.dump(dict(sym=sym, size=len(d), sha1=hashlib.sha1(d).hexdigest()), open(A + '/climb_code.json', 'w'), indent=1)
print('climb_code.bin', len(d), 'bytes', sym)
