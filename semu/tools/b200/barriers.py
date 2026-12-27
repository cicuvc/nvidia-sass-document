"""Generate SM100 controls without assuming that SM120 issue timing carries over."""
import csv
import json
import struct

from semu.tests.named_barrier import DATA, ROOT, prepare as assemble_reads, probe, retention, state_cases
from semu.tools.gen_isa import barrier_fixed_issue
from semu.tools.triton_replay import Arena, Launch
from assembler import assemble, create_matcher, parse_kernel
from assembler.sass_cfg import instruction_layout
from assembler.sass_matcher import MatchError
# named_barrier adds the original probe directory to the import path.
import probe_b2r_interlock as interlock
import probe_sm120_bar_classes as classes
import probe_sm120_barwait as controls


def reads(builder, suite, name, nt, ops, expected=None, initial=None, *, kind="exact",
          repeats=8, flags=None, **meta):
    if not builder.wants(suite, name):
        return
    code, desc, arena, items = assemble_reads(100, nt, ops, initial)
    labels = [key for key, _, _ in items]
    off, size = arena.segments[0]
    if size < 4 * nt * len(labels):
        raise ValueError(f"{name}: output buffer too small")
    if expected is not None:
        if labels != [key for key, _ in expected]:
            raise ValueError(f"{name}: mismatched read order")
        if flags is not None:
            arena.expected[off:off + size] = flags
        for i, (_, words) in enumerate(expected):
            struct.pack_into(f"<{nt}I", arena.expected, off + i * nt * 4, *words)
    builder.add(suite, name, desc, code, arena.before, arena.expected if expected else None,
                kind=kind, reads=labels, repeats=repeats, **meta)


def bounded(ops):
    """Bound every retention poll. Report exhaustion separately, even on last-try success."""
    result = ["MOV R15, RZ"]
    index = 0
    for op in ops:
        if isinstance(op, str) and op.startswith(("#def_label(wait_", "#def_label(observe)")):
            result.append("MOV32I R14, 4096")
        if isinstance(op, str) and op.startswith(("@P6 BRA #label(wait_", "@P6 BRA #label(observe)")):
            index += 1
            result += ["IADD3 R14, R14, -1, RZ", "ISETP.NE.AND P6, PT, R14, RZ, P6", op,
                       "ISETP.EQ.AND P6, PT, R14, RZ, PT", f"@P6 MOV32I R15, {index}"]
        else:
            result.append(op)
    if not index:
        raise ValueError("no retention poll found")
    return result + [("poll_limit", "MOV R6, R15", 0)]


def state(builder):
    converged = {key for key, _, _ in probe.cases()}
    smoke = {"entry", "arv-3", "POPC-17", "scan", "two-live", "tail-first", "OR-2"}
    for arch, name, nt, ops, expected, initial in state_cases():
        if arch != 120:
            continue
        flags = None
        if initial is not None:
            name = name.translate(str.maketrans("", "", " ()'")).replace(",", "-")
            ops = bounded(ops)
            expected = [*expected, ("poll_limit", (0,) * nt)]
            # Include the phase flags in the guard check. Only a published
            # flag at lane zero of each warp may change.
            flags = bytearray(initial)
            for op in ops:
                if isinstance(op, str) and op.startswith("@P5 STG.E.STRONG.GPU"):
                    address = int(op.split("+")[1].split("]")[0])
                    observers = name.endswith("-active") and address == retention.FLAG_BASE + 2 * 512
                    for warp in range(2 if observers else 0, 4):
                        struct.pack_into("<I", flags, address + 128 * warp, 1)
            suite = "retention"
        elif name in converged:
            suite = "smoke" if name in smoke else "state"
        elif name.startswith("return-"):
            suite = "retention"
        elif name.startswith(("SYNC-same-pc", "SYNC-guard")):
            # B200 returned all three sets of split-group observations.
            # Keep blocking controls isolated in case a peer misses a round.
            if name.endswith("-5"):
                reads(builder, "fault", name, nt, ops, expected, kind="exact", repeats=1)
            continue
        else:
            suite = "split"
        origin = "GA100+GB202" if name in converged else "GB202"
        reads(builder, suite, name, nt, ops, expected, initial, flags=flags, origin=origin)
    for label, op in (("r2b", "R2B"), ("warp", "R2B.WARP"), ("off", "@!PT R2B")):
        ops = ["BAR.SYNC 0", "MOV32I R7, 0", f"{op} 0, R7",
               ("bar", "B2R R6, 0", None), ("warp", "B2R.WARP R6", None)]
        reads(builder, "fault", label, 32, ops, kind="fault", repeats=1, error=715)
    for label, count in (("imm", "65"), ("gpr", "R7")):
        # Nonblocking ARV avoids stranding a waiter if the count is rounded.
        ops = ["BAR.SYNC 2", "MOV32I R7, 95", "ISETP.LT.AND P0, PT, R0, 5, PT",
               f"@P0 BAR.ARV 3, {count}", "BAR.SYNC 2", ("live", "B2R R6, 3", None)]
        reads(builder, "fault", "unaligned-" + label, 128, ops, kind="fault", repeats=1, error=715)


