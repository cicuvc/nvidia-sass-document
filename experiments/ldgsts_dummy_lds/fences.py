"""Compile-only sm_90+ probes. Print relevant SASS in program order."""
from pathlib import Path
import re
import subprocess
import tempfile

cp = 'cp.async.ca.shared.global [r], [x], 4;'
sts = 'st.volatile.shared.u32 [r],b;'
ops = dict(bulk='cp.async.bulk.global.shared::cta.bulk_group [x],[r],16; cp.async.bulk.commit_group; cp.async.bulk.wait_group 0;',
           init='mbarrier.init.shared.b64 [r],1;',
           cta='membar.cta;', gpu='membar.gl;', sys='membar.sys;',
           acqrel='fence.acq_rel.cta;', cluster='fence.sc.cluster;',
           async_s='fence.proxy.async.shared::cta;',
           async_g='fence.proxy.async.global;', async_all='fence.proxy.async;',
           alias='fence.proxy.alias;', warpsync='bar.warp.sync 0xffffffff;',
           stg='st.volatile.global.u32 [x],b;'*8,
           shfl='shfl.sync.idx.b32 b,r,b,31,0xffffffff; st.volatile.global.u32 [x],b;',
           release='st.release.cta.shared.u32 [r],b;',
           acquire='ld.acquire.cta.shared.u32 b,[r]; st.volatile.global.u32 [x],b;')
for n in range(6):
    chain = "shfl.sync.idx.b32 r,r,r,31,0xffffffff;" * n
    ops[f"chain{n}"] = chain
    ops[f"chainf{n}"] = chain + "membar.cta;"

ptx = '.version 8.5\n.target sm_90\n.address_size 64\n'
for name, op in ops.items():
    for i, body in enumerate([cp+op+cp, sts+op+cp, sts+op, op+cp]):
        ptx += f"""
.visible .entry probe_{name}_{i}(.param .u64 ptr) {{
    .reg .u32 r,b;
    .reg .u64 x;
    ld.param.u64 x,[ptr];
    mov.u32 r,%tid.x;
    mov.u32 b,1;
    {body}
    cp.async.wait_all;
    ret;
}}
"""
with tempfile.TemporaryDirectory() as tmp:
    src = Path(tmp)/'probe.ptx'
    src.write_text(ptx)
    dst = src.with_suffix('.cubin')
    for arch in (90,100,120):
        subprocess.run(['ptxas',f'-arch=sm_{arch}',src,'-o',dst],check=True)
        sass = subprocess.check_output(['cuobjdump','-sass',dst],text=True)
        for f in sass.split('Function : probe_')[1:][::-1]:
            seq = re.findall(r'/\*\w+\*/\s+(@!PT +LDS|(?:LDGSTS|LDS|STS|STG|BAR|MEMBAR|FENCE|SHFL|WARPSYNC|ERRBAR|SYNCS|UBLKCP|UTMA|CCTL|DEPBAR|BSSY|BSYNC|BRA|LDGDEPBAR)\b[.\w]*)',f)
            print(arch,f.split()[0],*('d' if op.startswith('@') else op for op in seq))
