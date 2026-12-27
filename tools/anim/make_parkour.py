#!/usr/bin/env python3
"""Builds assets/climb.bin (slot 35): frames 0..8 = the unchanged moving-jump clip (assets/jump_run.bin), then NEW hand-authored parkour segments
(tools/anim/parkour_pose.py, nothing from GTA): reach (leap + grab), hang (loop), pull (muscle-up onto the ledge), stand, vault (plant a hand, swing the legs over).
Also writes assets/climb.json (frame map) and assets/climb_tab.json (per frame: where the hands are relative to the feet, which tools/climb/build.py turns into the path tables of climb.c).
usage: make_parkour.py <male.dat(lzma)> <jump_run.bin> <out.bin> [preview.png]"""
import copy, json, os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, animlib as L
from parkour_pose import Rig, lerp_pose, ease, HANDS

# arm = (upper_pitch, upper_out, fore_pitch, fore_out), leg = (thigh_pitch, thigh_out, shin_pitch, shin_out)
def P(lean=0, bend=0, head=0, Aa=(0, 8, 0, 4), Ba=(0, 8, 0, 4), Al=(0, 3, 0, 0), Bl=(0, 3, 0, 0)):
    return dict(lean=lean, bend=bend, head=head, A_arm=Aa, B_arm=Ba, A_leg=Al, B_leg=Bl)

# each segment: list of (frame count to reach this key from the previous key, pose); the first key is the start pose
SEGMENTS = {
    # leap off the ground with both arms driving up to the ledge, knee up, then the body stretches out under the hands
    'reach': [(0, P(lean=14, Aa=(40, 14, 60, 8), Ba=(-30, 14, 20, 6), Al=(60, 3, 5, 0), Bl=(-25, 3, -50, 0))),
              (3, P(lean=10, Aa=(110, 16, 130, 8), Ba=(80, 16, 110, 8), Al=(85, 3, 20, 0), Bl=(-15, 3, -35, 0))),
              (4, P(lean=0, Aa=(128, 14, 150, 8), Ba=(128, 18, 150, 10), Al=(55, 3, 5, 0), Bl=(-10, 3, -40, 0))),
              (4, P(lean=-4, Aa=(118, 10, 150, 5), Ba=(118, 14, 150, 7), Al=(25, 3, -10, 0), Bl=(-5, 3, -30, 0)))],
    # hanging by both hands: legs dangle and sway (loops back and forth in the code)
    'hang': [(0, P(lean=-4, Aa=(118, 10, 150, 5), Ba=(118, 14, 150, 7), Al=(25, 3, -10, 0), Bl=(-5, 3, -30, 0))),
             (6, P(lean=-6, Aa=(122, 12, 152, 6), Ba=(122, 12, 152, 6), Al=(8, 3, -25, 0), Bl=(14, 3, -22, 0))),
             (6, P(lean=-4, Aa=(118, 14, 150, 7), Ba=(118, 10, 150, 5), Al=(-5, 3, -30, 0), Bl=(24, 3, -8, 0)))],
    # muscle-up: elbows bend and the chest comes up to the ledge, one knee drives up, hands press down, foot on the ledge
    'pull': [(0, P(lean=-4, Aa=(118, 14, 150, 7), Ba=(118, 10, 150, 5), Al=(-5, 3, -30, 0), Bl=(24, 3, -8, 0))),
             (5, P(lean=0, Aa=(118, 32, 152, 12), Ba=(118, 32, 152, 12), Al=(40, 3, -20, 0), Bl=(-10, 3, -35, 0))),
             (6, P(lean=24, Aa=(95, 38, 150, 14), Ba=(95, 38, 150, 14), Al=(105, 3, 45, 0), Bl=(-15, 3, -40, 0))),
             (6, P(lean=38, Aa=(40, 30, 105, 12), Ba=(40, 30, 105, 12), Al=(120, 3, 70, 0), Bl=(-10, 3, -35, 0))),
             (5, P(lean=46, Aa=(-5, 24, 40, 8), Ba=(-5, 24, 40, 8), Al=(122, 3, 82, 0), Bl=(-12, 3, -28, 0)))],
    # foot planted on the ledge: drive up and straighten, arms swing down, ready to run on
    'stand': [(0, P(lean=46, Aa=(-5, 24, 40, 8), Ba=(-5, 24, 40, 8), Al=(122, 3, 82, 0), Bl=(-12, 3, -28, 0))),
              (4, P(lean=40, Aa=(-25, 20, 10, 8), Ba=(-25, 20, 10, 8), Al=(90, 3, 45, 0), Bl=(30, 3, -10, 0))),
              (5, P(lean=26, Aa=(10, 12, 25, 6), Ba=(-30, 12, 0, 6), Al=(50, 3, 0, 0), Bl=(40, 3, 5, 0))),
              (5, P(lean=10, Aa=(25, 10, 35, 6), Ba=(-20, 10, 10, 6), Al=(25, 3, -5, 0), Bl=(5, 3, -10, 0))),
              (4, P(lean=4, Aa=(10, 8, 12, 4), Ba=(-8, 8, 5, 4), Al=(5, 3, 0, 0), Bl=(0, 3, 0, 0)))],
    # speed vault: right hand plants on the obstacle, hips lift, both legs swing over to the A side, land running
    'vault': [(0, P(lean=20, Aa=(70, 6, 85, 3), Ba=(-35, 8, -5, 3), Al=(55, 3, 0, 0), Bl=(-35, 3, -55, 0))),
              (4, P(lean=44, bend=6, head=-18, Aa=(80, 8, 78, 3), Ba=(25, 20, 45, 6), Al=(85, 18, 15, 22), Bl=(35, 8, -30, 6))),
              (4, P(lean=56, bend=18, head=-22, Aa=(62, 10, 42, 3), Ba=(-15, 34, 5, 8), Al=(90, 42, 40, 48), Bl=(82, -22, 38, -12))),
              (4, P(lean=40, bend=12, head=-10, Aa=(35, 10, 10, 3), Ba=(-30, 28, -5, 8), Al=(60, 40, 15, 40), Bl=(75, -18, 25, -8))),
              (4, P(lean=26, bend=4, head=-4, Aa=(-15, 8, 5, 3), Ba=(30, 12, 40, 4), Al=(38, 10, -5, 6), Bl=(8, 6, -20, 0))),
              (4, P(lean=22, Aa=(-35, 8, -5, 3), Ba=(60, 8, 80, 3), Al=(-30, 3, -50, 0), Bl=(55, 3, 5, 0)))],
}


