import sys; sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.abspath(__file__)))
import numpy as np, matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
from animlib import *
def draw(ax,A,P,view,label=False,color='k',alpha=1):
    ix={'side':(1,2),'front':(0,2),'top':(0,1)}[view]
    for b in range(33):
        p=A.parent[b]
        if p>=0: ax.plot([P[p,ix[0]],P[b,ix[0]]],[P[p,ix[1]],P[b,ix[1]]],color=color,lw=1.6,alpha=alpha)
    ax.scatter(P[:,ix[0]],P[:,ix[1]],s=6,c=color,alpha=alpha)
    if label:
        for b in range(33): ax.text(P[b,ix[0]],P[b,ix[1]],str(b),fontsize=7,color='r')
def sheet(A,frames,path,views=('side','front'),ncol=8,lim=110,label=False,title=''):
    n=len(frames); rows=len(views)*((n+ncol-1)//ncol)
    fig,axs=plt.subplots(rows,ncol,figsize=(2.2*ncol,2.6*rows),squeeze=False)
    for a in axs.flat: a.axis('off')
    for k,(P,name) in enumerate(frames):
        for vi,v in enumerate(views):
            r=(k//ncol)*len(views)+vi; c=k%ncol; ax=axs[r][c]
            draw(ax,A,P,v,label); ax.set_xlim(-lim,lim); ax.set_ylim(-5,2*lim-10) if False else ax.set_ylim(-10,200)
            ax.set_aspect('equal'); ax.axhline(0,color='g',lw=.5)
            ax.set_title(('%s %s'%(name,v)) if vi==0 else v,fontsize=6)
    fig.suptitle(title); plt.tight_layout(); plt.savefig(path,dpi=70); plt.close()
