"""Offline contract tests for the portable B200 collector. Never initialize CUDA."""
import argparse
from contextlib import redirect_stdout
import csv
import gzip
import io
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from semu.tools.b200 import analyze, barriers, build, collect, driver  # noqa: E402
from semu.tools.b200.archive import Bundle, encode  # noqa: E402
from semu.tools.triton_replay import replay  # noqa: E402


def raises(error, func, *args):
    try:
        func(*args)
    except error:
        return
    raise AssertionError(f"{func.__name__} did not raise {error}")


def clock_data(defer, after=30):
    # Cross the 32-bit wrap. Only the deferred MOV can advance early.
    base = 2**32 - 20
    late = 1000
    a, b = (15, after) if defer else (1010, 1030)
    w0 = struct.pack("<4I", base, (base+a) % 2**32, (base+b) % 2**32, 0)
    w1 = struct.pack("<4I", late-20, late-5, late+10, 0)
    return w0 * 32 + w1 * 32


def prepare(root, cli):
    builder = build.Builder(root)
    key, nt, ops = next(barriers.probe.cases())
    expected = [(k, [v]*nt) for k, _, v in (op for op in ops if isinstance(op, tuple))]
    barriers.reads(builder, "smoke", key, nt, ops, expected)
    for d in (0, 1):
        text = barriers.pc_source("MOV R14, R3;[7:7:{}:8:0]", d)
        barriers.timed(builder, "issue", f"mov-{d}", text, "issue", defer=d, op="mov",
                       prediction="fixed", gb202=[bool(d)] * 2)
    test = next(x for x in barriers.interlock.TESTS if x[0] == "B2R.RESULT")
    ops = barriers.interlock_ops(test, "RED.POPC.DEFER_BLOCKING", helper="RED.POPC")
    barriers.reads(builder, "interlock", "red", 64, ops, kind="interlock", bar="RED.POPC.DEFER_BLOCKING")
    ops = barriers.service_ops("live", False, 4, 40)
    barriers.reads(builder, "service", "live", 64, ops, kind="service", word=0x80202001)
    ops = barriers.turnover_ops(False, 124, 8)
    barriers.reads(builder, "turnover", "test", 96, ops, kind="turnover")
    barriers.reads(builder, "fault", "off", 32, ["MOV32I R7, 0", "@!PT R2B 0, R7",
                   ("bar", "B2R R6, 0", None)], kind="fault", repeats=1, error=715)
    builder.verify_cpu(cli, 1, ["precise"])
    path = root / "kit.pyz"
    builder.write(path, ["precise"])
    subprocess.run([sys.executable, "-I", str(path), "check"], check=True, capture_output=True)
    return Bundle(path)


def protocol(root, bundle, cli):
    # Synthetic messages are confined to this tempdir. The production app
    # has no test device switch or way to bypass hardware selection.
    device = dict(name="B200 CPU test double", cc=[10, 0])
    args = SimpleNamespace(device=0, timeout=3, seconds=10, suite=["smoke", "issue"],
                           out=root / "out.jsonl", match="", repeat=2, allow_faults=False,
                           resume=False, cmd="run", csv=root / "table.csv", extract=root / "data",
                           trial=1, b2r=root / "b2r.jsonl.gz", trials=root / "trials.csv")
    calls = []

    def simulated(program, request, deadline, timeout):
        yield dict(type="device", info=device)
        for name in request["ids"]:
            calls.append(name)
            yield dict(type="start", id=name)
            case = bundle.cases[name]
            count = request["repeat"] or case["repeats"]
            _, before, ref = bundle.payload(case)
            if name == "fault/off":
                yield dict(type="case", id=name, count=0, seconds=1, error="test fault",
                           cuda=715, op="cuCtxSynchronize")
                return
            if case["kind"] == "issue":
                off, size = case["launch"]["segments"][0]
                ref = before[:off] + clock_data(case["meta"]["defer"]) + before[off+size:]
            yield dict(type="case", id=name, count=count, seconds=1, **analyze.pack(ref * count))

    deadline = time.monotonic() + 30
    ids = collect.selection(bundle, args)
    assert ids == ["smoke/entry", "issue/mov-0", "issue/mov-1"]
    with patch.object(collect, "events", simulated):
        assert collect.capture(bundle, args, ids[:1], deadline) == 0
        raises(ValueError, collect.capture, bundle, args, ids, deadline)
        with args.out.open("ab") as f:
            f.write(b'{"type":"interr')
        args.resume = True
        assert collect.capture(bundle, args, ids, deadline) == 0
        assert calls == ids and len(list(root.glob("*.partial-*"))) == 1
        raises(ValueError, collect.prior, args.out, bundle, dict(device, driver=1))
        analyze.report(bundle, args, set(ids))
        with args.csv.open() as f:
            rows = list(csv.DictReader(f))
        assert rows[0]["status"] == "match" and rows[2]["observed"] == "fixed"
        assert rows[1]["arrival"] == "1000.0" and rows[2]["early_after"] == "2"
        with args.trials.open() as f:
            assert len(list(csv.DictReader(f))) == 4
        with gzip.open(args.b2r) as f:
            assert len([json.loads(line) for line in f]) == 8
        replay(cli, args.extract / "smoke/entry")
        args.suite = ["fault"]
        raises(ValueError, collect.selection, bundle, args)
        args.allow_faults, args.repeat, args.resume = True, None, False
        args.out = root / "fault.jsonl"
        assert collect.capture(bundle, args, collect.selection(bundle, args), deadline) == 0
        assert calls[-3:] == ["smoke/entry", "fault/off", "smoke/entry"]
        case = bundle.cases["fault/off"]
        fault = list(analyze.records(args.out, bundle.digest))[1]
        assert fault["status"] == "expected_fault"
        fault["op"] = "cuModuleLoadData"
        assert analyze.evaluate(case, fault, b"", None)["status"] == "error"
    assert not collect.is_b200(dict(name="RTX 5090", cc=[12, 0]))
    assert not collect.is_b200(dict(name="B200", cc=[10, 3]))


