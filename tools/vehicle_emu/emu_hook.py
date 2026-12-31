import sys; sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from emu_common import *
from capstone import *
def run(elapsed_s, mode=1, clip_id=10, F=213, s8=0.0, geo=True, driver_clip9=False):
    mu,L,code,base,mapz=setup()
    PED=0x20004000; TAB=0x20008000
    mapz(P.BACK,0x1000); mu.mem_write(P.BACK,b'\x1f\x20\x03\xd5'*2)
    freq=24000000
    # find cntvct/cntfrq reads: replace the mrs by movs so the test controls time: x9 = counter now, x15 = freq
    now=10**9
    # patch code: locate 'mrs x9, cntvct_el0' and 'mrs x15, cntfrq_el0'
    md=Cs(CS_ARCH_ARM64,CS_MODE_ARM)
    ks=Ks(KS_ARCH_ARM64,KS_MODE_LITTLE_ENDIAN)
    for i in md.disasm(code[:L['segtab']-base],base):
        if i.mnemonic=='mrs':
            if 'cntvct' in i.op_str: reg=i.op_str.split(',')[0]; enc,_=ks.asm('movz %s, #%d, lsl #16; nop'%(reg,0),0)
            if 'cntvct' in i.op_str:
                # x9 = now (via two instrs not possible); use hook instead
                pass
    # simpler: hook mrs instructions
    mrs_pc={}
    for i in md.disasm(code[:L['segtab']-base],base):
        if i.mnemonic=='mrs': mrs_pc[i.address]=i.op_str
    def hk(uc,addr,size,ud):
        if addr in mrs_pc:
            op=mrs_pc[addr]; rn=int(op.split(',')[0][1:]); val=now if 'cntvct' in op else freq
            uc.reg_write(UC_ARM64_REG_X0+rn,val); uc.reg_write(UC_ARM64_REG_PC,addr+4)
    # unicorn: writing PC in a code hook works if followed by emu_start restart; fall back: emulate by single-stepping with count
    mu.hook_add(UC_HOOK_CODE,hk)
    SP=0x10008000
    # sp layout at hook entry: [sp+0x1e8] = ped
    mu.reg_write(UC_ARM64_REG_SP,SP); mu.mem_write(SP+0x1e8,struct.pack('<Q',PED))
    # table: x22 base, x20 = base + id*0x18, entry [x20+4]=F, [x20+0x10]=frames ptr
    X22=TAB
    x20=X22+clip_id*0x18
    mu.mem_write(x20+4,struct.pack('<I',F if clip_id==10 else 31))
    mu.mem_write(X22+0xf0+4,struct.pack('<I',F)); mu.mem_write(X22+0xf0+0x10,struct.pack('<Q',0xAAAA0000)); mu.mem_write(x20+0x10,struct.pack('<Q',0xBBBB0000))
    for r,v in ((UC_ARM64_REG_X20,x20),(UC_ARM64_REG_X22,X22),(UC_ARM64_REG_X8,(F if clip_id==10 else 31)-1),(UC_ARM64_REG_X10,0xBBBB0000)): mu.reg_write(r,v)
    mu.reg_write(UC_ARM64_REG_X17,0x1234)
    # fp: s8 steer
    mu.reg_write(UC_ARM64_REG_Q8,struct.unpack('<I',struct.pack('<f',s8))[0])
    # state entry for the ped
    idx=((PED^(PED>>6))>>4)&7
    ent=P.STATE+16*idx
    mu.mem_write(ent,struct.pack('<Q',now-int(elapsed_s*freq))); mu.mem_write(ent+8,struct.pack('<I',mode))
    # geo
    for i,v in enumerate((-382.69,139.46,134.2)): wf(mu,PED+0x650+4*i,v)
    g=P.GEO
    if geo:
        mu.mem_write(g,struct.pack('<Q',PED)); wf(mu,g+8,107.5); wf(mu,g+12,338.7)
        for i,v in enumerate((-382.69,139.46,134.2)): wf(mu,g+16+4*i,v)
        mu.mem_write(g+28,struct.pack('<I',1))
    mu.reg_write(UC_ARM64_REG_X17,0x1234)
    try: mu.emu_start(L['hook'],P.BACK)
    except UcError as e: return ('ERR',str(e),hex(mu.reg_read(UC_ARM64_REG_PC)))
    s0=struct.unpack('<f',struct.pack('<I',mu.reg_read(UC_ARM64_REG_Q0)&0xffffffff))[0]
    F1=(F-1)
    frame=s0*F1
    return dict(s0=s0,frame=round(frame,2),px=rf(mu,PED+0x650),py=rf(mu,PED+0x654),x20=hex(mu.reg_read(UC_ARM64_REG_X20)),x10=hex(mu.reg_read(UC_ARM64_REG_X10)),w8=mu.reg_read(UC_ARM64_REG_X8)&0xffffffff,x17=hex(mu.reg_read(UC_ARM64_REG_X17)),sp_ok=mu.reg_read(UC_ARM64_REG_SP)==SP,mode_after=ru32(mu,ent+8),geo_active=ru32(mu,g+28))
if __name__=='__main__':
    for t in (0.0,0.3,0.6,0.7,0.9,1.0,1.2,1.5,2.0,2.2):
        print('t=%.1f'%t, run(t))
