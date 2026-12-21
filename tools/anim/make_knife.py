#!/usr/bin/env python3
"""Builds the knife clip (hold pose + slash) from the GTA SA "Better Animations" knife.ifp, retargeted onto the Payback 3 skeleton
(same retarget as gta_retarget.py). Written to assets/knife.bin.

Game side (libpayback3.so v3.0.4, anim builder 0x124a90, read from the real lib and checked against a P3Probe.bin taken with the knife held):
  held-weapon state [char+0x604] = 0 is the knife (probe: state 0, ammo [char+0x618] 20; the pistol is state 13). State 0 uses ONE arm-layer clip, clip 50
  (0x1261d8), and the layer weight is the aim ramp [char+0x5de] (0 idle, 40 = full while Shoot is held), so at idle there was no layer at all (the "statue").
  attack timer [char+0x678] counts up from negative to 0, then stays 0 (probe: 100 while held). Layer phase s0 = clamp(1 + timer/100, 0, 1) (0x1261c0),
  so frame 0 plays at the start of a throw, the last frame plays when it ends AND for as long as the knife is just held.
  => the clip starts on the hold pose, slashes, and ends on the hold pose; scripts/patch_knife.py keeps the layer weight at 1.0 for state 0.
Only the upper body is retargeted (spine/head/both arms). Pelvis, legs, feet and the grip bone 24 (weapon attach) are copied from the stock slot.

Usage: make_knife.py <male.dat(lzma)> <ped.ifp> <knife.ifp> <out.bin> [preview.png]
Container: u8 count, then per clip: u8 slot, u32 byte length, clip bytes (u16 frames, u16 fps, data = animlib.enc_clip format).
"""
import sys, os, struct; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, animlib as L, gta_retarget as G

SLOTS = {50: 'slash'}   # the knife's only arm-layer clip (state 0)
REST_SLOT = 44                    # its last frame is the plain rest pose for every bone except the pelvis (bones 1,2)
KEEP = [1, 2, 8, 9, 16, 17, 18, 19, 24, 25, 26]   # copied from the stock slot: root/pelvis, legs, feet, weapon grip
LOCK = {2, 8, 9, 16, 17, 18, 19}                  # MAP entries that must not follow the GTA pose (pelvis + legs)
HOLD = ('knife_IDLE', 0)
SWING = ('knife_1', range(0, 85, 3))
FPS = 30


def build(A, an, slot_pos, slot_q, kind):
    st = G.gta_world(an['IDLE_stance'], 0, False)
    pos_r, q_r = A.clip(REST_SLOT)[:2]
    R = (pos_r[-1].copy(), q_r[-1].copy())
    full = dict(G.MAP)
    G.MAP = {k: v for k, v in full.items() if k not in LOCK}
    try:
        def pose(name, t):
            return G.retarget_pose(A, an, name, t, R, st, conj=False, root_scale=0.0)[1]
        hold = pose(*HOLD)
        if kind == 'hold':
            seq = [hold, hold]
        else:
            seq = [hold, np.array([G.slerp(hold[b], pose('knife_1', 0)[b], .5) for b in range(33)])]
            seq += [pose('knife_1', t) for t in SWING[1]]
            last = seq[-1]
            seq += [np.array([G.slerp(last[b], hold[b], .5) for b in range(33)]), hold]
    finally:
        G.MAP = full
    Q = np.array(seq)
    P = np.repeat(slot_pos[None], len(Q), axis=0)
    for b in KEEP:
        Q[:, b] = slot_q[b]
    return P, Q


if __name__ == '__main__':
    A = L.Anim(L.unpack(open(sys.argv[1], 'rb').read()))
    an = G.parse(sys.argv[3]); an['IDLE_stance'] = G.parse(sys.argv[2])['IDLE_stance']
    out = bytearray([len(SLOTS)]); previews = []
    for s, kind in SLOTS.items():
        pos, q, fps = A.clip(s)
        P, Q = build(A, an, pos[0], q[0], kind)
        data = L.enc_clip(A, P, Q, FPS)
        nf = struct.unpack('<H', data[:2])[0]
        assert len(data) == 4 + 396 * nf and struct.unpack('<H', data[2:4])[0] == FPS
        out += struct.pack('<BI', s, len(data)) + data
        if s == 50: previews = (P, Q)
    open(sys.argv[4], 'wb').write(out)
    print('knife.bin: %d bytes, %d clips' % (len(out), len(SLOTS)))
    if len(sys.argv) > 5:
        from render import sheet
        P, Q = previews; idx = list(range(0, len(Q), max(1, len(Q) // 14)))
        if idx[-1] != len(Q) - 1: idx.append(len(Q) - 1)
        sheet(A, [(L.fk2(A.parent, P[t], Q[t]), 'f%d' % t) for t in idx], sys.argv[5], views=('side', 'front'), ncol=8, title='knife hold + slash')
