#!/usr/bin/env python3
"""Check which SMs see a live CX update after selected SMs issue CCTL.C.IVALL."""
import argparse
import csv
import ctypes
import random
import struct
import sys
from collections import Counter

from probe_cmem_scope import Probe, SMS, GRID, ORDER, DATA, WORDS, topology
from probe_ldc_live import bind_driver, async_for_control, wait_flag

GATE = """
    MOV R27, 0x100000;[7:7:{}:8:1]
#def_label(host)
    LDG.E.STRONG.GPU R26, desc[{UR4,UR5}][{R2,R3}+0xc];[0:7:{}:8:1]
    IADD3 R27, R27, -0x1, RZ;[7:7:{}:6:1]
    ISETP.EQ.AND P1, PT, R27, RZ, PT;[7:7:{}:13:1]
    @P1 EXIT;[7:7:{}:6:1]
    ISETP.EQ.AND P0, PT, R26, RZ, PT;[7:7:{0}:13:1]
    NANOSLEEP 0x100;[7:7:{}:5:1]
    @P0 BRA #label(host);[7:7:{}:6:1]
"""


class LiveProbe(Probe):
    change = 0x1000000

    def __init__(self, path):
        super().__init__(path, GATE)
        self.lib = bind_driver()
        self.kernel = self.mod.stream_create()
        self.control = self.mod.stream_create()
        self.host = self.mod.hostmem_alloc(len(DATA) + 16)
        self.updated = struct.pack("<16384I", *(v ^ self.change for v in WORDS))
        ctypes.memmove(self.host + 16, self.updated, len(DATA))
        self.mod.host_write32(self.host + 4, 1)

    def execute(self):
        self.mod.device_write(self.data, DATA)
        # Complete all default-stream resets before either nonblocking stream
        # can observe the previous launch's ready count or data.
        self.mod.stream_sync(0)
        self.launch(self.kernel)
        try:
            # Arrival counter 1 advances only after the preloads have retired.
            wait_flag(self.lib, self.ctrl + 4, self.host, self.control, self.kernel, GRID, 2.0)
            async_for_control(self.lib, self.data, self.host + 16, len(DATA), self.control)
        finally:
            async_for_control(self.lib, self.ctrl + 12, self.host + 4, 4, self.control)
            self.mod.stream_sync(self.control)
            self.mod.stream_sync(self.kernel)
        if self.mod.device_read(self.data, len(DATA)) != self.updated:
            raise AssertionError("D2H mismatch")

    def close(self):
        self.mod.stream_destroy(self.kernel)
        self.mod.stream_destroy(self.control)
        self.mod.hostmem_free(self.host)
        super().close()


def plans(order):
    yield "none", set()
    yield "one", {0}
    for name, ids in (("gpc", [v[0] for v in order]), ("tpc", order)):
        yield name, {ids.index(key) for key in set(ids)}
    yield "all", set(range(SMS))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--order", default=ORDER)
    parser.add_argument("--repeat", type=int, default=20)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("repeat must be positive")
    order = topology(args.order)
    rng = random.Random(args.seed)
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow("seed path plan issuers extra reader stale fresh".split())
    offsets = list(range(0, len(DATA), 256))
    for path in ("X", "XU"):
        probe = LiveProbe(path)
        try:
            for plan, issuers in plans(order):
                for extra in (0, 64):
                    counts = Counter()
                    gpcs = {order[i][0] for i in issuers}
                    tpcs = {order[i] for i in issuers}
                    for _ in range(args.repeat):
                        rng.shuffle(offsets)
                        probe.run(offsets, extra=extra, invalidators=issuers)
                        for s in range(SMS):
                            group = ("sm" if s in issuers else "tpc" if order[s] in tpcs else
                                     "gpc" if order[s][0] in gpcs else "remote")
                            counts[group, s in probe.fresh] += 1
                    for group in ("sm", "tpc", "gpc", "remote"):
                        old, new = counts[group, False], counts[group, True]
                        if old + new:
                            writer.writerow((args.seed, path, plan, len(issuers), extra, group, old, new))
                    sys.stdout.flush()
        finally:
            probe.close()


if __name__ == "__main__":
    main()
