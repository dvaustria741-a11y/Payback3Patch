"""SHADOWS Off shader variants (v3.0.4). For every module that samples a shadow map with hardware depth compare
(OpImageSampleDref*), build a copy that treats every receiver as fully lit:
  1. every OpImageSampleDref*Lod result becomes the constant 1.0 (OpCopyObject). The PCF / penumbra averages then still sum to 1.0.
  2. contact-hardening "fully blocked" paths: an OpPhi that merges a Dref-derived value with the constant 0.0 gets that 0.0 replaced by 1.0
     (e.g. Light_Directional: gather of the blocker depths says every tap is occluded -> visibility 0).
Which module is swapped, and when, is decided by patch_licm.py / the cave code (only when SHADOWS = Off was latched at start-up).
"""
import struct
import patch_shaders as PS
from patch_shaders import words, insns, I, f32_id, f32bits, const_f32_bits, apply_edits

DREF = (89, 90, 91, 92)            # OpImageSampleDref{Implicit,Explicit}Lod, OpImageSampleProjDref{Implicit,Explicit}Lod
OP_COPY, OP_PHI, OP_STORE, OP_LOAD = 83, 245, 62, 61
SKIP = {71, 72, 5, 6, 248, 249, 250, 251, 252, 253, 254, 255, 246, 247, 62}


def has_dref(blob):
    return any(op in DREF for i, op, n in insns(words(blob)))


def make(blob):
    """-> (new blob, info string). Asserts every assumption."""
    w = words(blob)
    f32 = f32_id(w)
    one = const_f32_bits(w, f32bits(1.0))
    zero = const_f32_bits(w, f32bits(0.0))
    ins = list(insns(w))
    drefs = [i for i, op, n in ins if op in DREF]
    assert drefs
    for i in drefs: assert w[i + 1] == f32, 'Dref result is not a float'
    tainted = {w[i + 2] for i in drefs}
    changed = True
    while changed:                                         # everything computed from a Dref result
        changed = False
        for i, op, n in ins:
            if op == OP_STORE:
                if w[i + 2] in tainted and w[i + 1] not in tainted: tainted.add(w[i + 1]); changed = True
            elif op not in SKIP and n >= 3 and w[i + 2] not in tainted and any(x in tainted for x in w[i + 3:i + n]):
                tainted.add(w[i + 2]); changed = True
    edits, zeros = [], 0
    for i in drefs:
        edits.append((i, w[i] >> 16, I(OP_COPY, f32, w[i + 2], one)))
    for i, op, n in ins:
        if op != OP_PHI or w[i + 1] != f32: continue
        vals = w[i + 3:i + n:2]
        if any(v in tainted for v in vals) and zero in vals:
            for k in range(i + 3, i + n, 2):
                if w[k] == zero: w[k] = one; zeros += 1
    fn_has, cur = {}, None                                 # non-inlined modules: ShadowVisCascade returns 0.0 for "every tap blocked"
    for i, op, n in ins:
        if op == 54: cur = i; fn_has[cur] = []
        elif op == 56: cur = None
        elif cur is not None and op in DREF: fn_has[cur].append(i)
        elif cur is not None and op == 254 and w[i + 1] == zero: fn_has[cur].append(-i)
    rets = 0
    for fn, lst in fn_has.items():
        if any(x > 0 for x in lst) and w[fn + 1] == f32:
            for x in lst:
                if x < 0: w[-x + 1] = one; rets += 1
    apply_edits(w, edits)
    return struct.pack('<%dI' % len(w), *w), '%d Dref -> 1.0, %d zero phi input(s) + %d zero return(s) -> 1.0' % (len(drefs), zeros, rets)
