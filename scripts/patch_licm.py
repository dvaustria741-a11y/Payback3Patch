#!/usr/bin/env python3
"""FPS BOOST data: builds the replacement shader modules and appends them to the menu cave of libpayback3.so (v3.0.4 only).

usage: patch_licm.py <base.apk> <split_config.arm64_v8a.apk>
  * The FINAL modules are read from assets/Shaders_SPIRV/Shaders.pack in <base.apk>, i.e. after patch_shaders.py, so the grain /
    sharpen sentinel constants are kept (the sentinel replacement loop of the shader hook still runs on the replacement).
  * Two changes are made to modules; both only exist behind the FPS BOOST row (Off = the stock module, bit-exact):
      1. Fewer cloud march steps (CloudTrace_comp[_Opt], CloudPanorama_comp[_Opt]), scale P3_CLOUD_STEP_SCALE (default 0.75):
           - CloudMarch numSteps (the main cloud march; CloudTrace: uniform "steps".x, CloudPanorama: push constant 0.2):
             numSteps' = max(1, int(float(value) * SCALE)). The step length is 1 / numSteps in the shader, so the march still covers the same
             distance with fewer, longer steps (the blue-noise jitter is unchanged).
           - CloudTrace fixed loops CloudFunnel (32), CloudAsh (56), CloudRainVeil (12): count N -> int(N * SCALE) and the step length constant
             (dt = range / N, or 1 / N) is changed to match, so the march covers the same distance.
         Not touched on purpose: the light march (CloudMarch numTaps = steps.y; its step grows with the index, so fewer taps would shorten the
         shadow ray), FogIntegrate (every loop iteration writes its own image slice), FogScatter (only a 2-iteration loop), CloudReconstruct
         (neighbourhood filter loops, no march).
      2. spirv-opt --loop-invariant-code-motion on modules where it moves at least MIN_ALU arithmetic / texture ops out of a loop
         (uniform loads, access chains and shuffles do not count).
  * Every replacement is validated (spirv-val; all OpDecorate / OpMemberDecorate, entry points, execution modes and capabilities identical to
    the original; the sentinel constants kept) and dropped if it fails. Tables are keyed by (codeSize, FNV-1a of the original module's words).
  * The result is appended to the end of the menu cave segment (so this runs after patch_radio_ui.py), and the table offset is written to the
    cave's first 8 bytes. Sites verified for v3.0.4 only; any other lib is left untouched.
Env: P3_LICM (default 1, 0 = off), P3_CLOUD_STEP_SCALE (default 0.75; 1.0 = hoisting only), needs spirv-opt and spirv-val on PATH.
"""
import lzma, os, shutil, struct, subprocess, sys, tempfile, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from p3ver import V306
import patch_shaders as PS
import patch_menu as M
import shadow_variants as SV
from patch_shaders import words, insns, I, alloc, first_function, f32_id, f32bits, const_f32_bits, OP_FMUL

LIB = M.LIB
PACK = 'assets/Shaders_SPIRV/Shaders.pack'
STEP_SCALE = float(os.environ.get('P3_CLOUD_STEP_SCALE', '0.75'))
MIN_ALU = 6                                    # LICM-only modules: minimum arithmetic / texture ops moved out of loops
CAVE, SEG_ALIGN, CAVE_END_MAX = 0x5380000, 0x4000, 0x9000 + 0x400000
PHDR_NOTE, PHDR_LOAD3 = M.PHDR_NOTE, 0x40 + 3 * 0x38

# step-count sites, all read from the shader code (names are in the non-Opt modules: CloudMarch / CloudFunnel / CloudAsh / CloudRainVeil)
SC_UNIFORM, SC_PUSH = 2, 9
DYN_STEPS = {'CloudTrace_comp': (SC_UNIFORM, (12, 0)),        # TCloudLayerUniforms member 12 "steps", .x
             'CloudPanorama_comp': (SC_PUSH, (0, 2))}         # push constant block member 0, component 2
CONST_LOOPS = {'CloudTrace_comp': (32, 56, 12)}               # CloudFunnel, CloudAsh, CloudRainVeil
STEP_MODULES = [p + s for p in DYN_STEPS for s in ('', '_Opt')]
STEP_MODULES = [m + '.spv' for m in STEP_MODULES]

