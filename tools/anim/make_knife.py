"""Builds the knife clip (hold pose + slash) for clip 50 and writes the slash (assets/knife_slash.bin, input of make_attacks.py).

Source: the GTA SA "Better Animations" pack, `knife_IDLE` (hold pose, both arms) and `knife_1` (slash) from knife.ifp, with the pack's `IDLE_stance`
(ped.ifp) as the reference stance. BOTH arms come from the pack: the knife hand AND the guard hand (the old clip animated only the right arm with a
hand-made pose, so the left arm just hung dead).

Mirror fix: the old gta_retarget.MAP + FLIP_FWD is a pure reflection (GTA right arm 21-24 landed on the game's LEFT arm, x>0). The knife is held in the
GTA right hand (the arm that thrusts in knife_1: 22-24 move 85-105 deg, 32-34 only 25-55) and in the game's right hand (bone 15, x<0, blade tip = bone 24).
So here the GTA->game change of basis is a proper rotation (180 deg about z: GTA +y forward -> game -y forward, GTA +x right -> game -x right) and
GTA right arm (21,22,23,24) -> game right arm (7,12,13,15), GTA left arm (31,32,33,34) -> game left arm (6,20,21,23).
Skeleton axes (rest pose, checked from the stock clip 44): z up, forward = -y, right = -x.

Only the arms are animated (clavicle, upper arm, forearm, hand); torso, head, pelvis and legs stay on the stock rest pose (copied from the stock slot).
The torso motion of the GTA clip is removed (arm rotations are taken as if the GTA torso stayed in its stance), so nothing twists.

Grip: the GTA knife blade is not along the hand (checked on knife_1: with the blade perpendicular to the forearm and pointing forward at idle the blade
sweeps right -> left across the front = a horizontal slash), but the Payback knife lies along the hand (blade tip = bone 24, 31 units from the hand).
A constant rotation K (about the elbow, applied to forearm and hand before the pack's motion) turns the arm so the Payback blade follows the pack's
blade direction: blade(t) = Dw(t) * K * blade_rest. K is chosen so the idle blade points forward and BLADE_UP deg up.

Game side (libpayback3.so v3.0.4, anim builder 0x124a90, read from the real lib and checked against a P3Probe.bin taken with the knife held):
  held-weapon state [char+0x604] = 0 is the knife. State 0 uses ONE arm-layer clip, clip 50 (0x1261d8); layer weight = 1.0 via scripts/patch_knife.py.
  attack timer [char+0x678] counts up from negative to 0, then stays 0; layer phase = clamp(1 + timer/100, 0, 1), so frame 0 plays at the start of a
  throw and the last frame plays when it ends AND for as long as the knife is just held => the clip starts and ends on the hold pose.

Usage: make_knife.py <male.dat(lzma)> <ped.ifp> <knife.ifp> assets/knife_slash.bin [preview.png]
Container: u8 count, then per clip: u8 slot, u32 byte length, clip bytes (u16 frames, u16 fps, data = animlib.enc_clip format).
"""
import sys, os, struct; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, animlib as L, gta_retarget as G

SLOTS = {50: 'slash'}   # the knife's only arm-layer clip (state 0)
REST_SLOT = 44          # its last frame is the plain rest pose for every bone except the pelvis (bones 1,2)
KEEP = [1, 2, 8, 9, 16, 17, 18, 19, 24, 25, 26]   # copied from the stock slot: root/pelvis, legs, feet, weapon grip
GTA_TORSO = 3           # upper torso: parent of both GTA clavicles (21, 31)
RIGHT = {12: 22, 13: 23, 15: 24}   # game bone -> GTA bone, knife arm (game x<0); clavicles (7, 6) stay on the rest pose: their GTA deltas move the shoulder
LEFT = {20: 32, 21: 33, 23: 34}    # guard arm (game x>0)
ARMS = {**RIGHT, **LEFT}
TWIN = {14: 13, 22: 21}  # twin upper-arm bones get the forearm rotation (as the stock clips do)
KNIFE_CHAIN = tuple(int(x) for x in os.environ.get('P3_KNIFE_K', '13,15').split(',') if x)   # bones the grip correction K applies to (forearm + hand)
HOLD = ('knife_IDLE', 0)
SWING = ('knife_1', range(0, 85, 3))
BLADE_UP = float(os.environ.get('P3_KNIFE_UP', '20'))   # deg, idle blade elevation
FPS = 30
GUARD = float(os.environ.get('P3_KNIFE_GUARD', '0.65'))   # 0..1, how much of the pack's guard-arm rotation (vs the stance) the left arm takes: 1 = exactly the pack (elbow shoulder-high), lower = elbow lower
KNIFE_YAW = float(os.environ.get('P3_KNIFE_YAW', '40'))   # deg, forearm+hand of the knife arm turned about the vertical axis (toward the front)
BLADE_AXIS = 2           # hand-local axis the knife blade lies along (+z), see the header
C = np.diag([-1., -1., 1.])   # GTA world -> game world (proper rotation, 180 deg about z)