def interlock_ops(test, mode, delay=128, helper="ARV"):
    """One intact test warp and one late helper. Never split a blocking arrival."""
    name, instr, wr, rd = test
    req = "0" if 0 in (wr, rd) else ""
    capture = "UR12" if name in ("UIADD3", "UMOV") else "R8"
    operand = ", P3" if mode.startswith("RED") else ""
    ops = ["#pragma SHARED(1024)", "MOV32I R7, 4", "MOV32I R8, 0xabcd",
           "MOV32I R9, 0x3f800000", "UMOV UR8, 42",
           "ISETP.EQ.AND P1, PT, R0, 0, PT", "@P1 STS [RZ], R9;[7:1:{}:8:1]",
           "ISETP.GE.AND P2, PT, R0, 32, PT", "ISETP.LT.AND P3, PT, R0, 17, PT"]
    regs = dict(base=10, pre=12, post=14, used=16, result=18, value=20,
                helper=22, live3=24, live4=25, next4=26, prior=27, helper_result=28)
    ops += [f"MOV R{r}, RZ" for r in regs.values()]
    # Seed both result registers with 1. A stale read must be distinguishable
    # from the completed SYNC (64) or the second POPC (17).
    ops += ["BAR.RED.POPC 2, 64, P1;[7:7:{1}:13:1]", "@P2 BRA #label(helper)",
            "CS2R {R10,R11}, SR_CLOCKLO", f"BAR.{mode} 3, 64{operand};[7:7:{{}}:10:0]",
            "CS2R {R12,R13}, SR_CLOCKLO;[7:7:{}:8:0]",
            f"{instr};[{wr}:{rd}:{{}}:8:0]", "CS2R {R14,R15}, SR_CLOCKLO;[7:7:{}:8:0]",
            f"MOV R20, {capture};[7:7:{{{req}}}:8:0]", "CS2R {R16,R17}, SR_CLOCKLO",
            "B2R.RESULT R18;[0:7:{}:8:1]", "NOP;[7:7:{0}:8:1]"]
    if name == "LDC":
        ops += ["MOV R20, RZ"]  # Discard the raw device pointer after the timed use.
    if name not in ("BAR.ARV", "BAR.reg", "BAR.reg.rd"):
        ops += ["BAR.ARV 4, 64"]
    ops += ["BRA #label(done)", "#def_label(helper)", *(["NOP"] * delay),
            "B2R R24, 3;[0:7:{}:8:1]", "B2R R25, 4;[1:7:{}:8:1]",
            "B2R.RESULT R27;[2:7:{}:8:1]", "CS2R {R22,R23}, SR_CLOCKLO;[7:7:{0,1,2}:8:0]",
            f"BAR.{helper} 3, 64{operand}", "B2R.RESULT R28;[0:7:{}:8:1]", "NOP;[7:7:{0}:8:1]",
            *(["NOP"] * 96), "B2R R26, 4;[0:7:{}:8:1]", "NOP;[7:7:{0}:8:1]",
            "BAR.ARV 4, 64", "#def_label(done)", "BAR.SYNC 2",
            ("end3", "B2R R6, 3", 0), ("end4", "B2R R6, 4", 0)]
    return ops + [(label, f"MOV R6, R{reg}", None) for label, reg in regs.items()]


