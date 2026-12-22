#!/usr/bin/env python3
"""Builds assets/knife.bin: clip 50 = 4 knife attacks of 30 frames each (slash, backhand, stab, overhead).
scripts/patch_knife.py plays one segment per attack.
Segment 0 is the pack slash (assets/knife_slash.bin, from make_knife.py); 1-3 are posed here on the stock rest skeleton.
Moves 1-3 use the whole upper body (like the stock knife clip does): spine bones 3/4/5 twist and lean, the head counter-rotates,
both arms keep a bent elbow, and every move has anticipation -> fast strike -> follow-through -> recover.
Usage: make_attacks.py <stock male.dat> assets/knife_slash.bin assets/knife.bin [preview.png]
"""
import os, struct, sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, animlib as L, gta_retarget as G

SEG, FPS = 30, 30
# pose = dict(ru, rf, bl: right upper arm / forearm / blade direction (right, forward, up, in the CHEST frame),
#             lu, lf: left upper arm / forearm, yaw: chest turn in degrees (+ = to the left), lean: chest lean (+ = forward))
def P(ru, rf, bl, lu, lf, yaw=0., lean=0.): return dict(ru=ru, rf=rf, bl=bl, lu=lu, lf=lf, yaw=yaw, lean=lean)
GUARD = P((.2, .15, -1), (0, .8, -.5), (0, 1, .2), (-.3, .1, -.95), (.15, .8, .35))
# each move: list of (frame, pose, ease of the segment that arrives at this key); frame 0 and 29 are the guard
MOVES = {
    'backhand': [   # cross the body to the left, then sweep out to the right with the back of the hand
        (9,  P((-.3, .55, -.55), (-.75, .6, .1), (-.6, .75, .2), (-.35, .05, -.9), (.2, .75, .4), 28, 0), 'io'),
        (13, P((.7, .55, -.35), (.65, .75, .1), (.6, .8, 0), (-.3, -.1, -.9), (.3, .6, .5), -32, 6), 'out'),
        (18, P((.9, .25, -.3), (.9, .3, 0), (.85, .45, -.1), (-.3, -.2, -.9), (.3, .6, .45), -42, 8), 'io'),
    ],
    'stab': [       # hand chambered at the ribs with the chest turned back, then a lunging thrust
        (9,  P((.35, -.05, -.9), (-.15, .95, .25), (0, .9, .45), (-.35, .2, -.8), (.35, .7, .4), -22, -6), 'io'),
        (13, P((.2, .75, -.55), (.05, 1, -.05), (0, 1, 0), (-.3, -.1, -.9), (.45, .5, .5), 22, 16), 'out'),
        (18, P((.2, .85, -.45), (0, 1, -.15), (0, 1, -.15), (-.3, -.1, -.9), (.45, .5, .5), 25, 20), 'io'),
    ],
    'overhead': [   # hand cocked behind the head with the chest leaning back, then a heavier, slower chop down the front
        (11, P((.45, 0, .85), (-.1, -.6, .8), (0, -.35, .93), (-.4, .3, -.5), (.25, .7, .55), -14, -12), 'io'),
        (15, P((.2, .7, .15), (0, .75, -.65), (0, .6, -.8), (-.35, .35, -.4), (.2, .7, .5), 12, 24), 'out2'),
        (21, P((.2, .55, -.45), (0, .7, -.7), (0, .7, -.7), (-.3, .2, -.7), (.2, .7, .45), 14, 26), 'io'),
    ],
}
SPINE = {3: .25, 4: .6, 5: 1.0}   # share of the chest turn/lean taken by each spine bone
HEAD_YAW, HEAD_LEAN = .6, .5      # the head counter-rotates so the character keeps looking ahead

def vec(v):                       # game axes: right = -x, forward = -y, up = +z
    a = np.array([-v[0], -v[1], v[2]], float); return a / np.linalg.norm(a)