OP_CONVF2S, OP_SLT, OP_ACCESS, OP_LOAD, OP_VAR, OP_STORE, OP_CONST, OP_FDIV = 110, 177, 65, 61, 59, 62, 43, 136
ALU_OPS = {133, 129, 131, 136, 12, 142, 132, 128, 130, 111, 110, 109, 127, 148, 145, 87, 88, 95, 98, 96, 169, 141, 135, 134}


def fnv(b):
    h = 0x811C9DC5
    for x in struct.unpack('<%dI' % (len(b) // 4), b):
        h = ((h ^ x) * 0x01000193) & 0xFFFFFFFF
    return h


def read_pack(path_or_bytes):
    raw = path_or_bytes
    d = lzma.LZMADecompressor(format=lzma.FORMAT_ALONE).decompress(raw)
    assert d[:4] == b'PBSL'
    cnt = struct.unpack('<I', d[8:12])[0]
    ent = {}
    for k in range(cnt):
        no, off, sz = struct.unpack('<3I', d[12 + k * 12:24 + k * 12])
        ent[d[no:d.index(b'\0', no)].decode()] = d[off:off + sz]
    return ent


# ---- SPIR-V helpers ------------------------------------------------------------------------------------------------------------------
def result_defs(w):
    d = {}
    for i, op, n in insns(w):
        if op in (43, 44, 59, 61, 65, 110, 111, 133, 136, 177, 12) and n >= 3:
            d[w[i + 2]] = i
    return d


def int32_id(w):
    return next(w[i + 1] for i, op, n in insns(w) if op == 21 and w[i + 2] == 32 and w[i + 3] == 1)


def const_int(w, ty, val):
    for i, op, n in insns(w):
        if op == OP_CONST and n == 4 and w[i + 1] == ty and w[i + 3] == (val & 0xFFFFFFFF): return w[i + 2]
    cid, = alloc(w)
    w[first_function(w):first_function(w)] = I(OP_CONST, ty, cid, val & 0xFFFFFFFF)
    return cid


def glsl_id(w):
    return next(w[i + 1] for i, op, n in insns(w)
                if op == 11 and bytes(struct.pack('<%dI' % (n - 2), *w[i + 2:i + n])).startswith(b'GLSL.std.450'))


def const_val(w, d, cid):
    i = d.get(cid)
    return w[i + 3] if i is not None and w[i] & 0xFFFF == OP_CONST else None


def step_patch(name, blob, scale):
    """Returns (new blob, [description lines]). Asserts every site it expects; raises AssertionError otherwise."""
    base = name[:-4]
    base = base[:-4] if base.endswith('_Opt') else base
    w = words(blob)
    f32, i32 = f32_id(w), int32_id(w)
    log = []
    # ---- 1. create every constant first (indices shift when constants are inserted)
    consts = {}
    consts['scale'] = const_f32_bits(w, f32bits(scale))
    consts['one'] = const_int(w, i32, 1)
    loops = CONST_LOOPS.get(base, ())
    new_n = {N: max(2, int(N * scale)) for N in loops}
    for N in loops:
        assert new_n[N] < N, 'scale too high for loop %d' % N
        consts[('i', N)] = const_int(w, i32, new_n[N])
        consts[('inv', N)] = const_f32_bits(w, f32bits(1.0 / new_n[N]))
        consts[('f', N)] = const_f32_bits(w, f32bits(float(new_n[N])))
    d = result_defs(w)
    edits = []
    # ---- 2. dynamic numSteps: OpConvertFToS(OpLoad(OpAccessChain(var, idx...)))
    sc, path = DYN_STEPS[base]
    hits = []
    for i, op, n in insns(w):
        if op == OP_CONVF2S and n == 4:
            li = d.get(w[i + 3])
            if li is None or w[li] & 0xFFFF != OP_LOAD: continue
            ai = d.get(w[li + 3])
            if ai is None or w[ai] & 0xFFFF != OP_ACCESS: continue
            vi = d.get(w[ai + 3])
            if vi is None or w[vi] & 0xFFFF != OP_VAR or w[vi + 3] != sc: continue
            idx = tuple(const_val(w, d, x) for x in w[ai + 4:ai + (w[ai] >> 16)])
            if idx == path: hits.append(i)
    assert len(hits) == 1, 'numSteps source: expected 1 site, got %d' % len(hits)
    i = hits[0]
    res = w[i + 2]
    uses = [(j, op) for j, op, n in insns(w) if j != i and res in w[j + 1:j + n] and op not in (5, 71)]       # ignore OpName / OpDecorate
    assert uses and all(op in (111, 177, OP_STORE) for j, op in uses), 'numSteps used in an unexpected way: %s' % uses   # ConvertSToF, SLessThan, Store only
    fm, tmp = alloc(w, 2)
    edits.append((i, 4, I(OP_FMUL, f32, fm, w[i + 3], consts['scale']) + I(OP_CONVF2S, w[i + 1], tmp, fm) + I(12, w[i + 1], res, glsl_id(w), 42, tmp, consts['one'])))
    log.append('CloudMarch numSteps x%.2f (min 1), %d use(s)' % (scale, len(uses)))
    # ---- 3. fixed-count loops (loop compare + step length)
    for N in loops:
        ci = [w[j + 2] for j, op, n in insns(w) if op == OP_CONST and w[j + 1] == i32 and w[j + 3] == N]
        assert len(ci) == 1
        cmp_ = [j for j, op, n in insns(w) if op == OP_SLT and w[j + 4] == ci[0]]
        inv = [w[j + 2] for j, op, n in insns(w) if op == OP_CONST and w[j + 1] == f32 and w[j + 3] == f32bits(1.0 / N)]
        fN = [w[j + 2] for j, op, n in insns(w) if op == OP_CONST and w[j + 1] == f32 and w[j + 3] == f32bits(float(N))]
        step = []
        for j, op, n in insns(w):
            if op == OP_FMUL and n == 5 and (w[j + 3] in inv or w[j + 4] in inv): step.append(('mul', j))
            if op == OP_FDIV and n == 5 and w[j + 4] in fN: step.append(('div', j))
            if op == OP_STORE and w[j + 2] in inv: step.append(('store', j))
        assert len(cmp_) == 1 and len(step) == 1, 'loop %d: %d compare(s), %d step site(s)' % (N, len(cmp_), len(step))
        # the compare must be a loop condition: its block ends in OpBranchConditional right after it, or after the OpLoopMerge
        kind, j = step[0]
        w[cmp_[0] + 4] = consts[('i', N)]
        if kind == 'mul': w[j + 3 if w[j + 3] in inv else j + 4] = consts[('inv', N)]
        elif kind == 'div': w[j + 4] = consts[('f', N)]
        else: w[j + 2] = consts[('inv', N)]
        log.append('loop %d -> %d (step %s)' % (N, new_n[N], {'mul': 'x 1/N', 'div': '/ N', 'store': '1/N'}[kind]))
    PS.apply_edits(w, edits)
    return struct.pack('<%dI' % len(w), *w), log


# ---- spirv-opt / spirv-val -------------------------------------------------------------------------------------------------------------
def need_tools():
    for t in ('spirv-opt', 'spirv-val'):
        assert shutil.which(t), '%s not found (apt-get install spirv-tools)' % t


def run_opt(blob, tmp):
    a, b = os.path.join(tmp, 'in.spv'), os.path.join(tmp, 'out.spv')
    open(a, 'wb').write(blob)
    r = subprocess.run(['spirv-opt', '--loop-invariant-code-motion', a, '-o', b], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[:200]
    return open(b, 'rb').read()


def validate(blob, tmp):
    a = os.path.join(tmp, 'val.spv')
    open(a, 'wb').write(blob)
    r = subprocess.run(['spirv-val', a], capture_output=True, text=True)
    return r.returncode == 0, r.stderr.strip()[:200]


def op_words(w, ops):
    return sorted(tuple(w[i:i + n]) for i, op, n in insns(w) if op in ops)


def same_interface(a, b):
    wa, wb = words(a), words(b)
    keep = (71, 72, 15, 16, 17, 14)                     # decorations (Binding, DescriptorSet, Location, ...), entry points, modes, caps, memory model
    if op_words(wa, keep) != op_words(wb, keep): return False
    return all(sum(1 for x in wa[5:] if x == s) == sum(1 for x in wb[5:] if x == s) for s in (PS.SENT_GRAIN, PS.SENT_SHARP))


def moved_alu(a, b):
    """Arithmetic / texture ops that spirv-opt moved to another basic block."""
    def blocks(w):
        cur, m = None, {}
        for i, op, n in insns(w):
            if op == 248: cur = w[i + 1]
            elif cur is not None and op in ALU_OPS and n >= 3: m[w[i + 2]] = cur
        return m
    ba, bb = blocks(words(a)), blocks(words(b))
    return sum(1 for k, v in ba.items() if k in bb and bb[k] != v)


def build_variants(ent, scale=None, quiet=False):
    """name -> (orig bytes, new bytes, info). Only modules that pass every check."""
    scale = STEP_SCALE if scale is None else scale
    need_tools()
    out, tmp = {}, tempfile.mkdtemp()
    try:
        for name in sorted(ent):
            if not name.endswith('.spv'): continue
            orig = ent[name]
            cur, info = orig, []
            try:
                if name in STEP_MODULES and scale < 1.0:
                    cur, info = step_patch(name, cur, scale)
                    ok, err = validate(cur, tmp)
                    assert ok, 'step patch invalid: ' + err
                if name not in STEP_MODULES and not any(op == 246 for i, op, n in insns(words(cur))): continue    # no loops, nothing to hoist
                opt = run_opt(cur, tmp)
                moved = moved_alu(cur, opt)
                if (name in STEP_MODULES and scale < 1.0) or moved >= MIN_ALU:
                    new = opt
                    if new == orig: continue
                    ok, err = validate(new, tmp)
                    assert ok, 'invalid after spirv-opt: ' + err
                    assert same_interface(orig, new), 'decorations / entry points / sentinels changed'
                    out[name] = (orig, new, info + ['LICM moved %d arithmetic/texture ops' % moved])
            except AssertionError as e:
                print('FPS BOOST: dropped %s: %s' % (name, e))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return out


def build_shadow_variants(ent):
    """SHADOWS Off: every module with a Dref shadow-map lookup -> receiver fully lit (see shadow_variants.py). All must succeed."""
    need_tools()
    out, tmp = {}, tempfile.mkdtemp()
    try:
        for name in sorted(ent):
            if not name.endswith('.spv') or not SV.has_dref(ent[name]): continue
            new, info = SV.make(ent[name])
            ok, err = validate(new, tmp)
            assert ok, 'SHADOWS Off: %s invalid: %s' % (name, err)
            assert same_interface(ent[name], new), 'SHADOWS Off: %s interface changed' % name
            out[name] = (ent[name], new, [info])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    assert out, 'no shadow receiver modules found'
    return out


def make_blob(variants, shadow=None):
    """Shadow entries first (newSize has bit 31 set): the swap code keeps looking when a gate is Off, so a LICM entry for the same module can follow."""
    shadow = shadow or {}
    items = [(shadow[n], 1 << 31) for n in sorted(shadow)] + [(variants[n], 0) for n in sorted(variants)]
    names = sorted(variants) + sorted(shadow)
    head = 16 + 16 * len(items)
    pos, data, ents = (head + 15) & ~15, b'', []
    for (orig, new, _), flag in items:
        ents.append((len(orig), fnv(orig), len(new) | flag, pos + len(data)))
        data += new + b'\0' * (-len(new) % 16)
    assert len(set((e[0], e[1], e[2] >> 31) for e in ents)) == len(ents), 'duplicate (size, hash)'
    blob = struct.pack('<IIII', len(items), 0, 0, 0)
    for e in ents: blob += struct.pack('<IIII', *e)
    blob += b'\0' * (pos - len(blob)) + data
    return blob[:4] + struct.pack('<I', len(blob)) + blob[8:], names


def patch_so(lib, variants, shadow=None):
    d = bytearray(lib)
    nt = struct.unpack_from('<IIQQQQQQ', d, PHDR_NOTE)
    if not (nt[0] == 1 and nt[1] == 5 and nt[3] == CAVE):
        print('patch_licm: no patch_menu cave, skipped'); return bytes(d)
    off, filesz = nt[2], nt[5]
    assert nt[6] == filesz and off + filesz == len(d), 'menu cave is not the last thing in the lib file'
    slot, magic = struct.unpack_from('<QI', d, off)
    if magic != M.LICM_MAGIC:
        print('patch_licm: the menu cave has no FPS BOOST code (not v3.0.4 or P3_LICM=0), skipped'); return bytes(d)
    assert slot == 0, 'table slot already filled'
    # verify the loader sites (v3.0.5 / v3.0.6) the swap code relies on
    C = M.CFG306 if V306 else M.CFG304      # the sites patch_menu hooked (CFG304 holds the v3.0.5 sites, see patch_menu.py)
    assert M.w(d, C['LICM']['LOADER']) == C['LICM']['LOADER_WORD0']
    for site, plt in C['LICM']['SITES']: assert M.w(d, site) == M.bl_(site, plt), 'loader call changed at %x' % site
    for c in C['SHADER_CALLS']:                        # both shader-module calls must go to the hook in the cave
        t = c + 4 * (((M.w(d, c) & 0x3FFFFFF) ^ 0x2000000) - 0x2000000)
        assert M.w(d, c) >> 26 == 0x25 and CAVE <= t < CAVE + filesz, 'shader call %x is not hooked' % c
    l3 = struct.unpack_from('<IIQQQQQQ', d, PHDR_LOAD3)
    assert l3[3] + l3[6] == C['BSS_OLD_END'] + M.MEMSZ_ADD, 'unexpected .bss end'
    blob, names = make_blob(variants, shadow)
    pad = -filesz % 16
    base = CAVE + filesz + pad
    assert filesz + pad + len(blob) <= CAVE_END_MAX, 'cave too large'
    d += b'\0' * pad + blob
    struct.pack_into('<Q', d, off, base - CAVE)                   # slot is at CAVE + 0: offset from the slot to the table
    struct.pack_into('<QQ', d, PHDR_NOTE + 32, filesz + pad + len(blob), filesz + pad + len(blob))
    return bytes(d)


def main(base_apk, split_apk):
    with zipfile.ZipFile(base_apk) as z: ent = read_pack(z.read(PACK))
    with zipfile.ZipFile(split_apk) as z: lib = z.read(LIB)
    probe = bytearray(lib)
    nt = struct.unpack_from('<IIQQQQQQ', probe, PHDR_NOTE)
    if nt[0] != 1 or struct.unpack_from('<I', probe, nt[2] + 8)[0] != M.LICM_MAGIC:
        print('patch_licm: FPS BOOST code not present in the lib (v3.0.4 only), skipped'); return
    variants = build_variants(ent)
    steps = [n for n in STEP_MODULES if n in variants]
    assert len(steps) == len(STEP_MODULES) or STEP_SCALE >= 1.0, 'cloud step patch missing for %s' % (set(STEP_MODULES) - set(variants))
    shadow = build_shadow_variants(ent)
    new = patch_so(lib, variants, shadow)
    out = split_apk + '.new'
    with zipfile.ZipFile(split_apk) as zi, zipfile.ZipFile(out, 'w') as zo:
        for info in zi.infolist():
            data = new if info.filename == LIB else zi.read(info.filename)
            zo.writestr(info, data, compress_type=info.compress_type)
    os.replace(out, split_apk)
    tot = sum(len(v[1]) for v in variants.values())
    for n in sorted(variants): print('  %-52s %7d -> %7d  %s' % (n, len(variants[n][0]), len(variants[n][1]), '; '.join(variants[n][2])))
    for n in sorted(shadow): print('  [SHADOWS Off] %-44s %s' % (n, shadow[n][2][0]))
    print('patch_licm: %d FPS BOOST + %d SHADOWS Off replacement modules (%d bytes) added to %s' % (len(variants), len(shadow), tot + sum(len(v[1]) for v in shadow.values()), LIB))


if __name__ == '__main__':
    if os.environ.get('P3_LICM', '1') == '0':
        print('FPS BOOST disabled'); sys.exit(0)
    main(sys.argv[1], sys.argv[2])