def sample_stream(form, serial, gap, samples):
    ops, snapshots = [], []
    inst = {"live": "B2R R{}, 3", "idle": "B2R R{}, 3", "result": "B2R.RESULT R{}",
            "warp": "B2R.WARP R{}"}[form]
    for i in range(samples):
        reg = 32 + 4 * i
        ops += [f"CS2R {{R{reg},R{reg+1}}}, SR_CLOCKLO;[7:7:{{}}:{gap}:1]",
                inst.format(reg + 2) + f";[{i % 6}:7:{{}}:{gap}:1]"]
        if serial:
            ops.append(f"NOP;[7:7:{{{i % 6}}}:2:1]")
        snapshots += [(f"t{i}", f"MOV R6, R{reg}", None), (f"v{i}", f"MOV R6, R{reg+2}", None)]
    ops += ["NOP;[7:7:{0,1,2,3,4,5}:13:1]"]
    return ops, snapshots


def service_ops(form, serial, gap, samples):
    # The one-warp controls start with a known result of 17. The two-warp
    # experiment reads a live ID from both warps and completes it afterwards.
    if form == "live":
        ops = ["ISETP.EQ.AND P0, PT, R1, RZ, PT", "@P0 BAR.ARV 3, 64", "BAR.SYNC 2"]
    else:
        ops = ["ISETP.LT.AND P0, PT, R0, 17, PT", "BAR.RED.POPC 3, 32, P0"]
    stream, snapshots = sample_stream(form, serial, gap, samples)
    ops += stream
    if form == "live":
        ops += ["BAR.SYNC 2", "@!P0 BAR.ARV 3, 64", "BAR.SYNC 2"]
    return ops + snapshots


def burst_stream(form, count):
    """Five bursts. Time the last issue and the subsequent drain separately."""
    ops, snapshots = [], []
    for group in range(5):
        r = 8 + 4 * group
        ops.append(f"CS2R {{R{r},R{r+1}}}, SR_CLOCKLO;[7:7:{{0,1,2,3,4,5}}:2:1]")
        for i in range(count):
            inst = f"B2R R{32+i}, 3" if form == "idle" else f"B2R.RESULT R{32+i}"
            ops.append(inst + f";[{i%6}:7:{{}}:2:1]")
        ops.append(f"CS2R {{R{r+2},R{r+3}}}, SR_CLOCKLO;[7:7:{{}}:2:1]")
        for i in range(2):
            snapshots.append((f"t{2*group+i}", f"MOV R6, R{r+2*i}", None))
    ops.append("NOP;[7:7:{0,1,2,3,4,5}:13:1]")
    snapshots.extend((f"v{i}", f"MOV R6, R{32+i}", None) for i in range(count))
    return ops, snapshots


def extended_service(builder):
    # W4 shares W0's SMSP. With eight active warps all four SMSPs
    # have two streams. Seed each warp independently of the timed reads.
    for warps in (1, 2, 4, 5, 8):
        nt = 32 * warps
        start = ["ISETP.LT.AND P0, PT, R0, 17, PT", f"BAR.RED.POPC 3, {nt}, P0"]

        def add(form, suffix, stream, serial, gap, **extra):
            ops, snapshots = stream
            reads(builder, "service", f"warps{warps}-{form}-{suffix}", nt,
                  start + ops + snapshots, kind="service", repeats=8, form=form,
                  serial=serial, gap=gap, word=0 if form == "idle" else 17, **extra)

        for gap in range(1, 8) if warps == 1 else (2, 4):
            for serial in (False, True):
                for form in ("idle", "result") if gap == 2 else ("idle",):
                    add(form, f"serial{int(serial)}-w{gap}", sample_stream(form, serial, gap, 40),
                        serial, gap)
        if warps == 2:
            continue
        lengths = (*range(1, 9), 12, 16, 32, 48, 64) if warps == 1 else (1, 4, 8, 32, 64)
        for n in lengths:
            for form in ("idle", "result") if n in (1, 8, 32, 64) else ("idle",):
                add(form, f"n{n}", burst_stream(form, n), False, 2, count=n)