def expand(rig, keys):
    frames = []; cur = keys[0][1]; frames.append(cur)
    for n, pose in keys[1:]:
        for i in range(1, n + 1): frames.append(lerp_pose(cur, pose, ease(i / n)))
        cur = pose
    return frames


def decode(A, blob):
    f, r = struct.unpack('<HH', blob[:4]); B = copy.copy(A); B.d = blob; B.clips = [(0, f, r)]
    p, q, _ = B.clip(0); return p, q


def build(A, run_blob):
    rig = Rig(A, 1, 0)
    rp, rq = decode(A, run_blob); assert rp.shape[0] == 9
    Pp = [rp[i] for i in range(9)]; Qq = [rq[i] for i in range(9)]
    fmap = {'run_jump': [0, 8]}; tab = {}; J = []
    for name in ('reach', 'hang', 'pull', 'stand', 'vault'):
        a = len(Pp)
        for pose in expand(rig, SEGMENTS[name]):
            pos, q, W = rig.solve(pose)
            Pp.append(pos); Qq.append(q); J.append(W)
        fmap[name] = [a, len(Pp) - 1]
    fmap['frames'] = len(Pp)
    # hand anchor per frame: mean of both hands relative to the point under the pelvis, z above the lowest foot
    for f in range(9, len(Pp)):
        W = J[f - 9]; h = (W[HANDS['A']] + W[HANDS['B']]) / 2; pel = W[1]
        tab[f] = dict(fwd=round(float(-(h[1] - pel[1])), 1), up=round(float(h[2]), 1), pelf=round(float(-pel[1] + rig.Pwb[1][1]), 1))
    return np.array(Pp), np.array(Qq), fmap, tab, J


if __name__ == '__main__':
    male, run, out = sys.argv[1:4]
    A = L.Anim(L.unpack(open(male, 'rb').read()))
    Pp, Qq, fmap, tab, J = build(A, open(run, 'rb').read())
    data = L.enc_clip(A, Pp, Qq, 30); open(out, 'wb').write(data); assert len(data) == 4 + 396 * len(Pp)
    json.dump(fmap, open(os.path.splitext(out)[0] + '.json', 'w'), indent=1)
    json.dump(tab, open(os.path.join(os.path.dirname(out), 'climb_tab.json'), 'w'))
    print('parkour clip: %d frames (%d bytes) %s' % (len(Pp), len(data), fmap))
    if len(sys.argv) > 4:
        from render import sheet
        for key in ('reach', 'hang', 'pull', 'stand', 'vault'):
            a, b = fmap[key]; n = min(b - a + 1, 12)
            pick = [(J[f - 9], '%s f%d' % (key, f)) for f in [a + round((b - a) * i / (n - 1)) for i in range(n)]]
            sheet(A, pick, sys.argv[4].replace('.png', '_%s.png' % key), views=('side', 'front'), ncol=6, title=key)