def rot_a_to_b(a, b):
    a = a / np.linalg.norm(a); b = b / np.linalg.norm(b)
    v = np.cross(a, b); s = np.linalg.norm(v); c = float(a @ b)
    if s < 1e-9: return np.eye(3)
    k = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + k + k @ k * ((1 - c) / s ** 2)


def build(A, an, slot_pos, slot_q):
    pos_r, q_r = A.clip(REST_SLOT)[:2]
    rest_pos, rest_q = pos_r[-1].copy(), q_r[-1].copy()
    Rr = G.game_world_R(A, rest_q)
    Pr = L.fk2(A.parent, rest_pos, rest_q)
    Rs = G.gta_world(an['IDLE_stance'], 0, False)

    def delta(name, t):
        """game-world rotation change of every arm bone vs the stance, GTA torso motion removed"""
        Rg = G.gta_world(an[name], t, False)
        out = {}
        for b, g in ARMS.items():
            Dw = Rs[GTA_TORSO] @ Rg[GTA_TORSO].T @ Rg[g] @ Rs[g].T
            D = C @ Dw @ C.T
            if b in LEFT and GUARD != 1: D = L.quat_mat(G.slerp(np.array([1., 0, 0, 0]), G.mat2q(D), GUARD))
            out[b] = D
        return out

    # grip correction K: idle blade = forward (-y) and BLADE_UP deg up. The blade is the hand-local +z axis (bone 15; bone 24 is the grip point with identity rotation)
    blade_rest = Rr[15][:, BLADE_AXIS]
    up = np.radians(BLADE_UP); bd0 = np.array([0, -np.cos(up), np.sin(up)])
    d0 = delta(*HOLD)
    yaw = np.radians(KNIFE_YAW); Yw = np.array([[np.cos(yaw), -np.sin(yaw), 0], [np.sin(yaw), np.cos(yaw), 0], [0, 0, 1]])
    K = rot_a_to_b(blade_rest, (Yw @ d0[15]).T @ bd0)

    def pose(name, t):
        D = delta(name, t); Rn = {5: Rr[5], 7: Rr[7], 6: Rr[6]}
        for b in (12, 13, 15, 20, 21, 23):                   # parents before children
            Rn[b] = (Yw if b in KNIFE_CHAIN else np.eye(3)) @ D[b] @ (K if b in KNIFE_CHAIN else np.eye(3)) @ Rr[b]
        q = rest_q.copy()
        for b in Rn:
            if b in (5, 6, 7): continue
            q[b] = G.mat2q((Rn[A.parent[b]].T @ Rn[b]).T)
        for tw, src in TWIN.items(): q[tw] = q[src]
        return q

    h = pose(*HOLD)
    f = [pose(SWING[0], t) for t in SWING[1]]
    bl = lambda a, b: np.array([G.slerp(a[i], b[i], .5) for i in range(33)])
    seq = [h, bl(h, f[0])] + f + [bl(f[-1], h), h]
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
        P, Q = build(A, an, pos[0], q[0])
        data = L.enc_clip(A, P, Q, FPS)
        nf = struct.unpack('<H', data[:2])[0]
        assert len(data) == 4 + 396 * nf and struct.unpack('<H', data[2:4])[0] == FPS
        out += struct.pack('<BI', s, len(data)) + data
        if s == 50: previews = (P, Q)
    open(sys.argv[4], 'wb').write(out)
    print('knife.bin: %d bytes, %d clips' % (len(out), len(SLOTS)))
    if len(sys.argv) > 5:
        import knifeview as V
        P, Q = previews; idx = [0, 2, 5, 8, 11, 14, 17, 20, 23, 26, len(Q) - 1]
        def fk_blade(t):   # joints + the blade drawn along the hand-local blade axis (35 units from the hand)
            J = L.fk2(A.parent, P[t], Q[t]); J[24] = J[15] + 35 * G.game_world_R(A, Q[t])[15][:, BLADE_AXIS]; return J
        V.sheet(A, [(fk_blade(t), 'f%d' % t) for t in idx], sys.argv[5], title='knife hold + slash (blue = knife arm, green = guard arm, red = blade)')