def turnover_ops(serial, delay, gap):
    """W2 watches the same ID go from SYNC to POPC without contributing."""
    stream, snapshots = sample_stream("live", serial, 4, 48)
    regs = dict(pre=10, post=12, first=14, second=15, h0=16, h1=18, live0=20, live1=21,
                observer=22, end=23)
    # W0/W1 skip the sampler. Define unused slots before the initial rendezvous
    # so the full per-lane dump never includes launch residue.
    init = [f"MOV R{r}, RZ" for r in (*regs.values(), *range(32, 224, 2))]
    ops = [*init, "ISETP.EQ.AND P0, PT, R1, 1, PT", "ISETP.EQ.AND P1, PT, R1, 2, PT",
           "ISETP.LT.AND P2, PT, R0, 19, PT", "ISETP.LT.AND P3, PT, R0, 17, PT",
           "BAR.RED.POPC 2, 96, P2", "@P1 BRA #label(observer)", "@P0 BRA #label(helper)",
           "CS2R {R10,R11}, SR_CLOCKLO", "BAR.SYNC 3, 64", "B2R.RESULT R14;[0:7:{}:8:1]",
           "CS2R {R12,R13}, SR_CLOCKLO;[7:7:{0}:8:1]", *(["NOP"] * gap),
           "BAR.RED.POPC 3, 64, P3", "B2R.RESULT R15;[0:7:{}:8:1]",
           "NOP;[7:7:{0}:8:1]", "BRA #label(done)",
           "#def_label(helper)", *(["NOP"] * delay),
           "B2R R20, 3;[0:7:{}:8:1]", "CS2R {R16,R17}, SR_CLOCKLO;[7:7:{0}:8:1]",
           "BAR.ARV 3, 64", "B2R.RESULT R14;[0:7:{}:8:1]", "NOP;[7:7:{0}:8:1]",
           *(["NOP"] * 24), "B2R R21, 3;[0:7:{}:8:1]",
           "CS2R {R18,R19}, SR_CLOCKLO;[7:7:{0}:8:1]", "BAR.RED.POPC 3, 64, P3",
           "B2R.RESULT R15;[0:7:{}:8:1]", "NOP;[7:7:{0}:8:1]", "BRA #label(done)",
           "#def_label(observer)", *(["NOP"] * (90 if serial else 112)), *stream,
           "B2R.RESULT R22;[0:7:{}:8:1]", "NOP;[7:7:{0}:8:1]",
           "#def_label(done)", "BAR.SYNC 2", "B2R R23, 3;[0:7:{}:8:1]", "NOP;[7:7:{0}:8:1]"]
    return ops + [(name, f"MOV R6, R{r}", None) for name, r in regs.items()] + snapshots


