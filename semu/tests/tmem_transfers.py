#!/usr/bin/env python3
"""Compile SM100 PTX tensor-memory transfers and replay cross-layout checks offline."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from semu.tools.triton_replay import Arena, Launch, replay  # noqa: E402


@dataclass(frozen=True)
class Transfer:
    shape: str
    repeat: int
    registers: int
    packed: bool

    @property
    def name(self):
        return f"{self.shape}.x{self.repeat}" + (".packed" if self.packed else "")

    @property
    def width(self):
        # 16-datapath layouts touch twice the columns per register.
        return self.registers * (1 if self.shape == "32x32b" else 2) * (1 + self.packed)

    @property
    def first_row(self):
        return 16 if self.shape != "32x32b" and self.repeat.bit_length() % 2 else 0

    def permutation(self):
        """Reorder row-major logical words into thread/register positions."""
        width = self.width // (1 + self.packed)
        matrix = np.arange(32 * width).reshape(32, width)
        if self.shape == "32x32b":
            return matrix
        tile = matrix[self.first_row:self.first_row + 16]
        if self.shape == "16x32bx2":
            return tile.reshape(16, 2, -1).transpose(1, 0, 2).reshape(32, -1)
        if self.shape == "16x64b":
            return tile.reshape(2, 8, -1, 2).transpose(1, 3, 0, 2).reshape(32, -1)
        if self.shape == "16x128b":
            return tile.reshape(2, 8, -1, 4).transpose(1, 3, 2, 0).reshape(32, -1)
        if self.shape == "16x256b":
            return tile.reshape(2, 8, -1, 4, 2).transpose(1, 3, 2, 0, 4).reshape(32, -1)
        raise ValueError(self.shape)

    def reference(self):
        # First use a known 32x32-bit view to generate unique coordinates.
        # For the reverse direction use unrelated tags in the registers.
        t = np.arange(32, dtype=np.uint32)[:, None]
        initial = 0xc3000000 + t * 1024 + np.arange(self.width, dtype=np.uint32)
        values = 0x6d00a000 + (t * 256 + np.arange(self.registers, dtype=np.uint32)) * 0x10001
        ids = self.permutation()
        if self.packed:
            cells = initial.ravel() & 0xffff
            loaded = cells[2 * ids] | (cells[2 * ids + 1] << 16)
            cells[2 * ids] = values & 0xffff
            cells[2 * ids + 1] = values >> 16
        else:
            cells = initial.ravel()
            loaded = cells[ids]
            cells[ids] = values
        return np.column_stack([loaded, cells.reshape(32, self.width)]).astype(np.uint32, copy=False)

    def ptx(self):
        suffix = f"{self.shape}.x{self.repeat}"
        load = suffix + (".pack::16b" if self.packed else "")
        store = suffix + (".unpack::16b" if self.packed else "")
        split = f", {self.width // 2}" if self.shape == "16x32bx2" else ""
        regs = "{" + ",".join(f"%r{j}" for j in range(self.registers)) + "}"
        save = "\n".join(f"st.global.u32 [%p+{j * 4}], %r{j};" for j in range(self.registers))
        tags = "\n".join(f"add.u32 %r{j}, %seed, {j * 0x10001};" for j in range(self.registers))
        # The upper half of a column written by .unpack::16b is outside
        # this check. Test only the specified low-half payload.
        mask = "and.b32 %word, %word, 0xffff;" if self.packed else ""
        return f""".version 8.8
