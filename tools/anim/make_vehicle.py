#!/usr/bin/env python3
"""Vehicle enter / exit clips for the Payback 3 character, retargeted from the GTA V (Franklin) ped.ifp car clips.

Clips (all 30 fps, root-relative to the SEAT origin = where the game attaches the ped, see below):
  ENTER_L / ENTER_R : CAR_open -> CAR_getin -> CAR_closedoor   (door on the ped's left / right side)
  EXIT_L  / EXIT_R  : CAR_getout -> CAR_close
Root motion is baked into the root bone (bone 1): at the LAST frame of ENTER (first frame of EXIT) the root offset is the seat pose of the stock
car-seat clip 10, so the game can attach the ped to the seat first and play the clip while the body walks in. The first frame of ENTER (last of
EXIT) is the standing pose at the door; its root offset is reported as START / END in the json so the game side can place the ped.
Frames: the standing skeleton faces -y, but the stock seat clips (10-28) face +y (bone 0 carries a 180 deg yaw), so the retargeted motion is yawed 180 deg about z
at bone 0 and GTA axes are used as they are (vehicle frame: forward +y, right +x, door of ENTER_L on -x).

Usage: make_vehicle.py <male.dat(lzma)> <franklin ped.ifp> <out dir> [preview dir]
"""
import sys, os, json, struct
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, animlib as L, gta_retarget as G

FPS = 30
ROOT_SCALE = float(os.environ.get('P3_VEH_SCALE', '0.9'))     # game ped is ~149 head height, GTA CJ ~1.65 m -> 0.9 cm per cm
SPEED = float(os.environ.get('P3_VEH_SPEED', '1.3'))          # playback speed vs the GTA clip (shorter = less frustrating)
SEAT_CLIP = 10                                                 # stock seated car pose
C = np.array([1., 1., 1.])                                     # vehicle frame (seat clips face +y, x right): GTA axes are used as they are
SMOOTH = float(os.environ.get('P3_VEH_SMOOTH', '2.5'))         # frames, gaussian sigma on the root path (start/end stay pinned)
BLEND = 9                                                      # frames of rotation blend at the seat end

SEQ = {   # name: [(gta clip, t0 tick, t1 tick or None=end)]
    'ENTER_L': [('CAR_open_LHS', 0, None), ('CAR_getin_LHS', 0, None), ('CAR_closedoor_LHS', 0, None)],
    'ENTER_R': [('CAR_open_RHS', 0, None), ('CAR_getin_RHS', 0, None), ('CAR_closedoor_RHS', 0, None)],
    'EXIT_L': [('CAR_getout_LHS', 0, None), ('CAR_close_LHS', 0, None)],
    'EXIT_R': [('CAR_getout_RHS', 0, None), ('CAR_close_RHS', 0, None)],
}


def clip_len(an, n):
    return max(fr[-1][0] for fr in an[n].values())


def root_tr(an, n, tt):
    """GTA root translation (m) of clip n at tick tt (bone 0); zero if the clip has none"""
    t = G.sample(an[n][0], tt, 2) if 0 in an[n] else None
    return np.zeros(3) if t is None else t


