#!/usr/bin/env python3
"""Patch Payback 3 shader pack (assets/Shaders_SPIRV/Shaders.pack), in place: REMOVE GRAIN.

Pack = 13-byte LZMA-alone header + raw LZMA1 stream. Decompressed: 'PBSL', ver, count,
then count x (nameOff, off, size) u32 triples; each blob is a SPIR-V module.

The game's grain comes from three per-frame random sources, all patched here so one float constant S
switches them off:
  * Tonemap*: stochastic motion-blur dither   (noise - 0.5) * motion         -> (noise - 0.5) * motion * S
  * Light_Directional*: ShadowNoise() (PCG hash) and the screen-space contact-shadow jitter
  * IndirectPass_comp*: the blue-noise texel that seeds the indirect-light rays and the 8-bit dither
  * Light_Spot_*: the screen-space shadow ray start jitter (headlight shadows), Fract(... + frame)
  * FogLight*: the sub-cell ray jitter of the headlight fog (hash of fragCoord + frame)
  * TerrainNear*, TerrainMid*: the stochastic pick between terrain texture layers, Fract(... + frame)
  * ParticleAlphaTest*: the alpha-test dither threshold of particles, Fract(... + frame)
  * FogScatter_comp*: the blue-noise texel that jitters the volumetric fog samples
  * ObjPaint*, SkinnedVehiclePaint*, EnvGlass*, SharedGlass*, ObjAltEmissive2Post*, Water*, PoolWater*: same Fract(... + frame) dither
  * Env/ObjAlphaTest*, EnvUndergrowth*, EnvTreeImposter*: the per-pixel front/back lighting pick of leaves, Fract(... + frame)
Each noise value x becomes  x*S + C*(1-S)  (C = a fixed mid value): S = 1.0 is bit-exact the original shader, S = 0.0 is
a constant, i.e. no noise at all. No extra texture reads, a few ALU ops per pixel.

S is an OpConstant. With P3_RUNTIME=1 (default) it holds the sentinel SENT_GRAIN, which the game's native hook
(scripts/patch_menu.py, in front of vkCreateShaderModule) replaces with 1.0 / 0.0 according to Options > Graphics >
REMOVE GRAIN. With P3_RUNTIME=0 it is baked in (P3_REMOVE_GRAIN, default 1 = grain removed, 0 = shaders untouched).
"""
import lzma, os, struct, sys

RUNTIME = os.environ.get('P3_RUNTIME', '1') != '0' and (int(os.environ.get('P3_MENU_PARTS', '1f'), 16) & 4) != 0
SENT_GRAIN = 0x7F8AB001          # NaN-pattern float written by the shader patches, replaced at run time by patch_menu.py
BAKED_REMOVE = os.environ.get('P3_REMOVE_GRAIN', '1') != '0'
SENT_SHARP = 0x7F8AB002          # NaN-pattern float: sharpen strength, replaced at run time by patch_menu.py (0.0 = Off)
BAKED_SHARP = float(os.environ.get('P3_SHARP', '0'))      # P3_RUNTIME=0 only: baked strength (0 = shaders untouched)

OP_FADD, OP_FSUB, OP_FMUL, OP_VTS = 129, 131, 133, 142
OP_SAMPLE, OP_VSHUF, OP_DPDX, OP_DPDY, OP_EXTINST = 87, 79, 207, 208, 12


