"""Preview sheet for the vehicle enter/exit clips: stick figure in three views (top, front, side) with a rough car drawn around the seat origin.
Seat origin = (0,0,0). Rough car (cm, game units; vehicle frame, forward = +y = up in the top view): floor z=-65, roof z=+90, door plane |x|=40 on the door side, car interior x in [-95, 40], seat y in [-60, 40].
Only a plausibility check (clipping through roof / door frame, feet on the floor); not the real vehicle geometry."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
import animlib as L

FLOOR, ROOF, DOOR_X, X0 = -65, 90, 40, 95


def car(ax, view, mirror):
    s = 1 if mirror else -1   # door side: ENTER_L = -x (left of the car), _R = +x
    if view == 'front':      # x (right in game = -x), z
        ax.plot([-s * X0, s * DOOR_X], [FLOOR, FLOOR], 'b-', lw=1); ax.plot([s * DOOR_X, s * DOOR_X], [FLOOR, ROOF], 'b--', lw=1)
        ax.plot([-s * X0, -s * X0], [FLOOR, ROOF], 'b-', lw=1); ax.plot([-s * X0, s * DOOR_X], [ROOF, ROOF], 'b-', lw=1)
    elif view == 'top':      # x, y
        ax.add_patch(plt.Rectangle((min(-s * X0, s * DOOR_X), -60), abs(X0 + DOOR_X), 100, fill=False, ec='b', lw=1))
        ax.plot([s * DOOR_X, s * DOOR_X], [-60, 40], 'b--', lw=1)
    else:                    # side y, z
        ax.plot([-60, 40], [FLOOR, FLOOR], 'b-', lw=1); ax.plot([-60, 40], [ROOF, ROOF], 'b-', lw=1)
        ax.plot([40, 40], [FLOOR, ROOF], 'b-', lw=1); ax.plot([-60, -60], [FLOOR, ROOF], 'b-', lw=1)


def sheet(A, P, Q, path, title, n=9, mirror=None):
    nf = len(P); idx = np.linspace(0, nf - 1, n).round().astype(int)
    if mirror is None: mirror = title.endswith('_R')
    views = ('top', 'front', 'side')
    fig, axs = plt.subplots(len(views), n, figsize=(2.3 * n, 2.7 * len(views)), squeeze=False)
    for c, t in enumerate(idx):
        W = L.fk2(A.parent, P[t], Q[t])
        for r, v in enumerate(views):
            ax = axs[r][c]; ix = {'top': (0, 1), 'front': (0, 2), 'side': (1, 2)}[v]
            for b in range(33):
                p = A.parent[b]
                if p >= 0 and b != 1:
                    col = 'k'
                    if b in (6, 20, 21, 23): col = 'tab:green'
                    if b in (7, 12, 13, 15): col = 'tab:red'
                    ax.plot([W[p, ix[0]], W[b, ix[0]]], [W[p, ix[1]], W[b, ix[1]]], color=col, lw=1.6)
            car(ax, v, mirror)
            ax.set_xlim(-130, 130) if v != 'side' else ax.set_xlim(-130, 130)
            ax.set_ylim(-80, 120) if v != 'top' else ax.set_ylim(-110, 110)
            ax.set_aspect('equal'); ax.set_xticks([]); ax.set_yticks([])
            ax.set_title('%s f%d/%d %s' % (title, t, nf, v), fontsize=6)
    plt.tight_layout(); plt.savefig(path, dpi=75); plt.close()
