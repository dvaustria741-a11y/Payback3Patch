import sys
from capstone import *
d=open('/tmp/base/lib/arm64-v8a/libpayback3.so','rb').read()
md=Cs(CS_ARCH_ARM64,CS_MODE_ARM)
a=int(sys.argv[1],16); n=int(sys.argv[2])
for i in md.disasm(d[a:a+n*4],a): print('%x: %s %s'%(i.address,i.mnemonic,i.op_str))