def f32bits(x): return struct.unpack('<I', struct.pack('<f', x))[0]
def words(b): return list(struct.unpack('<%dI' % (len(b)//4), b))


def insns(w):
    i = 5
    while i < len(w):
        n = w[i] >> 16
        yield i, w[i] & 0xFFFF, n
        i += n


def I(op, *args):
    """Words of one instruction."""
    return [((len(args) + 1) << 16) | op] + list(args)


def f32_id(w):
    return next(w[i+1] for i, op, n in insns(w) if op == 22 and w[i+2] == 32)


def alloc(w, n=1):
    base = w[3]; w[3] += n
    return list(range(base, base + n))


def first_function(w):
    return next(i for i, op, n in insns(w) if op == 54)


def const_f32_bits(w, bits):
    """Id of a float32 OpConstant with these bits; added before the first function if missing."""
    f32 = f32_id(w)
    for i, op, n in insns(w):
        if op == 43 and n == 4 and w[i+1] == f32 and w[i+3] == bits: return w[i+2]
    cid, = alloc(w)
    w[first_function(w):first_function(w)] = I(43, f32, cid, bits)
    return cid


def grain_consts(w):
    """(S, 1.0) constant ids."""
    sbits = SENT_GRAIN if RUNTIME else f32bits(0.0)
    return const_f32_bits(w, sbits), const_f32_bits(w, f32bits(1.0))


def blend(w, ty, mul_op, x, c, out, S, one):
    """Words for  out = x*S + c*(1-S)  (ty scalar f32 with FMul, or float vector with VectorTimesScalar).
    Exact for S = 1.0 (out == x) and S = 0.0 (out == c)."""
    f32 = f32_id(w)
    k, a, b = alloc(w, 3)
    return (I(OP_FSUB, f32, k, one, S) + I(mul_op, ty, a, x, S) + I(mul_op, ty, b, c, k) + I(OP_FADD, ty, out, a, b))


def apply_edits(w, edits):
    """edits: (start, old_len, new_words); applied from the highest start so earlier indices stay valid."""
    for start, old_len, new in sorted(edits, key=lambda e: -e[0]):
        w[start:start+old_len] = new


def patch_motion_noise(blob):
    """Tonemap shaders jitter the sample UV by (noise - 0.5) * motion every frame (stochastic motion blur);
    that per-frame noise is grain while moving. The FSub (noise - 0.5) result is multiplied by S."""
    if not RUNTIME and not BAKED_REMOVE: return blob
    w = words(blob)
    kbits = f32bits(0.754877687)
    cid = None
    for i, op, n in insns(w):
        if op == 43 and n == 4 and w[i+3] == kbits: cid = w[i+2]
    assert cid, 'noise constant not found'
    S, one = grain_consts(w)
    ins = list(insns(w))
    fm = next(k for k, (i, op, n) in enumerate(ins) if op == OP_FMUL and cid in w[i+3:i+5])
    fr = next(k for k in range(fm, len(ins)) if ins[k][1] == 12 and ins[k][2] == 6 and w[ins[k][0]+4] == 10)   # Fract
    sub = next(k for k in range(fr, min(fr + 12, len(ins))) if ins[k][1] == OP_FSUB)
    i = ins[sub][0]
    ty, rid, a, b = w[i+1], w[i+2], w[i+3], w[i+4]
    assert ty == f32_id(w), 'motion dither is not a scalar float'
    tmp, = alloc(w)
    w[i:i+5] = I(OP_FSUB, ty, tmp, a, b) + I(OP_FMUL, ty, rid, tmp, S)
    return struct.pack('<%dI' % len(w), *w)


def patch_shadow_noise(blob):
    """Per-frame lighting noise in the directional light shader:
    1) ShadowNoise() (PCG hash of fragCoord+frame): the noise value becomes x*S + C*(1-S) with C = 0.33/29, which
       also makes the dithered cascade blend (fract(29*c+0.17)) a fixed 0.5 when S = 0.
    2) ssNoise (screen-space contact shadow jitter, IGN + frame): stored value becomes x*S + 0.5*(1-S).
    Modules without these patterns are untouched."""
    if not RUNTIME and not BAKED_REMOVE: return blob
    w = words(blob)
    u = {}
    for i, op, n in insns(w):
        if op == 43 and n == 4 and w[i+3] in (1597334677, 3812015801): u[w[i+3]] = w[i+2]
    if len(u) != 2: return blob
    f32 = f32_id(w)
    c_noise = const_f32_bits(w, f32bits(0.33 / 29.0))
    c_half = const_f32_bits(w, f32bits(0.5))
    S, one = grain_consts(w)
    k_ign = f32bits(52.9829178)
    ign = next((w[i+2] for i, op, n in insns(w) if op == 43 and n == 4 and w[i+1] == f32 and w[i+3] == k_ign), None)
    ins = list(insns(w)); edits = []; ss_done = set()
    # ShadowNoise (standalone or inlined into main): the one FMul(float(hash), 2^-32) in a function that uses both
    # hash constants.
    c32 = next((w[i+2] for i, op, n in insns(w) if op == 43 and n == 4 and w[i+1] == f32 and w[i+3] == 0x2F800000), None)
    fn_start = None
    for k, (i, op, n) in enumerate(ins):
        if op == 54: fn_start = k
        if op == 56 and fn_start is not None:
            body = ins[fn_start:k]
            used = set(x for (j, o, m) in body for x in w[j+1:j+m])
            if c32 and u[1597334677] in used and u[3812015801] in used:
                fm = [j for (j, o, m) in body if o == OP_FMUL and m == 5 and c32 in w[j+3:j+5]]
                assert len(fm) == 1, 'ShadowNoise: expected one FMul by 2^-32, got %d' % len(fm)
                j = fm[0]
                ty, rid, a, b = w[j+1], w[j+2], w[j+3], w[j+4]
                assert ty == f32
                tmp, = alloc(w)
                edits.append((j, 5, I(OP_FMUL, ty, tmp, a, b) + blend(w, ty, OP_FMUL, tmp, c_noise, rid, S, one)))
            fn_start = None
    # ssNoise: Store of Fract(FAdd(FMul(x, 52.98...), frame))
    if ign:
        for k, (i, op, n) in enumerate(ins):
            if op == OP_FMUL and ign in w[i+3:i+5]:
                add = next(j for j in range(k+1, k+4) if ins[j][1] == OP_FADD)
                fr = next(j for j in range(add+1, add+4) if ins[j][1] == 12 and ins[j][2] == 6 and w[ins[j][0]+4] == 10)
                rid = w[ins[fr][0]+2]
                for (j, o, m) in ins[fr:fr+6]:
                    if o == 62 and w[j+2] == rid and j not in ss_done:
                        ss_done.add(j)
                        v, = alloc(w)
                        edits.append((j, m, blend(w, f32, OP_FMUL, rid, c_half, v, S, one) + [w[j]] + [w[j+1], v] + w[j+3:j+m]))
    if not edits: return blob
    apply_edits(w, edits)
    return struct.pack('<%dI' % len(w), *w)


def patch_indirect_noise(blob):
    """IndirectPass: blue-noise texel (Texture fetch at invocation & 63) seeds the indirect ray directions and an
    8-bit dither. The fetched vec4 becomes  fetch*S + (0.5,0.5,0.5,0.5)*(1-S):  S = 0 -> no sampling grain, dither
    term (n-0.5)/127 becomes 0."""
    if not RUNTIME and not BAKED_REMOVE: return blob
    w = words(blob)
    f32 = f32_id(w)
    c63 = next((w[i+2] for i, op, n in insns(w) if op == 44 and n == 5 and w[i+3] == w[i+4]
                and any(o2 == 43 and w[j+2] == w[i+3] and w[j+3] == 63 for j, o2, m in insns(w))), None)
    assert c63, 'v2int(63,63) not found'
    ands = {w[i+2] for i, op, n in insns(w) if op == 199 and c63 in w[i+4:i+5]}
    assert ands, 'AND 63 not found'
    hits = [i for i, op, n in insns(w) if op == 95 and n == 7 and w[i+4] in ands]
    assert len(hits) == 1, 'expected one blue-noise fetch, got %d' % len(hits)
    ty = w[hits[0]+1]
    assert any(op == 23 and w[i+1] == ty and w[i+2] == f32 and w[i+3] == 4 for i, op, n in insns(w)), 'fetch is not a float vec4'
    c_half = const_f32_bits(w, f32bits(0.5))
    S, one = grain_consts(w)
    cv, = alloc(w)
    w[first_function(w):first_function(w)] = I(44, ty, cv, c_half, c_half, c_half, c_half)
    h = next(i for i, op, n in insns(w) if op == 95 and n == 7 and w[i+4] in ands)
    rid = w[h+2]
    tmp, = alloc(w)
    fetch = w[h:h+7]; fetch[2] = tmp
    w[h:h+7] = fetch + blend(w, ty, OP_VTS, tmp, cv, rid, S, one)
    return struct.pack('<%dI' % len(w), *w)


FRAME_NOISE_PREFIXES = ('Light_Spot', 'EnvAlphaTest_frag', 'EnvTreeImposter_frag', 'EnvUndergrowth_frag', 'ObjAlphaTestWind_frag',
                         'TerrainNear_frag', 'TerrainMid_frag', 'ParticleAlphaTest_frag', 'ObjPaint_frag', 'SkinnedVehiclePaint_frag',
                         'EnvGlass_frag', 'SharedGlass_frag', 'ObjAltEmissive2Post_frag', 'Water_frag', 'PoolWater_frag')
FOG_PREFIXES = ('FogLight_frag', 'FogLightShadowed_frag')


def is_fract(w, i, op, n):
    return op == 12 and n == 6 and w[i+4] == 10


def patch_frame_fract(blob):
    """Per-frame fract() noise that picks a threshold or a jitter amount, in the spot-light shaders (screen-space
    shadow ray start) and the foliage shaders (front / back lighting pick per pixel):
      * IGN form:  Fract(52.98 * Fract(dot(fragCoord, k)) + frame)
      * R2 form:   Fract(0.7549 * y + 0.5698 * x + frame + 1.618)
    The Fract result r becomes  r*S + 0.5*(1-S):  S = 1.0 is the original shader, S = 0.0 a fixed 0.5 (no noise)."""
    if not RUNTIME and not BAKED_REMOVE: return blob
    w = words(blob)
    f32 = f32_id(w)
    r2 = next((w[i+2] for i, op, n in insns(w) if op == 43 and n == 4 and w[i+1] == f32 and w[i+3] == f32bits(0.754877687)), None)
    ign = next((w[i+2] for i, op, n in insns(w) if op == 43 and n == 4 and w[i+1] == f32 and w[i+3] == f32bits(52.9829178)), None)
    if not r2 and not ign: return blob
    c_half = const_f32_bits(w, f32bits(0.5))
    S, one = grain_consts(w)
    ins = list(insns(w))
    targets = set()
    for k, (i, op, n) in enumerate(ins):
        if op != OP_FMUL or n != 5: continue
        if ign and ign in w[i+3:i+5]:
            m = w[i+2]
            for j in range(k+1, min(k+5, len(ins))):
                ji, jop, jn = ins[j]
                if jop == OP_FADD and jn == 5 and m in w[ji+3:ji+5]:
                    if j+1 < len(ins) and is_fract(w, *ins[j+1]) and w[ins[j+1][0]+5] == w[ji+2]:
                        targets.add(ins[j+1][0])
                    break
        if r2 and r2 in w[i+3:i+5]:
            dep = {w[i+2]}
            for j in range(k+1, min(k+41, len(ins))):
                ji, jop, jn = ins[j]
                if is_fract(w, ji, jop, jn):
                    if w[ji+5] in dep: targets.add(ji)
                elif jop in (OP_FADD, OP_FSUB, OP_FMUL) and jn == 5 and (w[ji+3] in dep or w[ji+4] in dep):
                    dep.add(w[ji+2])
    if not targets: return blob
    edits = []
    for fi in sorted(targets):
        ty, rid = w[fi+1], w[fi+2]
        assert ty == f32
        tmp, = alloc(w)
        edits.append((fi, 6, [w[fi], ty, tmp] + w[fi+3:fi+6] + blend(w, f32, OP_FMUL, tmp, c_half, rid, S, one)))
    apply_edits(w, edits)
    return struct.pack('<%dI' % len(w), *w)


def patch_fog_jitter(blob):
    """Fog-light shaders: a hash of fragCoord + frame gives a sub-cell jitter in [0,1) (VectorTimesScalar by 2^-24)
    for the fog ray direction. The jitter j becomes  j*S + 0.5*(1-S)."""
    if not RUNTIME and not BAKED_REMOVE: return blob
    w = words(blob)
    f32 = f32_id(w)
    kbits = f32bits(5.96046448e-08)
    kid = next((w[i+2] for i, op, n in insns(w) if op == 43 and n == 4 and w[i+1] == f32 and w[i+3] == kbits), None)
    if not kid: return blob
    v2 = next((w[i+1] for i, op, n in insns(w) if op == 23 and w[i+2] == f32 and w[i+3] == 2), None)
    assert v2, 'vec2 float type not found'
    hits = [i for i, op, n in insns(w) if op == OP_VTS and n == 5 and w[i+1] == v2 and w[i+4] == kid]
    assert len(hits) == 1, 'expected one fog jitter scale, got %d' % len(hits)
    c_half = const_f32_bits(w, f32bits(0.5))
    S, one = grain_consts(w)
    cv, = alloc(w)
    w[first_function(w):first_function(w)] = I(44, v2, cv, c_half, c_half)
    h = next(i for i, op, n in insns(w) if op == OP_VTS and n == 5 and w[i+1] == v2 and w[i+4] == kid)
    rid = w[h+2]
    tmp, = alloc(w)
    w[h:h+5] = [w[h], v2, tmp, w[h+3], w[h+4]] + blend(w, v2, OP_VTS, tmp, cv, rid, S, one)
    return struct.pack('<%dI' % len(w), *w)


def patch_fog_scatter_noise(blob):
    """FogScatter compute (volumetric light fog): a blue-noise texel (ImageFetch at (gid + 7*z) & 63) jitters the froxel
    sample position and depth. The fetched vec4 becomes  fetch*S + 0.5*(1-S)."""
    if not RUNTIME and not BAKED_REMOVE: return blob
    w = words(blob)
    f32 = f32_id(w)
    i32 = next(w[i+1] for i, op, n in insns(w) if op == 21 and w[i+2] == 32 and w[i+3] == 1)
    c63 = next((w[i+2] for i, op, n in insns(w) if op == 44 and n == 5 and w[i+3] == w[i+4]
                and any(o2 == 43 and w[j+2] == w[i+3] and w[j+1] == i32 and w[j+3] == 63 for j, o2, m in insns(w))), None)
    if not c63: return blob
    ands = {w[i+2] for i, op, n in insns(w) if op == 199 and c63 in w[i+4:i+5]}
    hits = [i for i, op, n in insns(w) if op == 95 and n == 7 and w[i+4] in ands]
    assert len(hits) == 1, 'expected one fog blue-noise fetch, got %d' % len(hits)
    ty = w[hits[0]+1]
    assert any(op == 23 and w[i+1] == ty and w[i+2] == f32 and w[i+3] == 4 for i, op, n in insns(w)), 'fetch is not a float vec4'
    c_half = const_f32_bits(w, f32bits(0.5))
    S, one = grain_consts(w)
    cv, = alloc(w)
    w[first_function(w):first_function(w)] = I(44, ty, cv, c_half, c_half, c_half, c_half)
    h = next(i for i, op, n in insns(w) if op == 95 and n == 7 and w[i+4] in ands)
    rid = w[h+2]
    tmp, = alloc(w)
    fetch = w[h:h+7]; fetch[2] = tmp
    w[h:h+7] = fetch + blend(w, ty, OP_VTS, tmp, cv, rid, S, one)
    return struct.pack('<%dI' % len(w), *w)


def patch_sharp(blob):
    """SHARP IMAGE: the Tonemap shaders read the scene colour as 0.9 * scene + 0.1 * glare. The scene sample c gets a
    4-tap unsharp mask whose result is clamped to the min / max of the 5 taps (no halos, no new colours):
        out = clamp(c + K * (c - avg4), min5, max5)         K = SENT_SHARP, 0.0 = Off (out == c exactly)
    The taps are two pixels away along screen x / y (twice the sample coordinate's own derivatives)."""
    runtime = RUNTIME
    if not runtime and BAKED_SHARP == 0: return blob
    w = words(blob)
    f32 = f32_id(w)
    c09 = next((w[i+2] for i, op, n in insns(w) if op == 43 and n == 4 and w[i+1] == f32 and w[i+3] == f32bits(0.899999976)), None)
    glsl = next((w[i+1] for i, op, n in insns(w) if op == 11 and bytes(struct.pack('<%dI' % (n-2), *w[i+2:i+n])).startswith(b'GLSL.std.450')), None)
    v2 = next((w[i+1] for i, op, n in insns(w) if op == 23 and w[i+2] == f32 and w[i+3] == 2), None)
    if not (c09 and glsl and v2): return blob
    K = const_f32_bits(w, SENT_SHARP if runtime else f32bits(BAKED_SHARP))
    c025 = const_f32_bits(w, f32bits(0.25))
    ins = list(insns(w))
    hit = None
    for k, (i, op, n) in enumerate(ins):
        if op != OP_SAMPLE or n != 5: continue
        r = w[i+2]
        for j in range(k+1, min(k+4, len(ins))):
            ji, jop, jn = ins[j]
            if jop == OP_VSHUF and w[ji+3] == r:
                sh = w[ji+2]
                if any(o == OP_VTS and w[x+3] == sh and w[x+4] == c09 for (x, o, m) in ins[j+1:j+4]):
                    hit = i
                    break
        if hit: break
    assert hit, 'scene sample (x0.9) not found'
    i = hit
    ty, rid, img, coord = w[i+1], w[i+2], w[i+3], w[i+4]
    assert any(op == 23 and w[q+1] == ty and w[q+2] == f32 and w[q+3] == 4 for q, op, n in insns(w)), 'scene sample is not a float vec4'
    ids = alloc(w, 32)
    (dx0, dy0, c0, dx, dy, p1, p2, p3, p4, s1, s2, s3, s4, a1, a2, a3, av, d, ds, sh, m1, m2, m3, m4, n1, n2, n3, n4, lo, hi, t1, t2) = ids
    new = []
    new += I(OP_SAMPLE, ty, c0, img, coord)
    new += I(OP_DPDX, v2, dx0, coord) + I(OP_DPDY, v2, dy0, coord)
    new += I(OP_FADD, v2, dx, dx0, dx0) + I(OP_FADD, v2, dy, dy0, dy0)      # taps 2 px away: the TAA upscale blur is ~2 px wide
    new += I(OP_FADD, v2, p1, coord, dx) + I(OP_FSUB, v2, p2, coord, dx)
    new += I(OP_FADD, v2, p3, coord, dy) + I(OP_FSUB, v2, p4, coord, dy)
    for pid, sid in ((p1, s1), (p2, s2), (p3, s3), (p4, s4)):
        new += I(OP_SAMPLE, ty, sid, img, pid)
    new += I(OP_FADD, ty, a1, s1, s2) + I(OP_FADD, ty, a2, s3, s4) + I(OP_FADD, ty, a3, a1, a2)
    new += I(OP_VTS, ty, av, a3, c025)
    new += I(OP_FSUB, ty, d, c0, av) + I(OP_VTS, ty, ds, d, K) + I(OP_FADD, ty, sh, c0, ds)
    new += I(OP_EXTINST, ty, m1, glsl, 37, c0, s1) + I(OP_EXTINST, ty, m2, glsl, 37, s2, s3) + I(OP_EXTINST, ty, m3, glsl, 37, m1, m2) + I(OP_EXTINST, ty, lo, glsl, 37, m3, s4)
    new += I(OP_EXTINST, ty, n1, glsl, 40, c0, s1) + I(OP_EXTINST, ty, n2, glsl, 40, s2, s3) + I(OP_EXTINST, ty, n3, glsl, 40, n1, n2) + I(OP_EXTINST, ty, hi, glsl, 40, n3, s4)
    new += I(OP_EXTINST, ty, t1, glsl, 37, sh, hi) + I(OP_EXTINST, ty, rid, glsl, 40, t1, lo)
    w[i:i+5] = new
    return struct.pack('<%dI' % len(w), *w)


def patch_taa_clip(blob):
    """SHARP IMAGE, part 2: the TAA pass clamps the (reprojected) history colour into an ellipsoid  mean +- sigma  built from the
    half-resolution neighbourhood:  d = hist - mean;  if |d / sigma|^2 > 1  hist = mean + d / |d / sigma|.  That clamp throws away
    every detail finer than the half-res neighbourhood, which is the soft look. Here sigma is multiplied by R = 1 + 0.75 * K
    (K = SENT_SHARP: 0.0 = Off -> R = 1.0, the stock shader exactly; 2.0 = On -> R = 2.5). A wider box keeps more history detail
    (slightly more trailing on fast motion). No extra texture reads, three ALU ops per pixel."""
    runtime = RUNTIME
    if not runtime and BAKED_SHARP == 0: return blob
    w = words(blob)
    f32 = f32_id(w)
    v3 = next((w[i+1] for i, op, n in insns(w) if op == 23 and w[i+2] == f32 and w[i+3] == 3), None)
    if v3 is None: return blob
    K = const_f32_bits(w, SENT_SHARP if runtime else f32bits(BAKED_SHARP))
    c075 = const_f32_bits(w, f32bits(0.75))
    c1 = const_f32_bits(w, f32bits(1.0))
    ins = list(insns(w))
    hit = None
    for k in range(len(ins) - 1):
        i, op, n = ins[k]
        j, op2, n2 = ins[k+1]
        # %q = OpFDiv v3 %num %sigma ; %d = OpDot float %q %q
        if op == 136 and n == 5 and w[i+1] == v3 and op2 == 148 and w[j+3] == w[i+2] and w[j+4] == w[i+2]:
            hit = i; break
    if hit is None: return blob
    i = hit
    sigma = w[i+4]
    r1, r, sg = alloc(w, 3)
    new = I(OP_FMUL, f32, r1, K, c075) + I(OP_FADD, f32, r, c1, r1) + I(OP_VTS, v3, sg, sigma, r)
    w[i+4] = sg
    w[i:i] = new
    return struct.pack('<%dI' % len(w), *w)


RECON = os.environ.get('P3_TAA_RECON', '0') == '1'     # OFF by default: it made motion blocky (2x2 point-sampled blocks); 1 = soft upsample weighting (the snap fix below stays)
RECON_C = 14.0                                          # weight = exp(-C * |d|^2), d = distance (in 2x2 blocks) between pixel centre and this frame's jittered sample


def patch_taa_recon(blob):
    """TAA_frag_Opt temporal upsample, part 3 (SHARP IMAGE): better use of the half-size frame.
    Stock: every frame only 1 pixel in 4 (the one the jitter pushed the sample towards) takes the new half-size sample (hard gate
    step(|d|, band), d = fract(pc0.xy + frag * pc0.z) - 0.5); the other 3 keep history and get the new frame only on disocclusion.
    Two edits:
      1. (always, bit-exact at the stock scale 0.5) the texel snap of the fresh sample used the constants 0.5 / 2.0, i.e. it is hard-wired to
         a half-size source. They now come from pc0.z (= AGAPI_screen_taa_scale), so a full-size source (NATIVE RES) is sampled at its own
         texel instead of the centre of a 2x2 block (a 2x2 box blur with a linear sampler).
      2. (K = SENT_SHARP > 0) every pixel takes the new sample of its own 2x2 block every frame, with weight exp(-C * |d|^2) instead of the
         0 / 1 gate: samples that landed close to the pixel centre count a lot, far ones little. min(K, 1) blends gate -> soft; K = 0.0 is
         the stock shader exactly."""
    runtime = RUNTIME
    native = os.environ.get('P3_NATIVE_RES', '0') == '1'
    nojit = os.environ.get('P3_NO_JITTER', '0') == '1'      # NO JITTER (patch_no_jitter.py): plain bilinear upsample for every pixel
    link = runtime and not nojit and os.environ.get('P3_JITTER_LINK', '1') != '0'   # NO JITTER linked to REMOVE GRAIN: bilinear upsample when S = 0 (patch_menu.py zeroes the jitter amplitude then)
    if not runtime and BAKED_SHARP == 0 and not native and not nojit: return blob
    w = words(blob)
    f32 = f32_id(w)
    v2 = next((w[i+1] for i, op, n in insns(w) if op == 23 and w[i+2] == f32 and w[i+3] == 2), None)
    glsl = next((w[i+1] for i, op, n in insns(w) if op == 11 and bytes(struct.pack('<%dI' % (n-2), *w[i+2:i+n])).startswith(b'GLSL.std.450')), None)
    i32 = next((w[i+1] for i, op, n in insns(w) if op == 21 and w[i+2] == 32 and w[i+3] == 1), None)
    u32 = next((w[i+1] for i, op, n in insns(w) if op == 21 and w[i+2] == 32 and w[i+3] == 0), None)
    if None in (v2, glsl, i32, u32): return blob
    def cint(ty, v): return next((w[i+2] for i, op, n in insns(w) if op == 43 and n == 4 and w[i+1] == ty and w[i+3] == v), None)
    c_i0, c_u2 = cint(i32, 0), cint(u32, 2)
    pcvar = next((w[i+2] for i, op, n in insns(w) if op == 59 and w[i+3] == 9), None)
    if None in (c_i0, c_u2, pcvar): return blob
    soft_on = RECON and (runtime or BAKED_SHARP > 0)
    # every constant first (const_f32_bits inserts words, which would move later positions)
    c05, c2, c1 = const_f32_bits(w, f32bits(0.5)), const_f32_bits(w, f32bits(2.0)), const_f32_bits(w, f32bits(1.0))
    if link and not soft_on: cS = const_f32_bits(w, SENT_GRAIN)
    if soft_on:
        K = const_f32_bits(w, SENT_SHARP if runtime else f32bits(BAKED_SHARP))
        cnc = const_f32_bits(w, f32bits(-RECON_C))
    ins = list(insns(w))
    shuf23 = {w[i+2] for i, op, n in ins if op == OP_VSHUF and n == 7 and w[i+5:i+7] == [2, 3]}
    ac = [w[i+2] for i, op, n in ins if op == 65 and n == 6 and w[i+3] == pcvar and w[i+4] == c_i0 and w[i+5] == c_u2]
    if len(ac) != 1: return blob
    ld = [w[i+2] for i, op, n in ins if op == 61 and n == 4 and w[i+3] == ac[0]]
    if len(ld) != 1: return blob
    r = ld[0]                                                   # pc0.z
    vts_half = [i for i, op, n in ins if op == OP_VTS and n == 5 and w[i+1] == v2 and w[i+3] in shuf23 and w[i+4] == c05]
    vts_two = [i for i, op, n in ins if op == OP_VTS and n == 5 and w[i+1] == v2 and w[i+3] in shuf23 and w[i+4] == c2]
    if len(vts_half) != 1 or len(vts_two) != 1: return blob
    inv, = alloc(w)
    edits = [(vts_half[0] + 4, 1, [r]), (vts_two[0] + 4, 1, [inv]), (vts_two[0], 0, I(136, f32, inv, c1, r))]
    if soft_on:
        step = [(i, w[i+2], w[i+5]) for i, op, n in ins if op == OP_EXTINST and n == 7 and w[i+1] == v2 and w[i+4] == 48]
        if len(step) != 1: return blob
        si, S2, edge = step[0]
        dfn = [w[i+5] for i, op, n in ins if op == OP_EXTINST and n == 6 and w[i+1] == v2 and w[i+2] == edge and w[i+4] == 4]   # FAbs(d)
        if len(dfn) != 1: return blob
        d = dfn[0]
        ext = {w[i+2] for i, op, n in ins if op == 81 and n == 5 and w[i+3] == S2}
        gm = [(i, w[i+2]) for i, op, n in ins if op == OP_FMUL and n == 5 and w[i+1] == f32 and w[i+3] in ext and w[i+4] in ext and w[i+3] != w[i+4]]
        if len(gm) != 1: return blob
        gi, G = gm[0]
        fs = [(i, w[i+2]) for i, op, n in ins if op == OP_FSUB and n == 5 and w[i+1] == v2 and w[i+4] == S2]
        if len(fs) != 1: return blob
        oi, M = fs[0]
        mix = [i for i, op, n in ins if op == OP_EXTINST and n == 8 and w[i+1] == v2 and w[i+4] == 46 and w[i+7] == M]
        users = [i for i, op, n in ins if op == OP_FMUL and n == 5 and w[i+1] == f32 and G in (w[i+3], w[i+4])]
        if len(mix) != 1 or len(users) != 1: return blob
        ssq, nc, g, kk, soft, om, m2 = alloc(w, 7)
        new = (I(148, f32, ssq, d, d) + I(OP_FMUL, f32, nc, ssq, cnc) + I(OP_EXTINST, f32, g, glsl, 27, nc)
               + I(OP_EXTINST, f32, kk, glsl, 37, K, c1) + I(OP_EXTINST, f32, soft, glsl, 46, G, g, kk) + I(OP_FSUB, f32, om, c1, kk))
        u = users[0]
        edits += [(gi + 5, 0, new), (u + (3 if w[u+3] == G else 4), 1, [soft]),
                  (oi + 5, 0, I(OP_VTS, v2, m2, M, om)), (mix[0] + 7, 1, [m2])]
    if nojit:
        # jitter is 0: no sub-pixel sample positions to snap to, so every pixel samples the low-res frame bilinearly at its own uv
        # (FMix weight (1,1) instead of 1 - gate): same picture as a plain upscale, stable between frames
        if not soft_on:
            step = [(w[i+2]) for i, op, n in ins if op == OP_EXTINST and n == 7 and w[i+1] == v2 and w[i+4] == 48]
            if len(step) != 1: return blob
            fs = [(i, w[i+2]) for i, op, n in ins if op == OP_FSUB and n == 5 and w[i+1] == v2 and w[i+4] == step[0]]
            if len(fs) != 1: return blob
            oi, M = fs[0]
            mix = [i for i, op, n in ins if op == OP_EXTINST and n == 8 and w[i+1] == v2 and w[i+4] == 46 and w[i+7] == M]
            if len(mix) != 1: return blob
            edits.append((mix[0] + 7, 1, [w[oi+3]]))
        else:
            edits = [(a, b, [w[oi+3]] if (a == mix[0] + 7) else c) for a, b, c in edits]
    if link and not soft_on:
        # REMOVE GRAIN On (S = 0) also means no jitter (patch_menu.py): every pixel samples the low-res frame bilinearly at its own uv, i.e. the
        # FMix weight (1 - gate) M becomes (1,1). Weight = M * S + (1,1) * (1 - S): S = 1.0 (Off) is bit-exactly the stock weight (M*1 + 0).
        step = [w[i+2] for i, op, n in ins if op == OP_EXTINST and n == 7 and w[i+1] == v2 and w[i+4] == 48]
        if len(step) != 1: return blob
        fs = [(i, w[i+2]) for i, op, n in ins if op == OP_FSUB and n == 5 and w[i+1] == v2 and w[i+4] == step[0]]
        if len(fs) != 1: return blob
        oi, M = fs[0]
        mix = [i for i, op, n in ins if op == OP_EXTINST and n == 8 and w[i+1] == v2 and w[i+4] == 46 and w[i+7] == M]
        if len(mix) != 1: return blob
        oms, t1, t2, mw = alloc(w, 4)
        edits += [(oi + 5, 0, I(OP_FSUB, f32, oms, c1, cS) + I(OP_VTS, v2, t1, M, cS) + I(OP_VTS, v2, t2, w[oi+3], oms) + I(OP_FADD, v2, mw, t1, t2)),
                  (mix[0] + 7, 1, [mw])]
    apply_edits(w, edits)
    return struct.pack('<%dI' % len(w), *w)


def patch_tonemap(blob):
    return patch_sharp(patch_motion_noise(blob))


PATCHES = {
    'TAA_frag_Opt.spv': lambda b: patch_taa_recon(patch_taa_clip(b)),
    'TonemapLens_frag.spv': patch_tonemap,
    'TonemapLens_frag_EDR.spv': patch_tonemap,
    'TonemapLens_frag_Opt.spv': patch_tonemap,
    'Tonemap_frag_Opt.spv': patch_tonemap,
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
    blobs = {}; done = set(); n_light = n_ind = n_frame = n_fog = n_scat = 0
    for k in order:
        no, off, sz, nm = ent[k]
        b = d[off:off+sz]
        if nm in PATCHES:
            b = PATCHES[nm](b); done.add(nm); print('patched', nm, sz, '->', len(b))
        if nm.startswith('IndirectPass_comp'):
            b = patch_indirect_noise(b); n_ind += 1; print('indirect', nm, sz, '->', len(b))
        if nm.startswith('FogScatter_comp'):
            nb = patch_fog_scatter_noise(b)
            if nb is not b: n_scat += 1; print('fog scatter', nm, len(b), '->', len(nb))
            b = nb
        if nm.endswith('_frag.spv') or '_frag_' in nm:
            if nm.startswith(FRAME_NOISE_PREFIXES):
                nb = patch_frame_fract(b)
                if nb is not b: n_frame += 1; print('frame noise', nm, len(b), '->', len(nb))
                b = nb
            elif nm.startswith(FOG_PREFIXES):
                nb = patch_fog_jitter(b)
                if nb is not b: n_fog += 1; print('fog jitter', nm, len(b), '->', len(nb))
                b = nb
        if nm.endswith('.spv') and nm not in PATCHES and nm.startswith('Light'):
            nb = patch_shadow_noise(b)
            if nb is not b: n_light += 1; print('shadow', nm, len(b), '->', len(nb))
            b = nb
        blobs[k] = b
    assert done == set(PATCHES), 'missing: %s' % (set(PATCHES) - done)
    assert n_ind == 8, 'expected 8 IndirectPass modules, got %d' % n_ind
    assert n_frame >= 38, 'expected the spot-light and foliage modules to be patched, got %d' % n_frame
    assert n_scat == 2, 'expected 2 FogScatter modules, got %d' % n_scat
    assert n_fog >= 4, 'expected the fog-light modules to be patched, got %d' % n_fog
    assert n_light >= 30, 'expected the directional light modules to be patched, got %d' % n_light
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