def rot(axis, deg):
    k = np.array(axis, float); k /= np.linalg.norm(k); t = np.radians(deg)
    K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    return np.eye(3) + np.sin(t) * K + (1 - np.cos(t)) * K @ K

def chest(yaw, lean):             # world rotation of a chest turn (yaw about up, + = left) and lean (about the right axis, + = forward)
    return rot((0, 0, 1), yaw) @ rot((1, 0, 0), lean)
# sign checks of the conventions above (game axes)
assert (chest(30, 0) @ np.array([0, -1., 0]))[0] > 0.4          # +yaw: forward turns toward the left (+x)
assert (chest(0, 30) @ np.array([0, 0, 1.]))[1] < -0.4          # +lean: up tips toward forward (-y)

def align(a, b):
    a = a / np.linalg.norm(a); b = b / np.linalg.norm(b)
    v = np.cross(a, b); c = float(a @ b); s2 = float(v @ v)
    if s2 < 1e-12: return np.eye(3) if c > 0 else rot(np.cross(a, [0, 0, 1.]) if abs(a[2]) < .9 else np.cross(a, [1., 0, 0]), 180)
    k = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + k + k @ k * ((1 - c) / s2)

def ease(u, mode):
    return {'io': u * u * (3 - 2 * u), 'out': 1 - (1 - u) ** 3, 'in': u * u, 'out2': 1 - (1 - u) ** 2}[mode]

def mix(a, b, u):
    out = {}
    for k in a:
        if k in ('yaw', 'lean'): out[k] = a[k] + (b[k] - a[k]) * u
        else:
            v = np.array(a[k], float) / np.linalg.norm(a[k]) * (1 - u) + np.array(b[k], float) / np.linalg.norm(b[k]) * u
            out[k] = v / np.linalg.norm(v)
    return out

def params_at(keys, f):
    for (fa, pa, _), (fb, pb, mode) in zip(keys, keys[1:]):
        if fa <= f <= fb: return mix(pa, pb, ease((f - fa) / (fb - fa), mode))

def resample(Q, n):
    out = []
    for i in range(n):
        x = i * (len(Q) - 1) / (n - 1); a = int(x); b = min(a + 1, len(Q) - 1)
        out.append(np.array([G.slerp(Q[a][k], Q[b][k], x - a) for k in range(33)]))
    return out

