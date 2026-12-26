#!/usr/bin/env python3
"""Builds assets/climb.bin: ONE clip for slot 35 = the 9 moving-jump frames (assets/jump_run.bin, unchanged, frames 0..8) followed by the
parkour / climbing frames, retargeted from the GTA San Andreas ped.ifp (Better Animations pack) onto the Payback 3 skeleton (gta_retarget.py).
Every GTA clip was looked at as stick-figure frames before it was picked (see tools/anim/climb_preview.png):
  CLIMB_jump   crouch, then a leap with both arms reaching up to grab a ledge          -> REACH
  CLIMB_idle   hanging by both arms (loops; scrubbed back and forth by the game code)   -> HANG   (the "climb idle")
  CLIMB_Pull   pulls the body up, legs swing over, chest on the ledge                    -> PULL
  CLIMB_Stand  gets up onto the ledge and stands                                         -> STAND
  CLIMB_jump_B body goes over an obstacle (vault over a fence / low wall)                -> VAULT
The root (pelvis) translation of the GTA clips is dropped: the game's own physics moves the character (scripts/patch_climb.py), the clip only
poses the body. Short blend frames bridge the joins so the clip can be scrubbed through them without a pop.
A clip is scrubbed by phase: the layer phase of the moving-jump hook is frame/8 (see tools/anim/make_gta_jump.py), so frame f of this clip is phase f/8.
Usage: make_climb.py <male.dat(lzma)> <ped.ifp> <jump_run.bin> <out.bin> [preview.png]   (also writes <out>.json next to out.bin with the frame map)"""
import copy, json, os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, animlib as L, gta_retarget as G

STEP = 2   # GTA ticks (1/60 s) per clip frame
SEG = [('reach', 'CLIMB_jump', 0, 37), ('hang', 'CLIMB_idle', 0, 46), ('pull', 'CLIMB_Pull', 0, 68), ('stand', 'CLIMB_Stand', 0, 48), ('vault', 'CLIMB_jump_B', 0, 42)]
CHAIN = ('reach', 'hang', 'pull', 'stand')   # played one after the other: 2 blend frames between them
BRIDGE = 2


def decode(A, blob):
    """Decode a standalone clip blob (u16 frames, u16 fps, data) with the skeleton of A."""
    f, r = struct.unpack('<HH', blob[:4]); B = copy.copy(A); B.d = blob; B.clips = [(0, f, r)]
    p, q, _ = B.clip(0); return p, q


def blend(p0, q0, p1, q1, u):
    p = p0 * (1 - u) + p1 * u
    q = np.array([G.slerp(q0[b], q1[b], u) for b in range(33)])
    return p, q


def frames(A, an, st, sg, name, t0, t1):
    out = []
    ts = list(range(t0, t1, STEP)) + [t1]
    for t in ts:
        p, q = G.retarget_pose(A, an, name, t, sg, st, conj=False)
        p[1] = sg[0][1]                      # no root translation: physics moves the body
        out.append((p, q))
    return out


def build(A, an, run_blob):
    for n in {s[1] for s in SEG} | {'IDLE_stance'}:
        assert n in an, '%s missing in ped.ifp' % n
        for b in G.GP:                        # bones a clip does not animate keep the stand pose
            if b not in an[n]: an[n][b] = an['IDLE_stance'][b]
    st = G.gta_world(an['IDLE_stance'], 0, False); sg = G.game_stand(A)
    rp, rq = decode(A, run_blob)
    assert rp.shape[0] == 9, 'jump_run.bin must have 9 frames'
    P = [rp[i] for i in range(9)]; Q = [rq[i] for i in range(9)]
    fmap = {'run_jump': [0, 8]}; seg = {}
    for key, name, t0, t1 in SEG:
        seg[key] = frames(A, an, st, sg, name, t0, t1)
    def put(key, frs):
        fmap[key] = [len(P), len(P) + len(frs) - 1]
        for p, q in frs: P.append(p); Q.append(q)
    prev = None
    for key in CHAIN + ('vault',):
        frs = seg[key]
        if prev is not None and key in CHAIN:
            for i in range(1, BRIDGE + 1):   # bridge: last pose of the previous segment -> first pose of this one
                p, q = blend(prev[0], prev[1], frs[0][0], frs[0][1], i / (BRIDGE + 1)); P.append(p); Q.append(q)
        put(key, frs); prev = frs[-1]
    fmap['frames'] = len(P)
    return np.array(P), np.array(Q), fmap


if __name__ == '__main__':
    male, ifp, run, out = sys.argv[1:5]
    A = L.Anim(L.unpack(open(male, 'rb').read())); an = G.parse(ifp)
    P, Q, fmap = build(A, an, open(run, 'rb').read())
    data = L.enc_clip(A, P, Q, 30); open(out, 'wb').write(data)
    assert len(data) == 4 + 396 * len(P)
    json.dump(fmap, open(os.path.splitext(out)[0] + '.json', 'w'), indent=1)
    print('climb clip: %d frames (%d bytes) %s' % (len(P), len(data), {k: v for k, v in fmap.items()}))
    if len(sys.argv) > 5:
        from render import sheet
        pick = []
        for key in ('reach', 'hang', 'pull', 'stand', 'vault'):
            a, b = fmap[key]; n = 8
            for i in range(n): f = a + round((b - a) * i / (n - 1)); pick.append((L.fk2(A.parent, P[f], Q[f]), '%s f%d' % (key, f)))
        sheet(A, pick, sys.argv[5], views=('side',), ncol=8, title='climb clip (slot 35, frames 9..)')
