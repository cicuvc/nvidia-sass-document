"""Configuration-driven fixed scheduling controls."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assembler import parse_sass, schedule_sass, verify_sass


out = schedule_sass('ERRBAR; CGAERRBAR;')
errbar, cgaerrbar = [inst.sched for inst in parse_sass(out)]
assert (errbar.stall, errbar.yield_val) == (0, 1)
assert (cgaerrbar.stall, cgaerrbar.yield_val) == (6, 1)
verify_sass(out)

try:
    verify_sass('ERRBAR;[7:7:{}:1:0]')
except ValueError as exc:
    assert 'fixed control requires' in str(exc)
else:
    raise AssertionError('non-DRAIN ERRBAR accepted')

print('fixed controls: configured ERRBAR DRAIN encoding passed')
