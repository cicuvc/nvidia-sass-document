"""UGETNEXTWORKID encoding and its cuobjdump-specific operand spelling."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from assembler import assemble_flat, verify_sass
from assembler.sass_matcher import MatchError


SELFCAST = (0x00000000040073CA, 0x000FD80008000000)
BROADCAST = (0x00000000040073CA, 0x000FD80008000100)
CUTLASS_BROADCAST = (0x00000000040073CA, 0x000FEC0008000100)


def rejects(source):
    try:
        assemble_flat(source)
    except (MatchError, ValueError, KeyError):
        return
    raise AssertionError(f'illegal UGETNEXTWORKID accepted: {source}')


# cuobjdump prints both uniform-register sources in brackets.  The assembler
# also accepts their plain UREG spelling, and both forms encode identically.
assert assemble_flat(
    'UGETNEXTWORKID.SELFCAST [UR4], [UR5];[7:7:{}:12:1]')[0] == SELFCAST
assert assemble_flat(
    'UGETNEXTWORKID.SELFCAST UR4, UR5;[7:7:{}:12:1]')[0] == SELFCAST

# cast[72] distinguishes SELFCAST from BROADCAST.  SELFCAST is the exact native
# word captured by the probe; BROADCAST applies the same cast-bit change.
assert assemble_flat(
    'UGETNEXTWORKID.BROADCAST [UR4], [UR5];[7:7:{}:12:1]')[0] == BROADCAST
assert SELFCAST[0] == BROADCAST[0]
assert SELFCAST[1] ^ BROADCAST[1] == 1 << 8

# CUTLASS 4.9's native multicast lowering uses W6 (yield=0) and is reproduced
# exactly, including the control-code bits.
assert assemble_flat(
    'UGETNEXTWORKID.BROADCAST [UR4], [UR5];[7:7:{}:6:0]')[0] == CUTLASS_BROADCAST
verify_sass(
    'UGETNEXTWORKID.BROADCAST [UR4], [UR5];[7:7:{}:6:0]\n'
    'NOP;[7:7:{}:1:0]\n')

# /ONE is the ISA's alternate class.  It has no independent encoding field, so
# the modifier is accepted but produces the same binary as the base class.
assert assemble_flat(
    'UGETNEXTWORKID.ONE.SELFCAST [UR4], [UR5];[7:7:{}:12:1]')[0] == SELFCAST

# URa is a 64-bit slot and URb must be its adjacent second word.  The fused Ra
# field cannot represent an arbitrary pair such as UR4/UR6.
rejects('UGETNEXTWORKID.SELFCAST [UR4], [UR6];[7:7:{}:12:1]')
rejects('UGETNEXTWORKID.SELFCAST [UR5], [UR6];[7:7:{}:12:1]')

# The sm120 target can synthesize controls for the opcode.  It is an opaque
# async protocol: the completion arrives through the mbarrier, not an ordinary
# register scoreboard.
scheduled = assemble_flat(
    'UGETNEXTWORKID.SELFCAST [UR4], [UR5];\n'
    'NOP;\n',
    auto_schedule=True,
)
assert len(scheduled) == 2

print('PASS: UGETNEXTWORKID assembler and scheduling')
