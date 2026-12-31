import sys, struct, math
sys.path.insert(0,__import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)),'..','..','scripts'))
import os
os.environ['P3_VCODE']='25'
import patch_vehicle_anim as P
from unicorn import *
from unicorn.arm64_const import *
from keystone import *
def setup(log='0'):
    base=0x5380000+0x4000
    code,L=P.assemble(base)
    mu=Uc(UC_ARCH_ARM64,UC_MODE_ARM)
    mu.reg_write(UC_ARM64_REG_CPACR_EL1,0x300000)
    def mapz(a,sz):
        a0=a&~0xfff; mu.mem_map(a0,((a+sz+0xfff)&~0xfff)-a0)
    mapz(base,len(code)+0x2000); mu.mem_write(base,code)
    mapz(P.ZP,0x2000); mapz(0x10000000,0x10000); mapz(0x20000000,0x10000)
    mapz(P.LOGPRINT,0x100); mu.mem_write(P.LOGPRINT,b'\xc0\x03\x5f\xd6')
    return mu,L,code,base,mapz
def wf(mu,a,v): mu.mem_write(a,struct.pack('<f',v))
def rf(mu,a): return struct.unpack('<f',bytes(mu.mem_read(a,4)))[0]
def ru32(mu,a): return struct.unpack('<I',bytes(mu.mem_read(a,4)))[0]
def ru64(mu,a): return struct.unpack('<Q',bytes(mu.mem_read(a,8)))[0]
def stub_door(mu,mapz,doors):
    # table of two doors at DOORFN+0x40
    ks=Ks(KS_ARCH_ARM64,KS_MODE_LITTLE_ENDIAN)
    src="""
    adr x9, tbl
    add x9, x9, x1, lsl #4
    ldr s0,[x9]
    str s0,[x2]
    ldr s0,[x9,#4]
    str s0,[x2,#4]
    ldr s0,[x9,#8]
    str s0,[x2,#8]
    ret
tbl:
"""
    enc,_=ks.asm(src,P.DOORFN)
    mapz(P.DOORFN,0x200)
    mu.mem_write(P.DOORFN,bytes(enc))
    off=P.DOORFN+len(enc)
    for i in (0,1):
        mu.mem_write(off+16*i,struct.pack('<fff',*doors[i]))