def main(male, slash, out, preview=None):
    A = L.Anim(L.unpack(open(male, 'rb').read()))
    raw = open(slash, 'rb').read()
    n, slot, size = struct.unpack('<BBI', raw[:6]); assert (n, slot, size) == (1, 50, len(raw) - 6)
    nf = struct.unpack('<H', raw[6:8])[0]; d = raw[10:]
    pos = np.zeros((nf, 33, 3)); Q = np.zeros((nf, 33, 4)); p = 0
    for b in range(33):
        for k in range(3):
            acc = 0
            for t in range(nf):
                acc = (acc + struct.unpack_from('<H', d, p)[0]) & 0xffff; p += 2
                pos[t, b, k] = (acc - 65536 if acc >= 32768 else acc) / A.scale
    pos += A.bind_off[None]; x = y = z = 0
    for b in range(33):
        for t in range(nf):
            a, bb, c = struct.unpack_from('<3H', d, p); p += 6; x ^= a; y ^= bb; z ^= c; Q[t, b] = L.dec_quat(x, y, z)
    rpos, rq = A.clip(44)[:2]; rest = rq[-1].copy()
    rest[24:25] = Q[0][24:25]                                   # grip bone as before
    for b in (1, 2, 8, 9, 16, 17, 18, 19, 24, 25, 26): rest[b] = Q[0][b]
    Rr = G.game_world_R(A, rest); J = L.fk2(A.parent, pos[0], rest)
    checks = []

    def pose(pp):
        Dt = chest(pp['yaw'], pp['lean'])
        Rn = {2: Rr[2]}
        for b, fr in SPINE.items(): Rn[b] = chest(pp['yaw'] * fr, pp['lean'] * fr) @ Rr[b]
        for b in (6, 7): Rn[b] = Dt @ Rr[b]                      # shoulders follow the chest
        Dh = rot((0, 0, 1), -pp['yaw'] * HEAD_YAW) @ rot((1, 0, 0), -pp['lean'] * HEAD_LEAN)
        Rn[10] = Dh @ Dt @ Rr[10]
        ru, rf, bl = (Dt @ vec(pp[k]) for k in ('ru', 'rf', 'bl')); lu, lf = (Dt @ vec(pp[k]) for k in ('lu', 'lf'))
        q1 = align(Dt @ (J[13] - J[12]), ru); q2 = align(q1 @ Dt @ (J[15] - J[13]), rf)
        Rn[12] = q1 @ Dt @ Rr[12]; Rn[13] = q2 @ q1 @ Dt @ Rr[13]; h = q2 @ q1 @ Dt @ Rr[15]
        Rn[15] = align(h[:, 2], bl) @ h                         # blade = hand-local +z
        l1 = align(Dt @ (J[21] - J[20]), lu); l2 = align(l1 @ Dt @ (J[23] - J[21]), lf)
        Rn[20] = l1 @ Dt @ Rr[20]; Rn[21] = l2 @ l1 @ Dt @ Rr[21]; Rn[23] = l2 @ l1 @ Dt @ Rr[23]
        q = rest.copy()
        for b in (3, 4, 5, 10, 12, 13, 15, 20, 21, 23): q[b] = G.mat2q((Rn[A.parent[b]].T @ Rn[b]).T)
        q[14] = q[13]; q[22] = q[21]
        checks.append((q, ru, rf, lu, lf, bl))
        return q

    guard = pose(GUARD)
    seq = resample(list(Q), SEG)
    for name, mid in MOVES.items():
        keys = [(0, GUARD, 'io')] + mid + [(SEG - 1, GUARD, 'io')]
        for f in range(SEG): seq.append(pose(params_at(keys, f)))
    Qa = np.array(seq); Pp = np.repeat(pos[0][None], len(Qa), axis=0)
    # verify: forward kinematics of the written quaternions reproduces the intended arm / blade directions
    worst = 0.
    for q, ru, rf, lu, lf, bl in checks:
        Jw = L.fk2(A.parent, pos[0], q); Rw = G.game_world_R(A, q)
        for a, b, tgt in ((12, 13, ru), (13, 15, rf), (20, 21, lu), (21, 23, lf)):
            v = Jw[b] - Jw[a]; worst = max(worst, np.degrees(np.arccos(np.clip(v @ tgt / np.linalg.norm(v), -1, 1))))
        worst = max(worst, np.degrees(np.arccos(np.clip(Rw[15][:, 2] @ bl, -1, 1))))
    print('arm/forearm/blade direction error vs target (FK of the written quaternions): max %.2f deg' % worst)
    assert worst < 1.5, worst
    data = L.enc_clip(A, Pp, Qa, FPS)
    open(out, 'wb').write(struct.pack('<BBI', 1, 50, len(data)) + data)
    print('knife.bin: %d frames' % len(Qa))
    if preview:
        import knifeview as V
        fr = []
        for s, nm in enumerate(['slash'] + list(MOVES)):
            for f in ((8, 14) if s == 0 else (9, 13, 18)):
                t = s * SEG + f; j = L.fk2(A.parent, Pp[t], Qa[t]); j[24] = j[15] + 35 * G.game_world_R(A, Qa[t])[15][:, 2]
                fr.append((j, '%s f%d' % (nm, f)))
        V.sheet(A, fr, preview, views=('cam', 'side', 'top'), title='knife attacks')

if __name__ == '__main__':
    main(*sys.argv[1:])
