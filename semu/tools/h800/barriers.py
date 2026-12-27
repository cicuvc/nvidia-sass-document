"""SM90 functional controls. No timed observations or divergent execution groups."""
import struct

from semu.tests import named_barrier as named

probe = named.probe


def returned(mode):
    """Use an intervening converged reduction to order the 37-thread CTA.

    A fresh POPC seeds all warp results with 13 before each arrival. No
    read depends on a peer winning a scheduling race. This deliberately
    cannot show retention across an entire round without an intervening BAR.
    """
    if mode == "ARV":
        bar, live, early, final = "BAR.ARV 3, 64", 0x80202001, [13, 13], [13, 37]
    else:
        bar, live, early, final = "BAR.SCAN 3, 64, !P0", 0x90201301, [0, 13], [13, 19]
    seed = "BAR.RED.POPC 2, 0, P0"
    return [
        "ISETP.LT.AND P0, PT, R0, 13, PT", "ISETP.EQ.AND P1, PT, R1, 0, PT",
        seed, "@P1 " + bar, ("w0", "B2R.WARP R6", early), ("r0", "B2R.RESULT R6", early),
        seed, ("live", "B2R R6, 3", live), seed, "@!P1 " + bar,
        ("w1", "B2R.WARP R6", final), ("r1", "B2R.RESULT R6", final),
        "BAR.SYNC 2", ("done", "B2R R6, 3", 0)]


def full_cta(scan):
    """Expose target[5], accumulator[9] and all five arrival bits without a delay."""
    bar = "BAR.SCAN 3, 1024, PT" if scan else "BAR.ARV 3, 1024"
    # The first 31 warps can arrive in any order. Read the state only
    # after their contributions, then allow the last warp to complete.
    seed = "BAR.RED.POPC 2, 0, !P0"
    final = [32] * 31 + [992 if scan else 1024]
    return [
        "ISETP.LT.AND P0, PT, R1, 31, PT", "@P0 " + bar, seed,
        ("live", "B2R R6, 3", probe.state(int(scan), 1024, 992, 31)),
        seed, "@!P0 " + bar, ("warp", "B2R.WARP R6", final),
        ("result", "B2R.RESULT R6", final), "BAR.SYNC 2", ("done", "B2R R6, 3", 0)]


def controls():
    # Select existing controls by name. Do not include the delay loops in
    # blocking(), the split tests, the error cases or the flag-polling series.
    names = {"entry", "reuse", "two-live", "scan",
             *(f"arv-{i}" for i in range(16)), "arv-2w", "arv-3w", "arv-8w"}
    for name, nt, ops in probe.cases():
        if name in names:
            names.remove(name)
            yield name, nt, ops
    if names:
        raise AssertionError(f"missing converged controls {names}")
    for mode in ("SYNC", "POPC", "AND", "OR"):
        pairs = [(128, 128, k) for k in ([0] if mode == "SYNC" else [0, 2, 17, 96, 128])]
        pairs.append((128, 0, 17))
        if mode == "SYNC":
            pairs.append((37, 0, 0))
        if mode == "POPC":
            pairs.append((1024, 1024, 1024))
        for nt, target, positives in pairs:
            bar = (f"BAR.SYNC 3, {target}" if mode == "SYNC"
                   else f"BAR.RED.{mode} 3, {target}, P0")
            result = {"SYNC": nt, "POPC": positives, "AND": 0xffffffff * (positives == nt),
                      "OR": 0xffffffff * bool(positives)}[mode]
            yield f"released-{mode}-{nt}-{target}-{positives}", nt, [
                f"ISETP.LT.AND P0, PT, R0, {positives}, PT", bar,
                ("after", "B2R R6, 3", 0), *probe.result(result)]
    for mode in ("ARV", "SCAN"):
        yield "ordered-" + mode, 37, returned(mode)
        yield "full-" + mode, 1024, full_cta(mode == "SCAN")


def samples():
    for name, nt, ops in controls():
        code, launch, arena, reads = named.prepare(90, nt, ops)
        for index, (label, _, expected) in enumerate(reads):
            words = [expected[i // 32] if isinstance(expected, list) else expected for i in range(nt)]
            pos = arena.segments[0][0] + index * nt * 4
            struct.pack_into(f"<{nt}I", arena.expected, pos, *words)
        yield name, launch, code, arena, [label for label, _, _ in reads]
