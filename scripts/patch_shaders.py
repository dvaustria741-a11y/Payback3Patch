#!/usr/bin/env python3
"""Patch Payback 3 shader pack (assets/Shaders_SPIRV/Shaders.pack), in place.

Pack = 13-byte LZMA-alone header + raw LZMA1 stream. Decompressed: 'PBSL', ver, count,
then count x (nameOff, off, size) u32 triples; each blob is a SPIR-V module.
Patches keep every module the same size, so table offsets stay valid.
"""
import lzma, os, struct, sys

# P3_RUNTIME=1 (default): the TAA floor and indirect-blend constants are NaN-pattern sentinels that the game's
# native hook (scripts/patch_menu.py) replaces in memory with the value chosen in Options > Graphics.
RUNTIME = os.environ.get('P3_RUNTIME', '1') != '0' and (int(os.environ.get('P3_MENU_PARTS', '1f'), 16) & 4) != 0
SENT_TAA = 0x7F8AB001
SENT_IND = 0x7F8AB002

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
    K = float(os.environ.get('P3_TAA_MIN', '0.1'))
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
    kbits = SENT_TAA if RUNTIME else struct.unpack('<I', struct.pack('<f', K))[0]
    w[st+2] = rid
    w[st:st] = [(7 << 16) | 12, ty, rid, setid, 40, fmin_id, cid]      # %rid = FMax %fmin_id %K
    assert st > first_fn
    w[first_fn:first_fn] = [(4 << 16) | 43, f32, cid, kbits]            # %cid = OpConstant float K
    w[3] = bound + 2
    return struct.pack('<%dI' % len(w), *w)

def patch_taa_floor_opt(blob):
    """TAA_frag_Opt has no debug names. Same edit: the single scalar FMin(1.0, x) that clamps the
    blend weight gets its result renamed and a FMax(that, K) defines the original id."""
    K = float(os.environ.get('P3_TAA_MIN', '0.1'))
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
    kbits = SENT_TAA if RUNTIME else struct.unpack('<I', struct.pack('<f', K))[0]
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

def f32_id(w):
    return next(w[i+1] for i, op, n in insns(w) if op == 22 and w[i+2] == 32)

def const_f32(w, val):
    """Id of a float32 OpConstant == val; added before the first function if missing."""
    f32 = f32_id(w); bits = struct.unpack('<I', struct.pack('<f', val))[0]
    for i, op, n in insns(w):
        if op == 43 and n == 4 and w[i+1] == f32 and w[i+3] == bits: return w[i+2]
    first_fn = next(i for i, op, n in insns(w) if op == 54)
    cid = w[3]; w[3] += 1
    w[first_fn:first_fn] = [(4 << 16) | 43, f32, cid, bits]
    return cid

def patch_shadow_noise(blob):
    """Per-frame lighting noise in the directional light shader:
    1) ShadowNoise() (PCG hash of fragCoord+frame) returns a constant instead: no PCF rotation grain
       and no dithered cascade blend (fract(29*c+0.17)=0.5 -> hard seam mid-blend).
    2) ssNoise (screen-space contact shadow jitter, IGN + frame) is stored as a constant 0.5.
    EXPERIMENTAL, off by default: only runs with P3_SHADOW_NOISE=0. Modules without these patterns are untouched."""
    if os.environ.get('P3_SHADOW_NOISE', '1') == '1':
        return blob
    w = words(blob)
    u = {}
    for i, op, n in insns(w):
        if op == 43 and n == 4 and w[i+3] in (1597334677, 3812015801): u[w[i+3]] = w[i+2]
    if len(u) != 2: return blob
    f32 = f32_id(w)
    c_noise = const_f32(w, 0.33 / 29.0)
    c_half = const_f32(w, 0.5)
    k_ign = struct.unpack('<I', struct.pack('<f', 52.9829178))[0]
    ign = next((w[i+2] for i, op, n in insns(w) if op == 43 and n == 4 and w[i+1] == f32 and w[i+3] == k_ign), None)
    ins = list(insns(w)); changed = 0
    # ShadowNoise (standalone or inlined into main): the one FMul(float(hash), 2^-32) in a function
    # that uses both hash constants becomes OpCopyObject of the constant (+ OpNop to keep size).
    k32 = 0x2F800000
    c32 = next((w[i+2] for i, op, n in insns(w) if op == 43 and n == 4 and w[i+1] == f32 and w[i+3] == k32), None)
    fn_start = None
    for k, (i, op, n) in enumerate(ins):
        if op == 54: fn_start = k
        if op == 56 and fn_start is not None:
            body = ins[fn_start:k]
            used = set(x for (j, o, m) in body for x in w[j+1:j+m])
            if c32 and u[1597334677] in used and u[3812015801] in used:
                fm = [j for (j, o, m) in body if o == 133 and m == 5 and c32 in w[j+3:j+5]]
                assert len(fm) == 1, 'ShadowNoise: expected one FMul by 2^-32, got %d' % len(fm)
                j = fm[0]
                w[j:j+5] = [(4 << 16) | 83, w[j+1], w[j+2], c_noise, (1 << 16)]; changed += 1
            fn_start = None
    # ssNoise: Store of Fract(FAdd(FMul(x, 52.98...), frame))
    if ign:
        for k, (i, op, n) in enumerate(ins):
            if op == 133 and ign in w[i+3:i+5]:
                add = next(j for j in range(k+1, k+4) if ins[j][1] == 129)
                fr = next(j for j in range(add+1, add+4) if ins[j][1] == 12 and ins[j][2] == 6 and w[ins[j][0]+4] == 10)
                rid = w[ins[fr][0]+2]
                for (j, o, m) in ins[fr:fr+6]:
                    if o == 62 and w[j+2] == rid: w[j+2] = c_half; changed += 1
    return struct.pack('<%dI' % len(w), *w) if changed else blob