def build(A, an, name, speed=SPEED, flat=True):
    st = G.gta_world(an['IDLE_stance'], 0, False); sg = G.game_stand(A)
    spos, sq = sg
    P, Q, R = [], [], []      # game pos, quats, root offset (GTA m, chained)
    carry = np.zeros(3)       # makes the root translation continuous between segments
    prev_end = None
    for cn, t0, t1 in SEQ[name]:
        T = clip_len(an, cn) if t1 is None else t1
        n = max(2, int(round((T - t0) / (60.0 / FPS) / speed)) + 1)
        seg_tr0 = root_tr(an, cn, t0)
        if prev_end is not None: carry = prev_end - seg_tr0
        for k in range(n):
            tt = t0 + (T - t0) * k / (n - 1)
            if P and k == 0: continue           # segment joints share a frame
            p, q = G.retarget_pose(A, an, cn, tt, sg, st, conj=False, root_scale=ROOT_SCALE)
            P.append(p); Q.append(q); R.append(root_tr(an, cn, tt) + carry)
        prev_end = R[-1].copy()
    P, Q, R = np.array(P), np.array(Q), np.array(R)
    Rz = np.diag([-1., -1., 1.])
    for t in range(len(Q)):
        Q[t][0] = G.mat2q((Rz @ L.quat_mat(Q[t][0]).T).T)
    sp0, sqs0, _ = A.clip(SEAT_CLIP)   # the 16 frames are steering poses; the builder plays frame (steer + 0.5) * 15, so straight ahead = frame 7.5
    sp = [(sp0[7] + sp0[8]) / 2]
    sqs = [np.array([G.slerp(sqs0[7][b], sqs0[8][b], 0.5) for b in range(33)])]
    seat_q = sqs[0]
    # rotation blend into / out of the stock seat pose so the hand-over to clip 10 does not snap
    for k in range(BLEND):
        w = (k + 1) / (BLEND + 1)
        if name.startswith('ENTER'):
            i = len(Q) - BLEND + k
            for b in range(33): Q[i, b] = G.slerp(Q[i, b], seat_q[b], w)
        else:
            i = BLEND - 1 - k
            for b in range(33): Q[i, b] = G.slerp(Q[i, b], seat_q[b], w)
    # root motion -> game cm. The skeleton's height comes from the bone rotations (bone 2's local offset is tiny), so the shift is computed in WORLD space:
    # the world pelvis of every frame is moved to  seat pelvis (stock clip 10) + (GTA root motion relative to the seat end), then converted back into bone 1's local frame.
    Wseat = L.fk2(A.parent, sp[0], sqs[0])[2]
    ref = R[-1] if name.startswith('ENTER') else R[0]
    rel = (R - ref) * C * 100.0 * ROOT_SCALE
    if SMOOTH > 0 and len(rel) > 4:
        k = np.arange(-int(3 * SMOOTH), int(3 * SMOOTH) + 1); g = np.exp(-k ** 2 / (2 * SMOOTH ** 2)); g /= g.sum()
        pad = len(g) // 2; rs = np.empty_like(rel)
        for a in range(3):
            x = np.concatenate([np.full(pad, rel[0, a]), rel[:, a], np.full(pad, rel[-1, a])])
            rs[:, a] = np.convolve(x, g, mode='valid')
        u = np.linspace(0, 1, len(rel))[:, None]
        rel = rs + (rel[0] - rs[0]) * (1 - u) + (rel[-1] - rs[-1]) * u
    # progress profile of the horizontal path (1 = at the door ... 0 = in the seat for ENTER; 0 ... 1 for EXIT); the game moves the whole character from the real
    # door to the seat along this profile (patch_vehicle_anim.py), so the clip itself keeps only the vertical root motion when flat=True
    hxy = np.linalg.norm(rel[:, :2], axis=1)
    prof = hxy / max(hxy[0 if name.startswith('ENTER') else -1], 1e-6)
    if flat:
        rel[:, 0] = 0; rel[:, 1] = 0
    for t in range(len(P)):
        P[t][1] = spos[1]
        W = L.fk2(A.parent, P[t], Q[t])[2]
        Rw0 = L.quat_mat(Q[t][0]).T
        P[t][1] = spos[1] + Rw0.T @ (Wseat + rel[t] - W)
    if name.startswith('ENTER'):
        for b in range(33): Q[-1, b] = seat_q[b]
        P[-1] = sp[0].copy()
    else:
        for b in range(33): Q[0, b] = seat_q[b]
        P[0] = sp[0].copy()
    return P, Q, prof


if __name__ == '__main__':
    A = L.Anim(L.unpack(open(sys.argv[1], 'rb').read())); an = G.parse(sys.argv[2])
    out = sys.argv[3]; os.makedirs(out, exist_ok=True)
    info = {}
    for name in SEQ:
        P, Q, prof = build(A, an, name)
        data = L.enc_clip(A, P, Q, FPS)
        nf = struct.unpack('<H', data[:2])[0]
        assert len(data) == 4 + 396 * nf
        open(os.path.join(out, name + '.bin'), 'wb').write(data)
        s = P[0][1] if name.startswith('ENTER') else P[-1][1]
        info[name] = {'frames': nf, 'fps': FPS, 'seconds': round(nf / FPS, 2), 'door_root_offset_cm': [round(float(x), 1) for x in s]}
        print(name, nf, 'frames', round(nf / FPS, 2), 's', 'door offset', info[name]['door_root_offset_cm'])
        if len(sys.argv) > 4:
            os.makedirs(sys.argv[4], exist_ok=True)
            import vehview as V
            P2, Q2, _ = build(A, an, name, flat=False)     # previews show the real path
            V.sheet(A, P2, Q2, os.path.join(sys.argv[4], name + '.png'), name)
    # extended car-seat clip (slot 10): the 16 stock steering frames first (the builder plays frame (steer + 0.5) * 15 of them, so normal driving is unchanged),
    # then ENTER_L, ENTER_R, EXIT_L, EXIT_R. scripts/patch_vehicle_anim.py picks the segment by time.
    sp, sq, _ = A.clip(SEAT_CLIP)
    EP, EQ = [sp], [sq]; seg = {}; at = len(sp)
    for name in ('ENTER_L', 'ENTER_R', 'EXIT_L', 'EXIT_R'):
        P, Q, prof = build(A, an, name); EP.append(P); EQ.append(Q); seg[name] = {'base': at, 'count': len(P), 'profile_u8': [int(round(float(np.clip(x, 0, 1)) * 255)) for x in prof]}; at += len(P)
    EP, EQ = np.concatenate(EP), np.concatenate(EQ)
    ext = L.enc_clip(A, EP, EQ, FPS)
    assert len(ext) == 4 + 396 * at
    open(os.path.join(out, 'car_seat_ext.bin'), 'wb').write(ext)
    info['segments'] = seg; info['total_frames'] = at
    print('car_seat_ext.bin: %d frames, segments %s' % (at, seg))
    json.dump(info, open(os.path.join(out, 'vehicle_clips.json'), 'w'), indent=1)
