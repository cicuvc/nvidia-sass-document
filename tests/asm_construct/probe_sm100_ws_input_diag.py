"""Isolate input pointer materialization for the WS capacity probe."""
import sys,struct
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from assembler import CudaModule,assemble_kernel
from probe_sm100_ws_throughput import source
s=source(m=32,n=64,count=96,mode='discard',atmem=True,pattern='0',pattern_addresses=True,random_b=True)
prefix=s[:s.index('LDG.E.128')].replace('#pragma AT_ENTRY_FRAGMENT_TMEM_CTA1(1)\n','')
suffix='''STG.E.64.STRONG.GPU [{R8,R9}], {R70,R71};[7:0:{}:8:1]
STG.E.64.STRONG.GPU [{R8,R9}+8], {R72,R73};[7:1:{}:8:1]
NOP;[7:7:{0,1}:8:1]
EXIT;[7:7:{}:5:0]
}
'''
for kind in ('pointers','explicit_desc','plain'):
 extra=''
 if kind!='pointers':
  if kind=='explicit_desc':
   extra+='LDCU.64 {UR4,UR5}, #spec_const(SLOT_DEFAULT_CDESC);[2:7:{}:1:0]\n'
  addr='desc[{UR4,UR5}][{R72,R73}]' if kind=='explicit_desc' else '[{R72,R73}]'
  extra+=f'LDG.E.128.STRONG.GPU {{R24,R25,R26,R27}}, {addr};[2:7:{{1,2}}:1:0]\n'
  extra+='NOP;[7:7:{2}:8:1]\n'+'NOP;[7:7:{}:8:1]\n'*3
  extra+='STG.E.128.STRONG.GPU [{R8,R9}+16], {R24,R25,R26,R27};[7:1:{2}:8:1]\nNOP;[7:7:{1}:8:1]\n'
 a=assemble_kernel(prefix+extra+suffix,arch='sm100a')
 mod=CudaModule(a.code);out=mod.devmem_alloc(0x20000);inp=mod.devmem_alloc(0x8000)
 mod.devmem_set(out,0,0x20000//4);mod.devmem_set(inp,0x12345678,0x8000//4)
 print(kind,'launch',hex(out),hex(inp),flush=True)
 mod.launch('ws_throughput',grid=(1,),block=(128,),args=[out,inp]);mod.synchronize()
 raw=mod.device_read(out,0x20000)
 print(kind,'pointers',[tuple(hex(v) for v in struct.unpack_from('<QQ',raw,i*1024)) for i in (0,1,31,127)],'data',struct.unpack_from('<4I',raw,16),flush=True)
 mod.devmem_free(out);mod.devmem_free(inp)