def patch_indirect_noise(blob):
    """IndirectPass: blue-noise texel (Texture_Sample fetched at invocation & 63) seeds the indirect
    ray directions and an 8-bit dither. Replace the fetch with a constant (0.5,0.5,0.5,0.5):
    no sampling grain, dither term (n-0.5)/127 becomes 0. EXPERIMENTAL, off by default: only runs with P3_INDIRECT_NOISE=0."""
    if os.environ.get('P3_INDIRECT_NOISE', '1') == '1':
        return blob
    w = words(blob)
    c63 = next((w[i+2] for i, op, n in insns(w) if op == 44 and n == 5 and w[i+3] == w[i+4]
                and any(o2 == 43 and w[j+2] == w[i+3] and w[j+3] == 63 for j, o2, m in insns(w))), None)
    assert c63, 'v2int(63,63) not found'
    ands = {w[i+2] for i, op, n in insns(w) if op == 199 and c63 in w[i+4:i+5]}
    assert ands, 'AND 63 not found'
    ins = list(insns(w))
    hits = [i for i, op, n in ins if op == 95 and n == 7 and w[i+4] in ands]
    assert len(hits) == 1, 'expected one blue-noise fetch, got %d' % len(hits)
    h = hits[0]
    c = const_f32(w, 0.5)
    ins = list(insns(w)); h = next(i for i, op, n in ins if op == 95 and n == 7 and w[i+4] in ands)
    ty, rid = w[h+1], w[h+2]
    cv = w[3]; w[3] += 1
    first_fn = next(i for i, op, n in insns(w) if op == 54)
    w[first_fn:first_fn] = [(7 << 16) | 44, ty, cv, c, c, c, c]
    h += 7
    w[h:h+7] = [(4 << 16) | 83, ty, rid, cv, 0, 0, 0][:4] + [(1 << 16) | 0] * 3   # OpCopyObject + 3 OpNop
    return struct.pack('<%dI' % len(w), *w)

def patch_light_all(blob):
    return patch_shadow_noise(blob)

def patch_indirect_history(blob):
    """TAAPrePass1 blends the new indirect-light (SH) frame into history with base weight
    interp = 0.08 (x tap-spread factor; max'd with the post-disocclusion ramp 1/(n+1), so recovery
    after rejection stays fast). That 0.08 OpConstant has exactly one use. Lower it = more frames
    averaged = less indirect-light grain, slower reaction to lighting changes.
    P3_INDIRECT_INTERP (default 0.02; 0.08 = original)."""
    v = float(os.environ.get('P3_INDIRECT_INTERP', '0.02'))
    old = struct.unpack('<I', struct.pack('<f', 0.08))[0]
    if abs(v - 0.08) < 1e-6 and not RUNTIME: return blob
    w = words(blob); f32 = f32_id(w)
    ids = [i for i, op, n in insns(w) if op == 43 and n == 4 and w[i+1] == f32 and w[i+3] == old]
    assert len(ids) == 1, 'expected one 0.08 constant, got %d' % len(ids)
    cid = w[ids[0]+2]
    uses = [i for i, op, n in insns(w) if op != 43 and op != 71 and cid in w[i+1:i+n]]
    assert len(uses) == 1, 'expected one use of 0.08, got %d' % len(uses)
    w[ids[0]+3] = SENT_IND if RUNTIME else struct.unpack('<I', struct.pack('<f', v))[0]
    return struct.pack('<%dI' % len(w), *w)

PATCHES = {
    'TAA_frag.spv': patch_taa_floor,
    'TAA_frag_Opt.spv': patch_taa_floor_opt,
    'TonemapLens_frag.spv': patch_motion_noise,
    'TonemapLens_frag_EDR.spv': patch_motion_noise,
    'TonemapLens_frag_Opt.spv': patch_motion_noise,
    'Tonemap_frag_Opt.spv': patch_motion_noise,
    'TAAPrePass1_frag.spv': patch_indirect_history,
    'TAAPrePass1_frag_Opt.spv': patch_indirect_history,
    'TAAPrePass1_frag_ShAtlas.spv': patch_indirect_history,
    'TAAPrePass1_frag_ShAtlas_Opt.spv': patch_indirect_history,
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
        if nm.startswith('IndirectPass_comp'):
            b = patch_indirect_noise(b); print('indirect', nm, '->', len(b))
        if nm.endswith('.spv') and nm not in PATCHES and nm.startswith('Light'):
            nb = patch_shadow_noise(b)
            if nb is not b: print('shadow', nm, len(b), '->', len(nb))
            b = nb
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
