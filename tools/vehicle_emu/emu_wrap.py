import sys; sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from emu_common import *
def run(seat_id=188, seat_vecs=None, ped_is_player=True, caller=0x2b94b8):
    mu,L,code,base,mapz=setup()
    PEDS=0x20010000; PED=0x20004000; VEH=0x20000000; VT=0x20002000; STAB=0x20020000; PTAB=0x20030000
    mapz(0x20010000,0x40000); mapz(0x5cd000,0x2000); mapz(0x2faf000,0x2000); mapz(0x2fb3000,0x2000); mapz(0x30ac000,0x2000); mapz(0x351b10,0x100); mapz(caller&~0xfff,0x1000)
    mu.mem_write(caller,b'\x1f\x20\x03\xd5'*2)
    mu.mem_write(0x5cdc98,struct.pack('<Q',PEDS))
    mu.mem_write(PEDS+8*5,struct.pack('<Q',PED))     # ped index 5
    mu.mem_write(PEDS+8*0,struct.pack('<Q',PED if ped_is_player else 0x20007000))  # object 0
    # player slot table
    mu.mem_write(0x2faf970,struct.pack('<i',0)); 
    ent=0x2fb3b40
    mu.mem_write(ent+0xc2,struct.pack('<H',5 if ped_is_player else 0xffff)); mu.mem_write(ent+0xc0,struct.pack('<H',5 if ped_is_player else 9))
    # seat table: type VT: count at +0x2c, idx at +0x14 ; table base ptr at 0x30ac4e8
    mu.mem_write(VEH+0x18,struct.pack('<Q',VT)); mu.mem_write(VT+0x2c,struct.pack('<I',2)); mu.mem_write(VT+0x14,struct.pack('<I',3))
    mu.mem_write(VT+0x4a2,bytes([9])); mu.mem_write(VT+0x4a0,bytes([0]))
    mu.mem_write(0x30ac4e8,struct.pack('<Q',STAB))
    recs=seat_vecs or {188:(-382.69,139.46,134.2),190:(-382.69,-821.26,112.86)}
    rec0=STAB+3*0x54
    for k,(sid,v) in enumerate(recs.items()):
        r=rec0+k*0x54; mu.mem_write(r,struct.pack('<H',sid))
        for i,x in enumerate(v): wf(mu,r+0x44+4*i,x)
    # vehicle matrix + door stub
    sc=0.01; yaw=math.radians(30); M=VEH+0x78; org=(100,200,5)
    cx=(math.cos(yaw)*sc, math.sin(yaw)*sc, 0); cy=(-math.sin(yaw)*sc, math.cos(yaw)*sc, 0); cz=(0,0,sc)
    for i,v in enumerate(cx): wf(mu,M+4*i,v)
    for i,v in enumerate(cy): wf(mu,M+0x10+4*i,v)
    for i,v in enumerate(cz): wf(mu,M+0x20+4*i,v)
    for i,v in enumerate(org): wf(mu,M+0x30+4*i,v)
    l2w=lambda l: tuple(cx[k]*l[0]+cy[k]*l[1]+cz[k]*l[2]+org[k] for k in range(3))
    stub_door(mu,mapz,{0:l2w((-300,-700,100)),1:l2w((-300,400,100))})
    # attach stub at 0x351b10: sets ped+0x648 and the seat vector, then returns (sp is already adjusted by the wrapper: add it back)
    ks=Ks(KS_ARCH_ARM64,KS_MODE_LITTLE_ENDIAN)
    sid_vec=recs[seat_id]
    enc,_=ks.asm("add sp, sp, #0xb0\nret",0x351b10); mu.mem_write(0x351b10,bytes(enc))
    SP=0x10008000; mu.reg_write(UC_ARM64_REG_SP,SP)
    mu.reg_write(UC_ARM64_REG_X0,VEH); mu.reg_write(UC_ARM64_REG_X1,5); mu.reg_write(UC_ARM64_REG_X2,seat_id)
    for r in (UC_ARM64_REG_X19,UC_ARM64_REG_X20,UC_ARM64_REG_X21,UC_ARM64_REG_X22,UC_ARM64_REG_X28): mu.reg_write(r,0xC0DE0000+r)
    mu.reg_write(UC_ARM64_REG_X30,caller)
    # the 'attach' effect: hook at 0x351b10 to write the ped fields
    def hk(uc,a,s,u):
        if a==0x351b10:
            uc.mem_write(VEH and PED+0x648,struct.pack('<Q',VEH))
            for i,x in enumerate(sid_vec): uc.mem_write(PED+0x650+4*i,struct.pack('<f',x))
    mu.hook_add(UC_HOOK_CODE,hk)
    mu.reg_write(UC_ARM64_REG_X0,VEH)
    try: mu.emu_start(L['wrap'],caller)
    except UcError as e: return ('ERR',str(e),hex(mu.reg_read(UC_ARM64_REG_PC)))
    S=P.SAVE; g=P.GEO
    idx=((PED^(PED>>6))>>4)&7; st=P.STATE+16*idx
    return dict(sp_ok=mu.reg_read(UC_ARM64_REG_SP)==SP, x0=hex(mu.reg_read(UC_ARM64_REG_X0)), callee=[mu.reg_read(r)==0xC0DE0000+r for r in (UC_ARM64_REG_X19,UC_ARM64_REG_X20,UC_ARM64_REG_X21,UC_ARM64_REG_X22,UC_ARM64_REG_X28)],
        flag=hex(ru32(mu,S+8)), seatvec=(rf(mu,S+32),rf(mu,S+36),rf(mu,S+40)), lat=rf(mu,S+44), cls=hex(ru32(mu,S+56)), mode=ru32(mu,st+8), geo=(rf(mu,g+8),rf(mu,g+12),ru32(mu,g+28)), pc=hex(mu.reg_read(UC_ARM64_REG_PC)))
if __name__=='__main__':
    print('driver  (188):',run(188))
    print('passenger(190):',run(190))
    print('NPC (not player, other caller):',run(190,ped_is_player=False,caller=0x352068))
