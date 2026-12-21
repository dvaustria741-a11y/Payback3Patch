<<<<<<< Updated upstream
#!/usr/bin/env python3
"""Builds the knife clip (hold pose + slash) from the GTA SA "Better Animations" knife.ifp, retargeted onto the Payback 3 skeleton
(same retarget as gta_retarget.py). Written to assets/knife.bin.

=======
"""Builds the knife clip (hold pose + slash) for clip 50 and writes assets/knife.bin.

The slash MOTION comes from the GTA SA "Better Animations" knife.ifp (`knife_1`, retargeted like gta_retarget.py); the hold pose is built here.
A straight retarget of the GTA stance put the forearm vertical, so the Payback knife (it lies along the hand, blade tip = bone 24, 31 units from
the hand) ended up across the head and the whole torso twisted. So only the RIGHT ARM (bones 12, 13, 15) is animated, the rest of the body stays on the
stock rest pose, and the arm is: upper arm U deg forward, elbow bent E deg, a little out (AB deg) = low ready stance, blade pointing forward and up.
The pack's motion is added on top as the torso-relative rotation change of each arm bone between `knife_IDLE` and `knife_1` at time t.
Axes of the skeleton (rest pose): z up, x sideways (right arm on -x), forward = -y.

>>>>>>> Stashed changes
Game side (libpayback3.so v3.0.4, anim builder 0x124a90, read from the real lib and checked against a P3Probe.bin taken with the knife held):
  held-weapon state [char+0x604] = 0 is the knife (probe: state 0, ammo [char+0x618] 20; the pistol is state 13). State 0 uses ONE arm-layer clip, clip 50
  (0x1261d8), and the layer weight is the aim ramp [char+0x5de] (0 idle, 40 = full while Shoot is held), so at idle there was no layer at all (the "statue").
  attack timer [char+0x678] counts up from negative to 0, then stays 0 (probe: 100 while held). Layer phase s0 = clamp(1 + timer/100, 0, 1) (0x1261c0),
  so frame 0 plays at the start of a throw, the last frame plays when it ends AND for as long as the knife is just held.
  => the clip starts on the hold pose, slashes, and ends on the hold pose; scripts/patch_knife.py keeps the layer weight at 1.0 for state 0.
<<<<<<< Updated upstream
Only the upper body is retargeted (spine/head/both arms). Pelvis, legs, feet and the grip bone 24 (weapon attach) are copied from the stock slot.
=======
Pelvis, legs, feet and the grip bone 24 (weapon attach) are copied from the stock slot.
>>>>>>> Stashed changes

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
ARM = (12, 13, 15)                 # right upper arm, forearm, hand
U, E, AB = 12, 60, 8               # hold pose: upper arm forward, elbow bend, arm out (degrees)
SWING = ('knife_1', range(0, 85, 3))
FPS = 30


def rx(d): a = np.radians(d); c, s = np.cos(a), np.sin(a); return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])
def rz(d): a = np.radians(d); c, s = np.cos(a), np.sin(a); return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


def build(A, an, slot_pos, slot_q, kind):
    st = G.gta_world(an['IDLE_stance'], 0, False)
    pos_r, q_r = A.clip(REST_SLOT)[:2]
    R = (pos_r[-1].copy(), q_r[-1].copy())
    Rr = G.game_world_R(A, R[1])                      # rest pose world rotations
    full = dict(G.MAP)
    G.MAP = {k: v for k, v in full.items() if k not in LOCK}
    try:
        def pack(name, t):
            return G.game_world_R(A, G.retarget_pose(A, an, name, t, R, st, conj=False, root_scale=0.0)[1])
        idle = pack(*HOLD)
        rel0 = {b: idle[5].T @ idle[b] for b in ARM}          # arm rotation in the torso frame, GTA idle stance
        hold = {12: rz(-AB) @ rx(-U) @ Rr[12], 13: rz(-AB) @ rx(-(U + E)) @ Rr[13], 15: rz(-AB) @ rx(-(U + E)) @ Rr[15]}

        def frame(Rk):
            Rn = {}
            for b in ARM:
                D = (Rk[5].T @ Rk[b]) @ rel0[b].T                # change since the idle stance, in the torso frame
                Rn[b] = (Rr[5] @ D @ Rr[5].T) @ hold[b]
            return Rn

        def to_q(Rn):
            q = R[1].copy()
            q[12] = G.mat2q((Rr[7].T @ Rn[12]).T); q[13] = G.mat2q((Rn[12].T @ Rn[13]).T); q[14] = q[13]; q[15] = G.mat2q((Rn[13].T @ Rn[15]).T)
            return q
        h = to_q(hold)
        if kind == 'hold':
            seq = [h, h]
        else:
            f = [to_q(frame(pack('knife_1', t))) for t in SWING[1]]
            bl = lambda a, b: np.array([G.slerp(a[i], b[i], .5) for i in range(33)])
            seq = [h, bl(h, f[0])] + f + [bl(f[-1], h), h]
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