def timing(builder):
    for test in interlock.TESTS:
        name = test[0]
        pairs = [(mode, "ARV") for mode in ("ARV", "SYNC", "SYNC.DEFER_BLOCKING")]
        if name in ("MOV", "UMOV", "B2R.WARP", "B2R.RESULT", "B2R.live", "BAR.off"):
            pairs += [("SYNC", "SYNC"), ("SYNC.DEFER_BLOCKING", "SYNC"),
                      ("RED.POPC", "RED.POPC"), ("RED.POPC.DEFER_BLOCKING", "RED.POPC")]
        for mode, helper in pairs:
            reads(builder, "interlock", f"{mode}-{helper}-{name}", 64,
                  interlock_ops(test, mode, helper=helper), kind="interlock", repeats=24,
                  op=name, bar=mode, helper=helper)
    for form, value in (("idle", 0), ("result", 17), ("warp", 17), ("live", 0x80202001)):
        for serial in (True, False):
            for gap in (2, 4, 8):
                nt = 64 if form == "live" else 32
                ops = service_ops(form, serial, gap, 40)
                reads(builder, "service", f"{form}-serial{int(serial)}-w{gap}", nt, ops,
                      kind="service", repeats=16, form=form, serial=serial, gap=gap, word=value)
    for serial in (False, True):
        for delay in (120, 124, 128):
            for gap in (0, 8):
                name = f"serial{int(serial)}-delay{delay}-gap{gap}"
                reads(builder, "turnover", name, 96, turnover_ops(serial, delay, gap),
                      kind="turnover", repeats=16, serial=serial, delay=delay, gap=gap)


def rows(path):
    with (DATA.parent / path).open() as f:
        yield from csv.DictReader(f)


def pc_source(op, defer, gap=10, eg=0, direct=False):
    # SM100 lacks SM120's two-register MOV. Only replace the three
    # initializers. Never change an instruction under test to make it compile.
    source = classes.pc_source(op, defer, gap, eg, timed=True, direct=direct)
    for r in (4, 6, 8):
        line = f" MOV.64 {{R{r},R{r+1}}}, {{RZ,RZ}};[7:7:{{}}:8:0]"
        if source.count(line) != 1:
            raise ValueError("expected a single MOV.64 initializer")
        source = source.replace(line, "\n".join(f" MOV R{i}, RZ;[7:7:{{}}:8:0]" for i in (r, r+1)))
    return source


def timed(builder, suite, name, text, kind, **meta):
    if not builder.wants(suite, name):
        return
    code = assemble(text, arch="sm100", strict_deps=True)
    arena = Arena()
    offset = arena.buffer(b"\xcd" * 1024).offset
    desc = Launch(100, "_Z3bar" if kind == "control" else "_Z6bar_pc",
                  (1, 1, 1), (64, 1, 1), (1, 1, 1), 0, struct.pack("<Q", offset).hex(),
                  arena.segments, len(arena.before))
    builder.add(suite, name, desc, code, arena.before, None, kind=kind, repeats=16, **meta)


def ctl(text):
    return int(text[1:].removesuffix("EG")), int(text.endswith("EG"))


# Cover the remaining SM100 COUPLED_EMULATABLE mnemonics beside HMMA/DFMA.
# None of these shadow destinations are read by the timing epilogue.
ADDITIONAL = {
    "dadd": "DADD {R14,R15}, {R6,R7}, {R8,R9};[2:7:{}:8:0]",
    "dmul": "DMUL {R14,R15}, {R6,R7}, {R8,R9};[2:7:{}:8:0]",
    "clmad": "CLMAD.LO {R14,R15}, {R4,R5}, {R6,R7}, {R8,R9};[2:7:{}:8:0]",
    "dsetp": "DSETP.LT.AND P2, P3, {R6,R7}, {R8,R9}, PT;[2:7:{}:8:0]",
    "dmma": "DMMA.884 {R20,R21,R22,R23}, {R4,R5}, {R6,R7}, {RZ,RZ,RZ,RZ};[2:7:{}:8:0]",
    "imma": ("IMMA.16816.U8.U8 {R20,R21,R22,R23}, {R4,R5}.ROW, R6.COL, "
             "{RZ,RZ,RZ,RZ}, !UPT;[7:7:{}:8:0]"),
}


