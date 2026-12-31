import sys; sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from emu_common import *
def run(yaw_deg=90, scale=0.01, bpos=(-382.69,139.46,134.2), d0=(-300,-700,100), d1=(-300,400,100), org=(100,200,5)):
    mu,L,code,base,mapz=setup()
    VEH=0x20000000; PED=0x20004000
    yaw=math.radians(yaw_deg); sc=scale
    cx=(math.cos(yaw)*sc, math.sin(yaw)*sc, 0); cy=(-math.sin(yaw)*sc, math.cos(yaw)*sc, 0); cz=(0,0,sc)
    M=VEH+0x78
    for i,v in enumerate(cx): wf(mu,M+4*i,v)
    for i,v in enumerate(cy): wf(mu,M+0x10+4*i,v)
    for i,v in enumerate(cz): wf(mu,M+0x20+4*i,v)
    for i,v in enumerate(org): wf(mu,M+0x30+4*i,v)
    l2w=lambda l: tuple(cx[k]*l[0]+cy[k]*l[1]+cz[k]*l[2]+org[k] for k in range(3))
    stub_door(mu,mapz,{0:l2w(d0),1:l2w(d1)})
    for i,v in enumerate(bpos): wf(mu,PED+0x650+4*i,v)
    SP=0x10008000; mu.reg_write(UC_ARM64_REG_SP,SP)
    for r,v in ((UC_ARM64_REG_X9,PED),(UC_ARM64_REG_X10,VEH),(UC_ARM64_REG_X16,P.SAVE),(UC_ARM64_REG_X14,7)): mu.reg_write(r,v)
    END=base+len(code)+0x100
    mu.mem_write(END,b'\x1f\x20\x03\xd5'); mu.reg_write(UC_ARM64_REG_X30,END)
    try: mu.emu_start(L['geoinit'],END)
    except UcError as e: print('ERR',e,hex(mu.reg_read(UC_ARM64_REG_PC)))
    g=P.GEO
    got=(rf(mu,g+8),rf(mu,g+12),ru32(mu,g+28))
    pres=[mu.reg_read(r) for r in (UC_ARM64_REG_X9,UC_ARM64_REG_X10,UC_ARM64_REG_X14,UC_ARM64_REG_X16)]
    return got,pres==[PED,VEH,7,P.SAVE],mu.reg_read(UC_ARM64_REG_SP)==SP
if __name__=='__main__':
    for yaw in (0,90,200):
        got,pres,spok=run(yaw_deg=yaw)
        print('yaw',yaw,'got dx,dy,active',got,'expected',((-300+382.69)*1.3,(400-139.46)*1.3),'regs preserved',pres,'sp ok',spok)
