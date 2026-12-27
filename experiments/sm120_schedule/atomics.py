"""Matched global and warp-contended atomics with deterministic output checks."""

from array import array
import struct

from experiments.sm120_schedule.benchmark import THREADS, checked_launches


GRIDS = {
    'add_pair': (64, 4096, 32768),
    'cas_pair': (64, 4096, 32768),
    'warp_tickets': (64, 1024, 8192),
    'global_tickets': (64, 1024, 8192),
}


def ticket_body(shared):
    if shared:
        setup = """%w = lshr i32 %t, 5
  %addr = getelementptr i32, ptr addrspace(3) @counters, i32 %w
  br i1 %first, label %init, label %ready
init:
  store i32 0, ptr addrspace(3) %addr, align 4
  br label %ready
ready:
  call void @llvm.nvvm.barrier.cta.sync.aligned.all(i32 0)"""
        cleanup = ''
    else:
        setup = """%w = lshr i32 %idx, 5
  %wi = zext i32 %w to i64
  %addr = getelementptr i32, ptr addrspace(1) %src, i64 %wi"""
        cleanup = """
  br i1 %first, label %restore, label %finish
restore:
  %unused = atomicrmw sub ptr addrspace(1) %addr, i32 128 syncscope("gpu") monotonic
  br label %finish
finish:"""
    space, scope = (3, 'cta') if shared else (1, 'gpu')
    increment = f'atomicrmw add ptr addrspace({space}) %addr, i32 1 syncscope("{scope}") monotonic'
    return f"""%lane = and i32 %t, 31
  %first = icmp eq i32 %lane, 0
  {setup}
  %x0 = {increment}
  %x1 = {increment}
  %x2 = {increment}
  %x3 = {increment}
  %s0 = add i32 %x0, %x1
  %s1 = add i32 %x2, %x3
  %sum = add i32 %s0, %s1
  %result = call i32 @llvm.nvvm.redux.sync.add(i32 %sum, i32 -1){cleanup}"""


def pair_body(cas):
    if cas:
        ops = """%p = cmpxchg ptr addrspace(1) %addr, i32 0, i32 %delta syncscope("gpu") monotonic monotonic
  %a = extractvalue {i32, i1} %p, 0
  %q = cmpxchg ptr addrspace(1) %addr, i32 %delta, i32 0 syncscope("gpu") monotonic monotonic
  %b = extractvalue {i32, i1} %q, 0"""
    else:
        ops = """%a = atomicrmw add ptr addrspace(1) %addr, i32 %delta syncscope("gpu") monotonic
  %b = atomicrmw sub ptr addrspace(1) %addr, i32 %delta syncscope("gpu") monotonic"""
    return f"""%addr = getelementptr i32, ptr addrspace(1) %src, i64 %i
  %delta = add i32 %idx, 1
  {ops}
  %result = add i32 %a, %b"""


def source(name):
    shared = name == 'warp_tickets'
    heap = '@counters = internal addrspace(3) global [4 x i32] undef, align 16' if shared else ''
    args = 'ptr %out' if shared else 'ptr %out, ptr addrspace(1) %src'
    body = ticket_body(shared) if name.endswith('_tickets') else pair_body(name == 'cas_pair')
    return f"""{heap}
declare i32 @llvm.nvvm.read.ptx.sreg.tid.x()
declare i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
declare i32 @llvm.nvvm.redux.sync.add(i32, i32)
declare void @llvm.nvvm.barrier.cta.sync.aligned.all(i32)
define void @{name}({args}) {{
entry:
  %t = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
  %bidx = call i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
  %base = mul i32 %bidx, 128
  %idx = add i32 %base, %t
  %i = zext i32 %idx to i64
  {body}
  %dst = getelementptr i32, ptr %out, i64 %i
  store i32 %result, ptr %dst, align 4
  ret void
}}
"""


def run_shape(modules, name, grid, n, rng, *, timing=None, counter_layout='shared'):
    if THREADS != 128 or n != grid * THREADS:
        raise ValueError('atomic workloads require full 128-thread CTAs')
    if name.endswith('_tickets'):
        inputs = [] if name == 'warp_tickets' else [bytes(4 * (n // 32))]
        expected = struct.pack('<I', sum(range(128))) * n
    else:
        initial = bytes(4 * n) if name == 'cas_pair' else rng.randbytes(4 * n)
        inputs = [initial]
        expected = None
        if timing is None:
            words = memoryview(initial).cast('I')
            expected = array('I', ((2*x + i + 1) & 0xffffffff for i, x in enumerate(words))).tobytes()
    workspace = 'private' if timing is None or counter_layout == 'private' else 'restored'
    return checked_launches(modules, name, grid, inputs, lambda out, *src: [out, *src],
                            expected, timing=timing, workspace=workspace)