def windows(builder):
    # Keep the original names, EG bits and SM120 observations, including
    # fully predicate-masked controls. Do not transfer NCU wait-PC labels.
    ops = {k: f"{x};[{w}:{r}:{{}}:8:0]" for k, x, w, r in classes.ops()}
    matcher = create_matcher(ROOT / "sm100.json")
    profile = json.loads((ROOT / "assembler/targets/sm120/scheduling.json").read_text())
    overrides = profile["mio_issue_overrides"]
    clocks = {}
    for row in rows("bar_defer_5090/clocks.csv"):
        name, defer = row["name"], int(row["defer"])
        clocks[name, defer] = [row["early_" + p] == row["samples"] for p in ("before", "after")]
    if set(clocks) != {(k, d) for k in ops for d in (0, 1)}:
        raise ValueError("incomplete SM120 clock controls")
    covered = set()
    for name, op in {**ops, **ADDITIONAL}.items():
        text = pc_source(op, 0)
        instructions, labels = instruction_layout(parse_kernel(text).instructions)
        try:
            variant = matcher.match(instructions[labels["after"]-1]).variant
        except MatchError as exc:
            if name in ADDITIONAL:
                raise
            builder.excluded[name] = str(exc)
            continue
        kind = variant["properties"]["INSTRUCTION_TYPE"]
        if kind == "INST_TYPE_COUPLED_EMULATABLE":
            covered.add(variant["mnemonic"])
        fixed = barrier_fixed_issue(100, variant["mnemonic"], kind, overrides)
        for defer in (0, 1):
            comparison = {"gb202": clocks[name, defer]} if name in ops else {}
            timed(builder, "issue", f"{name}-{defer}", pc_source(op, defer), "issue",
                  op=name, defer=defer, instruction=op, variant=variant["class"],
                  isa_type=kind, prediction="fixed" if fixed else "mio", **comparison)
    emulatable = {v["mnemonic"] for v in matcher.db["variants"]
                  if v["properties"].get("INSTRUCTION_TYPE") == "INST_TYPE_COUPLED_EMULATABLE"}
    if covered != emulatable:
        raise ValueError(f"missing SM100 issue coverage: {emulatable - covered}")
    for row in rows("bar_defer_5090/direct_umov.csv"):
        gap, eg = int(row["stall"]), int(row["eg"])
        text = pc_source("UMOV UR14, UR9;[7:7:{}:8:0]", 1, gap, eg, direct=True)
        early = [row["early_" + p] == row["samples"] for p in ("first", "second")]
        timed(builder, "issue", f"direct-{gap}-{eg}", text, "issue",
              op="direct", defer=1, gap=gap, eg=eg, gb202=early)
    for row in rows("bar_defer_5090/boundary.csv"):
        op, defer, gap, eg = (row[k] for k in ("name", "defer", "stall", "eg"))
        if gap == "10":  # Already covered by clocks.csv.
            continue
        text = pc_source(ops[op], int(defer), int(gap), int(eg))
        timed(builder, "issue", f"boundary-{op}-{defer}-{gap}-{eg}", text, "issue",
              op=op, defer=int(defer), gap=int(gap), eg=int(eg))
    for i, row in enumerate(rows("barwait_controls_5090.csv")):
        gap, eg = ctl(row["bar"])
        mid = tuple(ctl(w) for w in row["middle"].split("+") if w != "-")
        post = ctl(row["op_ctl"]) if row["op_ctl"] != "-" else (8, 0)
        op = row["op"]
        text = controls.source(op, gap, int(row["defer"]), eg, *post, mid)
        timed(builder, "controls", f"{i:04}-{op}", text, "control",
              op=op, defer=int(row["defer"]), bar=row["bar"], middle=row["middle"],
              op_ctl=row["op_ctl"], gb202=[row[k] == row["samples"] for k in ("early", "old")])
    for i, row in enumerate(rows("barwait_chains_5090.csv")):
        n, eg, defer, op = int(row["adds"]), int(row["eg"]), int(row["defer"]), row["tail"]
        text = controls.source(op, 10, defer, eg, 8, eg, chain=n)
        timed(builder, "controls", f"chain-{i:02}-{op}", text, "control",
              op=op, defer=defer, eg=eg, adds=n, gb202=[row["early"] == row["samples"], False])


def prepare(builder):
    state(builder)
    timing(builder)
    windows(builder)