def checks(root, bundle):
    case = bundle.cases["issue/mov-1"]
    assert analyze.window(case, clock_data(1, 1100))["different_gb202"] == 1
    assert "invalid" in analyze.window(case, bytes(1024))
    # A new layout is useful evidence. Do not reject it as a timing outlier
    # or report the arithmetic average of two different state words.
    case = bundle.cases["service/live"]
    _, before, _ = bundle.payload(case)
    start, length = case["launch"]["segments"][0]
    full = bytearray()
    for word in (0x80202001, 0x80202005):
        data = b"".join(struct.pack("<64I", *([i*15] * 64)) + struct.pack("<64I", *([word]*64))
                        for i in range(40))
        full += before[:start] + data + before[start+length:]
    row = analyze.evaluate(case, dict(id=case["id"], count=2, **analyze.pack(full)), before, None)
    assert row["status"] == "state_difference" and row["different_state"] == 1
    assert row["word_w0"] == 0x80202001 and row["word_w0_distinct"] == 2
    image = struct.pack("<QQQ", 128, 0, 123)
    assert struct.unpack("<QQQ", driver.relocate(image, [0, 8], 2**40)) == (2**40 + 128, 0, 123)
    packed = dict(id="damaged", count=1, **analyze.pack(image))
    packed["sha256"] = "0" * 64
    raises(ValueError, analyze.unpack, packed, len(image))
    case = bundle.cases["smoke/entry"]
    _, before, ref = bundle.payload(case)
    diff = analyze.evaluate(case, dict(id=case["id"], count=1, **analyze.pack(before)), before, ref)
    assert diff["status"] == "different" and "tid=0" in diff["where"]
    # A deliberately silent subprocess tests the wall-clock watchdog.
    script = root / "no_progress.py"
    script.write_bytes(b"import sys,time\nsys.stdin.read()\ntime.sleep(30)\n")
    raises(TimeoutError, list, collect.events(script, {}, time.monotonic()+5, 0.2))
    raises(collect.BudgetExpired, list, collect.events(script, {}, time.monotonic()+0.2, 5))
    script.write_bytes(b"print(" + repr(encode(dict(type="ready")).decode()).encode() + b")\n")
    assert list(collect.events(script, {}, time.monotonic()+5, 3)) == [dict(type="ready")]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cli", type=Path, default=ROOT / "semu/build/cli/semu")
    args = p.parse_args()
    with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
        root = Path(tmp)
        bundle = prepare(root, args.cli)
        try:
            protocol(root, bundle, args.cli)
            checks(root, bundle)
        finally:
            bundle.zip.close()
    print("B200 kit: CPU preflight, integrity, timing, timeout, recovery and replay passed")


if __name__ == "__main__":
    main()
