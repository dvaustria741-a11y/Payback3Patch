import sys; sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from render import *
from animlib import fk2
A=Anim(open('/tmp/dec_maleBase','rb').read())
def cat(ids,path,nf=8):
    import matplotlib.pyplot as plt
    rows=len(ids); fig,axs=plt.subplots(rows,nf,figsize=(1.9*nf,2.3*rows),squeeze=False)
    for a in axs.flat: a.axis('off')
    for r,i in enumerate(ids):
        pos,q,fps=A.clip(i)
        if pos is None: continue
        F=pos.shape[0]; ts=np.linspace(0,F-1,nf).round().astype(int)
        for c,t in enumerate(ts):
            P=fk2(A.parent,pos[t],q[t]); ax=axs[r][c]
            P=P.copy(); 
            draw(ax,A,P,'side'); ax.set_xlim(-120,120); ax.set_ylim(-10,230); ax.set_aspect('equal'); ax.axhline(0,color='g',lw=.5)
            ax.set_title('clip %d f%d/%d'%(i,t,F),fontsize=6)
    plt.tight_layout(); plt.savefig(path,dpi=60); plt.close()
if __name__=='__main__':
    ids=[int(x) for x in sys.argv[2].split(',')]; cat(ids,sys.argv[1])
