import os,sys,struct,json,importlib
os.environ.pop('P3_VCODE',None)
sys.path.insert(0,'/home/claude/payback3patch/scripts'); sys.path.insert(0,'/home/claude/payback3patch/tools/port')
import numpy as np, align as AL, vamap
d5=open('lib305.so','rb').read(); d6=open('lib306.so','rb').read()
vm=vamap.VaMap('lib305.so','lib306.so')
def w(d,a): return struct.unpack_from('<I',d,a)[0]
def tgt(wd,a):
    if wd>>26 in (0x25,5): o=wd&0x3ffffff; o-=(1<<26) if o>>25 else 0; return a+o*4
    if wd&0x9f000000==0x90000000:
        imm=((wd>>29)&3)|(((wd>>5)&0x7ffff)<<2); imm-=(1<<21) if imm>>20 else 0; return ((a>>12)+imm)<<12
    return None
res={}
for name in sys.argv[1:]:
    m=importlib.import_module('patch_'+name)
    G=getattr(m,'GUARDS',None)
    if G is None: print(name,'no GUARDS'); continue
    out={}
    for a,v in G.items():
        if w(d5,a)!=v: print(name,hex(a),'305 stock word %08x != guard %08x (patched earlier?)'%(w(d5,a),v)); continue
        n,how=vm.map(a)
        if n is None or how!='code': print(name,hex(a),'unmapped',how); continue
        nv=w(d6,n)
        t5,t6=tgt(v,a),tgt(nv,n)
        if t5 is not None:
            mt,h=vm.map(t5)
            ok = (mt==t6) or (v&0x9f000000==0x90000000 and mt is not None and (mt>>12)<<12==t6)
            if not ok: print(name,hex(a),'target mismatch',hex(t5),'->',hex(mt) if mt else None,'but lib has',hex(t6),h)
        out[hex(n)]=nv
    res[name]=out; print(name,len(out),'/',len(G),'guards mapped')
json.dump(res,open('guards306.json','w'),indent=0)
