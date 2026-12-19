import struct, lzma, math
import numpy as np
S=0x383507c7; SC=struct.unpack('<f',struct.pack('<I',S))[0]
HDR=668
def unpack(raw): return lzma.LZMADecompressor(format=lzma.FORMAT_ALONE).decompress(raw)
def dec_quat(a,b,c):
    def s15(v): v&=0x7fff; return v-0x8000 if v&0x4000 else v
    idx=((c>>14)&2)|(b>>15)
    v=[s15(a)*SC,s15(b)*SC,s15(c)*SC]
    q=[0.0]*4; ks=[k for k in range(4) if k!=idx]
    for k,x in zip(ks,v): q[k]=x
    q[idx]=math.sqrt(max(0.0,min(1.0,1-sum(x*x for x in v))))
    return q  # (w,x,y,z)
def enc_quat(q):
    q=np.array(q,float); q/=np.linalg.norm(q)
    idx=int(np.argmax(np.abs(q)))
    if q[idx]<0: q=-q
    ks=[k for k in range(4) if k!=idx]
    v=[int(round(max(-16383,min(16383,q[k]/SC)))) for k in ks]
    a,b,c=[x&0x7fff for x in v]
    b|=(idx&1)<<15; c|=(idx&2)<<14
    return a,b,c
class Anim:
    def __init__(s,data):
        s.d=data
        ver,s.nclips,s.scale,s.nb=struct.unpack('<HHfH',data[:10]); assert (ver,s.nclips,s.nb)==(0,59,33)
        s.parent=[-1]+list(struct.unpack('<32H',data[10:74]))
        s.bind_off=np.array(struct.unpack('<99h',data[74:272])).reshape(33,3)/s.scale
        s.v2=np.array(struct.unpack('<99h',data[272:470])).reshape(33,3)/s.scale
        s.bind_q=np.array([dec_quat(*struct.unpack('<3H',data[470+6*i:476+6*i])) for i in range(33)])
        off=HDR; s.clips=[]
        for c in range(59):
            f,r=struct.unpack('<HH',data[off:off+4]); sz=4+(396*f if f else 0)
            s.clips.append((off,f,r)); off+=sz
        assert off==len(data)
    def clip(s,i):
        """returns pos[f,b,3] cm (local translation), quat[f,b,4] (w,x,y,z)"""
        off,f,r=s.clips[i]; p=off+4
        if f==0: return None,None,r
        pos=np.zeros((f,33,3)); d=s.d
        for b in range(33):
            for k in range(3):
                acc=0
                for t in range(f):
                    acc=(acc+struct.unpack('<H',d[p:p+2])[0])&0xffff; p+=2
                    pos[t,b,k]=(acc-65536 if acc>=32768 else acc)/s.scale
        pos+=s.bind_off[None]
        q=np.zeros((f,33,4)); px=py=pz=0
        for b in range(33):
            for t in range(f):
                a,bb,c=struct.unpack('<3H',d[p:p+6]); p+=6
                px^=a; py^=bb; pz^=c
                q[t,b]=dec_quat(px,py,pz)
        return pos,q,r
def quat_mat(q):
    w,x,y,z=q
    return np.array([[1-2*(y*y+z*z),2*(x*y-w*z),2*(x*z+w*y)],
                     [2*(x*y+w*z),1-2*(x*x+z*z),2*(y*z-w*x)],
                     [2*(x*z-w*y),2*(y*z+w*x),1-2*(x*x+y*y)]])
def fk(parent,pos,q):
    """pos[b,3], q[b,4] -> world positions[b,3]"""
    Rw=[None]*33; Pw=np.zeros((33,3))
    for b in range(33):
        R=quat_mat(q[b]); p=parent[b]
        if p<0: Rw[b]=R; Pw[b]=pos[b]
        else: Rw[b]=Rw[p]@R; Pw[b]=Pw[p]+Rw[p]@pos[b]
    return Pw

def fk2(parent,pos,q):
    """verified convention: R = quat_mat(q).T, world R = Rparent @ R, offsets rotated by parent world R"""
    Rw=[None]*33; Pw=np.zeros((33,3))
    for b in range(33):
        R=quat_mat(q[b]).T; p=parent[b]
        if p<0: Rw[b]=R; Pw[b]=pos[b]
        else: Rw[b]=Rw[p]@R; Pw[b]=Pw[p]+Rw[p]@pos[b]
    return Pw

def enc_clip(A,pos,q,fps):
    """inverse of Anim.clip: pos[f,33,3] cm (absolute local), q[f,33,4] -> bytes (u16 frames,u16 fps + data)"""
    f=pos.shape[0]; out=bytearray(struct.pack('<HH',f,fps))
    rel=pos-A.bind_off[None]
    for b in range(33):
        for k in range(3):
            prev=0
            for t in range(f):
                v=int(round(rel[t,b,k]*A.scale)); v=max(-32768,min(32767,v))
                out+=struct.pack('<H',(v-prev)&0xffff); prev=v
    px=py=pz=0   # decoder keeps the xor state across bones
    for b in range(33):
        for t in range(f):
            a,bb,c=enc_quat(q[t,b])
            out+=struct.pack('<3H',a^px,bb^py,c^pz); px,py,pz=a,bb,c
    return bytes(out)
