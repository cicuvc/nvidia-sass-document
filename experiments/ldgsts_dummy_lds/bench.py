"""Run with PYTHONPATH=. from repo root and CUDA bin on PATH. Requires sm_120."""
import statistics
import struct
import subprocess
import tempfile
import time
from pathlib import Path

from assembler import CudaModule

source = r"""
extern "C" __global__ void probe(unsigned *out, const unsigned *in) {
    __shared__ unsigned s[256];
    unsigned t = threadIdx.x, sum = 0;
    unsigned d = __cvta_generic_to_shared(s+t);
    #pragma unroll 1
    for (unsigned i=0; i<4096; ++i) {
        asm volatile("cp.async.ca.shared.global [%0], [%1], 4;\n"
                     "cp.async.wait_all;" :: "r"(d), "l"(in+t+256*(i&1)) : "memory");
        sum += *(volatile unsigned *)(s+t);
    }
    out[blockIdx.x*blockDim.x+t] = sum;
}
"""
with tempfile.TemporaryDirectory() as tmp:
    cu = Path(tmp)/'probe.cu'
    cubin = cu.with_suffix('.cubin')
    cu.write_text(source)
    subprocess.run(['nvcc','-arch=sm_120','-cubin',cu,'-o',cubin],check=True)
    code = cubin.read_bytes()
    sass = subprocess.check_output(['cuobjdump','-sass',cubin],text=True)
    print(sass.split('Function : probe')[1].split('EXIT')[0])

# Only change opcode/operands. Preserve instruction positions and control bits.
dummy = struct.pack('<QQ', 0xfffff984, 0x000fe20000000800)
nop = struct.pack('<QQ', 0x7918, 0x000fe20000000000)
assert code.count(dummy) == 3 and dummy*3 in code
mods = [CudaModule(code.replace(dummy, nop, n)) for n in range(4)]
assert '5090' in mods[0].device_name, mods[0].device_name
m = mods[0]
data = m.devmem_alloc(2048)
m.device_write(data, struct.pack('<512I', *range(512)))
for grid, block in [(1,32),(512,256)]:
    size = grid*block*4
    out = m.devmem_alloc(size)
    expected = struct.pack(f'<{block}I', *((2*t+256)*2048 for t in range(block)))*grid
    samples = [[] for _ in mods]
    for r in range(24):
        for k in range(4):
            j = (r+k)%4
            m.devmem_set(out,0,size//4)
            m.synchronize()
            start = time.perf_counter_ns()
            for _ in range(5):
                mods[j].launch('probe', grid=(grid,),block=(block,),args=[out,data])
            m.synchronize()
            us = (time.perf_counter_ns()-start)/5000
            assert m.device_read(out,size) == expected
            if r>=4:
                samples[j].append(us)
    print(grid,block,'median us (3,2,1,0 dummy LDS)', *map(statistics.median,samples))
    m.devmem_free(out)
m.devmem_free(data)