.target sm_100a
.address_size 64
.visible .entry transfer(.param .u64 out) {{
.shared .align 4 .b32 allocation;
.reg .pred %more;
.reg .u32 %t, %smem, %base, %target, %col, %at, %word, %seed;
.reg .b32 %r<{self.registers}>;
.reg .u64 %p, %q;
mov.u32 %t, %tid.x;
ld.param.u64 %p, [out];
mad.wide.u32 %p, %t, {4 * (self.width + self.registers)}, %p;
mov.u32 %smem, allocation;
tcgen05.alloc.cta_group::1.sync.aligned.shared::cta.b32 [%smem], 512;
bar.sync 0;
ld.shared.u32 %base, [allocation];
add.u32 %target, %base, {self.first_row << 16};

mad.lo.u32 %seed, %t, 1024, 0xc3000000;
mov.u32 %col, 0;
fill:
add.u32 %word, %seed, %col;
add.u32 %at, %base, %col;
tcgen05.st.sync.aligned.32x32b.x1.b32 [%at], {{%word}};
tcgen05.wait::st.sync.aligned;
add.u32 %col, %col, 1;
setp.lt.u32 %more, %col, {self.width};
@%more bra fill;

tcgen05.ld.sync.aligned.{load}.b32 {regs}, [%target]{split};
tcgen05.wait::ld.sync.aligned;
{save}
mad.lo.u32 %seed, %t, 0x1000100, 0x6d00a000;
{tags}
tcgen05.st.sync.aligned.{store}.b32 [%target]{split}, {regs};
tcgen05.wait::st.sync.aligned;

mov.u32 %col, 0;
check:
add.u32 %at, %base, %col;
tcgen05.ld.sync.aligned.32x32b.x1.b32 {{%word}}, [%at];
tcgen05.wait::ld.sync.aligned;
{mask}
mad.wide.u32 %q, %col, 4, %p;
st.global.u32 [%q+{4 * self.registers}], %word;
add.u32 %col, %col, 1;
setp.lt.u32 %more, %col, {self.width};
@%more bra check;
tcgen05.dealloc.cta_group::1.sync.aligned.b32 %base, 512;
tcgen05.relinquish_alloc_permit.cta_group::1.sync.aligned;
ret;
}}
"""

    def compile(self, directory, ptxas):
        directory.mkdir(parents=True, exist_ok=True)
        source, blob = directory / "kernel.ptx", directory / "kernel.cubin"
        source.write_text(self.ptx())
        subprocess.run([ptxas, "-arch=sm_100a", str(source), "-o", str(blob)], check=True)
        arena = Arena()
        expected = self.reference().tobytes()
        out = arena.buffer(b"\xad" * len(expected), expected)
        # ptxas reserves the low shared-memory bytes for launch metadata.
        launch = Launch(100, "transfer", (1, 1, 1), (32, 1, 1), (1, 1, 1), 2048,
                        struct.pack("<Q", out.offset).hex(), arena.segments, len(arena.before))
        launch.save(directory, blob.read_bytes(), arena)


def cases():
    for shape, words in (("32x32b", 1), ("16x32bx2", 1), ("16x64b", 1),
                         ("16x128b", 2), ("16x256b", 4)):
        count = 1
        while count * words <= 128:
            for pack in (False, True):
                yield Transfer(shape, count, count * words, pack)
            count *= 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, default=ROOT / "semu/build/cli/semu")
    parser.add_argument("--mode", choices=("precise", "fast", "mechanism"), action="append")
    parser.add_argument("--ptxas", default="ptxas")
    parser.add_argument("--filter", default="", help="regular expression over shape names")
    parser.add_argument("--keep", type=Path, help="save PTX, cubins and guarded replay files")
    args = parser.parse_args()
    total = failures = 0
    with tempfile.TemporaryDirectory(prefix="semu-tmem-") as tmp:
        for case in cases():
            if not re.search(args.filter, case.name):
                continue
            path = (args.keep or Path(tmp)) / case.name
            case.compile(path, args.ptxas)
            for mode in args.mode or ("precise",):
                total += 1
                try:
                    replay(args.cli, path, mode, extra=["--instruction-limit=50000"])
                except (AssertionError, RuntimeError, subprocess.TimeoutExpired) as error:
                    failures += 1
                    print(f"FAIL {mode} {case.name} {error}", flush=True)
    print(f"{total - failures}/{total} offline TMEM transfer replays matched")
    if failures or not total:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
