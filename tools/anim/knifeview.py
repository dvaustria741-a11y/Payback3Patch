import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt, animlib as L
BODY=[(0,1),(1,2),(2,3),(3,4),(4,5),(5,6),(5,7),(5,10),(10,11),(7,12),(12,13),(13,15),(6,20),(20,21),(21,23),(2,8),(2,9),(9,16),(16,18),(8,17),(17,19),(18,25),(19,26)]
def cam(p,th):
    t=np.radians(th); x=p[0]*np.cos(t)-p[1]*np.sin(t); y=p[0]*np.sin(t)+p[1]*np.cos(t); pi=np.radians(15)
    return (-x, p[2]*np.cos(pi)-y*np.sin(pi))
def draw(ax,P,view):
    # view: back (camera behind, looking along -y... character forward=-y so camera at +y looking toward -y; screen x = -world x?) 
    if view=='back': ix=(0,2); sx=-1   # viewer behind char: char's right (-x) appears on screen right
    elif view=='side': ix=(1,2); sx=-1  # forward(-y) to screen right
    else: ix=(0,1); sx=-1   # top: forward up
    def pt(b): 
        if view=='cam': return cam(P[b],35)
        if view=='cam2': return cam(P[b],-35)
        p=P[b]; 
        if view=='top': return (-p[0],-p[1])
        return (sx*p[ix[0]],p[ix[1]])
    for a,b in BODY:
        c='b' if (a in(7,12,13,15) or b in (12,13,15)) and b not in (6,) else ('g' if b in (20,21,23) else 'k')
        ax.plot([pt(a)[0],pt(b)[0]],[pt(a)[1],pt(b)[1]],color=c,lw=2)
    ax.plot([pt(15)[0],pt(24)[0]],[pt(15)[1],pt(24)[1]],color='r',lw=3)
    if view!='top': ax.set_xlim(-60,60); ax.set_ylim(30,165)
    else: ax.set_xlim(-60,60); ax.set_ylim(-60,60)
    ax.set_aspect('equal'); ax.axis('off')
def sheet(A,frames,path,views=('cam','cam2','side','top'),title=''):
    n=len(frames); fig,axs=plt.subplots(len(views),n,figsize=(2.4*n,2.4*len(views)),squeeze=False)
    for k,(P,name) in enumerate(frames):
        for vi,v in enumerate(views): draw(axs[vi][k],P,v); 
        axs[0][k].set_title(name,fontsize=8)
    for vi,v in enumerate(views): axs[vi][0].text(-58,45,v,fontsize=8)
    fig.suptitle(title); plt.tight_layout(); plt.savefig(path,dpi=80); plt.close()
