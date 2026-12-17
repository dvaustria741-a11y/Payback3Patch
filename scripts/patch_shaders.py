#!/usr/bin/env python3
"""Patch Payback 3 shader pack (assets/Shaders_SPIRV/Shaders.pack), in place.

Pack = 13-byte LZMA-alone header + raw LZMA1 stream. Decompressed: 'PBSL', ver, count,
then count x (nameOff, off, size) u32 triples; each blob is a SPIR-V module.
Patches keep every module the same size, so table offsets stay valid.
"""
import lzma, struct, sys

def words(b): return list(struct.unpack('<%dI' % (len(b)//4), b))

def insns(w):
    i = 5
    while i < len(w):
        n = w[i] >> 16
        yield i, w[i] & 0xFFFF, n
        i += n

def patch_tonemap_softmix(blob):
    """TonemapLens_frag*: col = mix(col, SoftTex, sheet.x)  ->  mix(col, col, sheet.x) = col."""
    w = words(blob)
    name = {}; var_soft = None
    for i, op, n in insns(w):
        if op == 5 and n >= 3:  # OpName
            s = struct.pack('<%dI' % (n-2), *w[i+2:i+n]).split(b'\0')[0].decode()
            name[w[i+1]] = s
            if s == 'U_SoftTex': var_soft = w[i+1]
    assert var_soft, 'U_SoftTex not found'
    load = {}; samp = {}; shuf = {}; fmix_set = None
    for i, op, n in insns(w):
        if op == 61 and w[i+3] == var_soft: load[w[i+2]] = i          # OpLoad of SoftTex
        if op == 87 and w[i+3] in load: samp[w[i+2]] = i               # OpImageSampleImplicitLod
        if op == 79 and w[i+3] in samp: shuf[w[i+2]] = i               # OpVectorShuffle
    hits = []
    for i, op, n in insns(w):
        if op == 12 and n == 8 and w[i+4] == 46 and w[i+6] in shuf:    # OpExtInst FMix x y a
            hits.append(i)
    assert len(hits) == 1, 'expected exactly one SoftTex FMix, got %d' % len(hits)
    i = hits[0]
    w[i+6] = w[i+5]   # y := x
    return struct.pack('<%dI' % len(w), *w)

PATCHES = {
    'TonemapLens_frag.spv': patch_tonemap_softmix,
    'TonemapLens_frag_EDR.spv': patch_tonemap_softmix,
}

def main(path):
    raw = open(path, 'rb').read()
    props, dic, size = struct.unpack('<BIQ', raw[:13])
    d = bytearray(lzma.LZMADecompressor(format=lzma.FORMAT_ALONE).decompress(raw))
    assert d[:4] == b'PBSL' and len(d) == size
    cnt = struct.unpack('<I', d[8:12])[0]
    done = set()
    for k in range(cnt):
        no, off, sz = struct.unpack('<3I', d[12+k*12:24+k*12])
        nm = bytes(d[no:d.index(b'\0', no)]).decode()
        if nm in PATCHES:
            new = PATCHES[nm](bytes(d[off:off+sz]))
            assert len(new) == sz
            d[off:off+sz] = new; done.add(nm); print('patched', nm)
    assert done == set(PATCHES), 'missing: %s' % (set(PATCHES) - done)
    f = [{'id': lzma.FILTER_LZMA1, 'dict_size': dic, 'lc': props % 9, 'lp': (props//9) % 5,
          'pb': props//45, 'preset': 9 | lzma.PRESET_EXTREME}]
    out = raw[:13] + lzma.compress(bytes(d), format=lzma.FORMAT_RAW, filters=f)
    assert lzma.LZMADecompressor(format=lzma.FORMAT_ALONE).decompress(out) == bytes(d)
    open(path, 'wb').write(out)
    print('wrote', path, len(out))

def patch_apk(apk):
    import zipfile, os, tempfile
    ent = 'assets/Shaders_SPIRV/Shaders.pack'
    tmpd = tempfile.mkdtemp()
    tmp_pack = os.path.join(tmpd, 'Shaders.pack')
    with zipfile.ZipFile(apk) as z:
        open(tmp_pack, 'wb').write(z.read(ent))
    main(tmp_pack)
    new = open(tmp_pack, 'rb').read()
    out = apk + '.new'
    with zipfile.ZipFile(apk) as zi, zipfile.ZipFile(out, 'w') as zo:
        for info in zi.infolist():
            data = new if info.filename == ent else zi.read(info.filename)
            zo.writestr(info, data, compress_type=info.compress_type)
    os.replace(out, apk)

if __name__ == '__main__':
    if sys.argv[1].endswith('.apk'): patch_apk(sys.argv[1])
    else: main(sys.argv[1])
