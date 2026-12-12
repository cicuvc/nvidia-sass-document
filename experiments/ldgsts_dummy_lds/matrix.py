"""Compile-only probes. Put CUDA bin on PATH."""
import re
import subprocess
import tempfile
from pathlib import Path

cp = 'cp.async.ca.shared.global [r], [x], 4;'
fence = 'membar.cta;'
cases = dict(single=cp, six=cp*6, before=fence+cp, after=cp+fence,
             six_after=cp*6+fence, only_fence=fence)
for name, op in dict(lds='ld.volatile.shared.u32 b,[r];',
                     sts='st.volatile.shared.u32 [r],b;',
                     bar='bar.sync 0;', wait='cp.async.wait_all;',
                     generic='st.volatile.u32 [x],b;',
                     globalst='st.volatile.global.u32 [x],b;').items():
    cases[name+'_between'] = cp+op+cp
    cases[name+'_fence'] = op+fence

# Compile only. Dummy addresses, intentionally overlapping copies.
ptx = '.version 8.0\n.target sm_80\n.address_size 64\n'
for name, body in cases.items():
    ptx += f"""
.visible .entry probe_{name}(.param .u64 ptr) {{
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
    for arch in (80,86,89,90,100,120):
        for opt in (0,3):
            subprocess.run(['ptxas',f'-arch=sm_{arch}',f'-O{opt}',src,'-o',dst],check=True)
            sass = subprocess.check_output(['cuobjdump','-sass',dst],text=True)
            for f in sass.split('Function : probe_')[1:][::-1]:
                ops = re.findall(r'/\*\w+\*/\s+(@!PT +LDS|LDGSTS|LDS|STS|STG|ST|BAR|MEMBAR|DEPBAR)\b',f)
                print(arch,opt,f.split()[0],*('d' if op.startswith('@') else op for op in ops))
