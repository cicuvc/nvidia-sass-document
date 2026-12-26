#!/usr/bin/env python3
"""gen_construct_kernel.py > /tmp/construct_kernel.bin

Hand-built sm_120 kernel for the from-scratch launch. It reads:
  c[0x0][0x358]    -> default global descriptor
  c[0x0][0x380]    -> output pointer
  c[0x3][0x0/0x8]  -> four constant-memory words
and stores those four words through the output pointer.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from assembler import assemble_flat

SRC = """
LDCU.64 {UR4,UR5}, c[0x0][0x358];[0:7:{}:1:0]
LDC.64 {R2,R3}, c[0x0][0x380];[1:7:{}:1:0]
LDC.64 {R8,R9}, c[0x3][RZ];[2:7:{}:1:0]
LDC.64 {R10,R11}, c[0x3][RZ+0x8];[3:7:{}:1:0]
STG.E.64 desc[{UR4,UR5}][{R2,R3}+0x0], {R8,R9};[7:7:{0,1,2}:8:0]
STG.E.64 desc[{UR4,UR5}][{R2,R3}+0x8], {R10,R11};[7:7:{0,1,3}:8:0]
EXIT;[7:7:{}:5:0]
"""

words = assemble_flat(SRC)
out = bytearray()
for lo, hi in words:
    out += lo.to_bytes(8, "little") + hi.to_bytes(8, "little")
sys.stderr.write(f"[gen] {len(words)} instructions, {len(out)} bytes\n")
sys.stdout.buffer.write(bytes(out))
