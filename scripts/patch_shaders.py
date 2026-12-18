#!/usr/bin/env python3
"""Patch Payback 3 shader pack (assets/Shaders_SPIRV/Shaders.pack), in place.

Pack = 13-byte LZMA-alone header + raw LZMA1 stream. Decompressed: 'PBSL', ver, count,
then count x (nameOff, off, size) u32 triples; each blob is a SPIR-V module.
Patches keep every module the same size, so table offsets stay valid.
"""
import lzma, os, struct, sys

def words(b): return list(struct.unpack('<%dI' % (len(b)//4), b))

def insns(w):
    i = 5
    while i < len(w):
        n = w[i] >> 16
        yield i, w[i] & 0xFFFF, n
        i += n

def patch_taa_floor(blob):
    """TAA_frag: weight = min(1, weight + motion.z)  ->  weight = max(that, K).
    K = env P3_TAA_MIN (default 0.7). Higher K = sharper, less ghosting, more shimmer and grain.
    Costs one FMax per pixel."""
    K = float(os.environ.get('P3_TAA_MIN', '0.5'))
    w = words(blob)
    var_w = None; f32 = None
    for i, op, n in insns(w):
        if op == 5 and n >= 3:
            s = struct.pack('<%dI' % (n-2), *w[i+2:i+n]).split(b'\0')[0].decode()
            if s == 'weight': var_w = w[i+1]
        if op == 22 and w[i+2] == 32 and f32 is None: f32 = w[i+1]   # OpTypeFloat 32
    assert var_w and f32, 'weight/float type not found'
    fmin = {}
    for i, op, n in insns(w):
        if op == 12 and n == 7 and w[i+4] == 37: fmin[w[i+2]] = (w[i+1], w[i+3])  # FMin: id -> (type, set)
    stores = [i for i, op, n in insns(w) if op == 62 and w[i+1] == var_w and w[i+2] in fmin]
    assert len(stores) == 1, 'expected one FMin store to weight, got %d' % len(stores)
    st = stores[0]
    fmin_id = w[st+2]; ty, setid = fmin[fmin_id]
    first_fn = next(i for i, op, n in insns(w) if op == 54)
    bound = w[3]; cid, rid = bound, bound + 1
    kbits = struct.unpack('<I', struct.pack('<f', K))[0]
    w[st+2] = rid
    w[st:st] = [(7 << 16) | 12, ty, rid, setid, 40, fmin_id, cid]      # %rid = FMax %fmin_id %K
    assert st > first_fn
    w[first_fn:first_fn] = [(4 << 16) | 43, f32, cid, kbits]            # %cid = OpConstant float K
    w[3] = bound + 2
    return struct.pack('<%dI' % len(w), *w)

def patch_taa_floor_opt(blob):
    """TAA_frag_Opt has no debug names. Same edit: the single scalar FMin(1.0, x) that clamps the
    blend weight gets its result renamed and a FMax(that, K) defines the original id."""
    K = float(os.environ.get('P3_TAA_MIN', '0.5'))
    w = words(blob)
    f32 = None; one = None
    for i, op, n in insns(w):
        if op == 22 and w[i+2] == 32 and f32 is None: f32 = w[i+1]
    for i, op, n in insns(w):
        if op == 43 and n == 4 and w[i+1] == f32 and w[i+3] == 0x3F800000: one = w[i+2]
    assert f32 and one, 'float / 1.0 constant not found'
    hits = [i for i, op, n in insns(w) if op == 12 and n == 7 and w[i+1] == f32 and w[i+4] == 37 and w[i+5] == one]
    assert len(hits) == 1, 'expected one scalar FMin(1.0, x), got %d' % len(hits)
    st = hits[0]
    old_id, setid = w[st+2], w[st+3]
    first_fn = next(i for i, op, n in insns(w) if op == 54)
    bound = w[3]; nid, cid = bound, bound + 1
    kbits = struct.unpack('<I', struct.pack('<f', K))[0]
    w[st+2] = nid
    w[st+7:st+7] = [(7 << 16) | 12, f32, old_id, setid, 40, nid, cid]    # %old = FMax %nid %K
    assert st > first_fn
    w[first_fn:first_fn] = [(4 << 16) | 43, f32, cid, kbits]
    w[3] = bound + 2
    return struct.pack('<%dI' % len(w), *w)

def patch_motion_noise(blob):
    """Tonemap shaders jitter the sample UV by (noise - 0.5) * motion every frame (stochastic motion
    blur). That per-frame noise is the grain seen while moving. Make it (noise - noise) = 0: no jitter,
    no grain, same module size. P3_MOTION_NOISE=1 keeps the original behaviour."""
    if os.environ.get('P3_MOTION_NOISE', '0') == '1':
        return blob
    w = words(blob)
    kbits = struct.unpack('<I', struct.pack('<f', 0.754877687))[0]
    cid = None
    for i, op, n in insns(w):
        if op == 43 and n == 4 and w[i+3] == kbits: cid = w[i+2]
    assert cid, 'noise constant not found'
    ins = list(insns(w))
    fm = next(k for k, (i, op, n) in enumerate(ins) if op == 133 and cid in w[i+3:i+5])
    fr = next(k for k in range(fm, len(ins)) if ins[k][1] == 12 and ins[k][2] == 6 and w[ins[k][0]+4] == 10)
    sub = next(k for k in range(fr, min(fr + 12, len(ins))) if ins[k][1] == 131)
    i = ins[sub][0]
    w[i+4] = w[i+3]
    return struct.pack('<%dI' % len(w), *w)

PATCHES = {
    'TAA_frag.spv': patch_taa_floor,
    'TAA_frag_Opt.spv': patch_taa_floor_opt,
    'TonemapLens_frag.spv': patch_motion_noise,
    'TonemapLens_frag_EDR.spv': patch_motion_noise,
    'TonemapLens_frag_Opt.spv': patch_motion_noise,
    'Tonemap_frag_Opt.spv': patch_motion_noise,
}

def main(path):
    raw = open(path, 'rb').read()
    props, dic, size = struct.unpack('<BIQ', raw[:13])
    d = lzma.LZMADecompressor(format=lzma.FORMAT_ALONE).decompress(raw)
    assert d[:4] == b'PBSL' and len(d) == size
    cnt = struct.unpack('<I', d[8:12])[0]
    ent = []
    for k in range(cnt):
        no, off, sz = struct.unpack('<3I', d[12+k*12:24+k*12])
        nm = d[no:d.index(b'\0', no)].decode()
        ent.append([no, off, sz, nm])
    order = sorted(range(cnt), key=lambda k: ent[k][1])
    base = ent[order[0]][1]
    blobs = {}; done = set()
    for k in order:
        no, off, sz, nm = ent[k]
        b = d[off:off+sz]
        if nm in PATCHES:
            b = PATCHES[nm](b); done.add(nm); print('patched', nm, sz, '->', len(b))
        blobs[k] = b
    assert done == set(PATCHES), 'missing: %s' % (set(PATCHES) - done)
    out = bytearray(d[:base]); pos = base
    for k in order:
        out += b'\0' * (pos - len(out))
        b = blobs[k]; ent[k][1] = pos; ent[k][2] = len(b)
        out += b; pos = (len(out) + 15) & ~15
    for k in range(cnt):
        out[12+k*12:24+k*12] = struct.pack('<3I', ent[k][0], ent[k][1], ent[k][2])
    out = bytes(out)
    f = [{'id': lzma.FILTER_LZMA1, 'dict_size': dic, 'lc': props % 9, 'lp': (props//9) % 5,
          'pb': props//45, 'preset': 9 | lzma.PRESET_EXTREME}]
    hdr = raw[:5] + struct.pack('<Q', len(out))
    new = hdr + lzma.compress(out, format=lzma.FORMAT_RAW, filters=f)
    assert lzma.LZMADecompressor(format=lzma.FORMAT_ALONE).decompress(new) == out
    open(path, 'wb').write(new)
    print('wrote', path, len(new))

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
