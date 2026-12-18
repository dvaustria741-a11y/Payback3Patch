import struct,sys
from capstone import *
d=open('/tmp/base/lib/arm64-v8a/libpayback3.so','rb').read()
ids={236:'Automatic',237:'Resolution',2228:'HDR',2241:'DisplayRes',2244:'DRS',2245:'Reflections',2248:'PathTracing',2335:'Lamp',2552:'Shadows',2594:'VolFog',2639:'TargetFPS',2782:'Shutter'}
hits={}
# fast scan: movz wN,#imm  = 0x52800000 | imm<<5 | rd (sf=0) ; 64-bit 0xD2800000
for off in range(0,0x560000,4):
    w=struct.unpack_from('<I',d,off)[0]
    if (w&0xFF800000) in (0x52800000,0xD2800000):
        imm=(w>>5)&0xFFFF
        if imm in ids: hits.setdefault(ids[imm],[]).append(hex(off))
for k,v in hits.items(): print(k,v)
