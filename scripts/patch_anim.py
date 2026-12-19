#!/usr/bin/env python3
"""Swap the male player-character animation set (assets/Data/Additional/ObjCharacterAnimMale.dat)
inside base.apk for the custom one in assets/ObjCharacterAnimMale.dat (taken from the AdarshMPro mod).
P3_ANIM=0 disables. Entry is stored uncompressed, like the original; apksigner re-signs afterwards."""
import os, shutil, subprocess, sys, tempfile, zipfile

ENTRY = 'assets/Data/Additional/ObjCharacterAnimMale.dat'
if os.environ.get('P3_ANIM', '1') == '0':
    print('patch_anim: disabled'); sys.exit(0)
apk = sys.argv[1]
src = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'assets', 'ObjCharacterAnimMale.dat')
with zipfile.ZipFile(apk) as z:
    old = z.getinfo(ENTRY).file_size
new = os.path.getsize(src)
tmp = tempfile.mkdtemp()
dst = os.path.join(tmp, ENTRY); os.makedirs(os.path.dirname(dst))
shutil.copyfile(src, dst)
subprocess.run(['zip', '-q', '-X', '-0', os.path.abspath(apk), ENTRY], cwd=tmp, check=True)
with zipfile.ZipFile(apk) as z:
    assert z.getinfo(ENTRY).file_size == new and z.getinfo(ENTRY).compress_type == 0
shutil.rmtree(tmp)
print('patch_anim: %s %d -> %d bytes' % (ENTRY, old, new))
