#!/usr/bin/env python3
"""Reads P3Probe.bin written by the diagnostic build (probe v3, see README) and lists the bits that are constant in every
hold-Shoot sample, constant in every released sample, and different between the two (the aim state).
Per sample: 32-byte header (u32 'PRB3', u32 kind 0 released / 1 holding, u32 seq, u32 ped present, u64 record ptr, u64 ped ptr),
then blocks: record 0x100 (player record), ped 0x1800 (only if present), 0x100 @0x2facc00, 0x400 @0x2fb0e00, 0x400 @0x4490e00, 0x200 @0x304e200."""
import struct, sys
BLOCKS = [('record', 0x100, None), ('ped', 0x1800, None), ('v2facc00', 0x100, 0x2facc00), ('v2fb0e00', 0x400, 0x2fb0e00), ('v4490e00', 0x400, 0x4490e00), ('v304e200', 0x200, 0x304e200)]


def parse(d):
    o, out = 0, []
    while o < len(d):
        tag, kind, seq, pres, rp, pp = struct.unpack_from('<IIIIQQ', d, o)
        assert tag == 0x33425250, 'bad sample header at %d' % o
        o += 32
        s = dict(kind=kind, seq=seq, rec_ptr=rp, ped_ptr=pp, blocks={})
        for name, n, va in BLOCKS:
            if name == 'ped' and not pres: continue
            s['blocks'][name] = d[o:o + n]; o += n
        out.append(s)
    return out


def main(path):
    s = parse(open(path, 'rb').read())
    hold = [x for x in s if x['kind'] == 1]; rel = [x for x in s if x['kind'] == 0]
    print('samples: %d held, %d released' % (len(hold), len(rel)))
    print('ped ptr values:', sorted({hex(x['ped_ptr']) for x in s}))
    for name, n, va in BLOCKS:
        if any(name not in x['blocks'] for x in s): continue
        for i in range(0, n, 4):
            hv = {x['blocks'][name][i:i + 4] for x in hold}; rv = {x['blocks'][name][i:i + 4] for x in rel}
            if len(hv) == 1 and len(rv) == 1 and hv != rv:
                h, r = struct.unpack('<I', next(iter(hv)))[0], struct.unpack('<I', next(iter(rv)))[0]
                print('%-9s +0x%04x%s  released %08x  holding %08x  (changed bits %08x)' % (name, i, '' if va is None else ' (va 0x%x)' % (va + i), r, h, h ^ r))


if __name__ == '__main__':
    main(sys.argv[1])
