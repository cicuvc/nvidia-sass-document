#!/usr/bin/env python3
"""CLI smoke test (CTest 'cli_smoke').

Runs the semu binary and asserts exit codes and output for the Phase 0 CLI
contract: --version, capability manifest, invalid command line, and empty /
missing module handling.  Exits 0 on success, 1 on any assertion failure.

Also hosts the Phase 7 round-3 CLI help golden gate: driving the `debug` REPL
must not advertise `--lane` as a memory-scope option, while the
breakpoint/watchpoint conditions help must keep the `--lane 0xMASK` lane mask.

Usage: cli_smoke_test.py <semu binary> <empty module fixture>
"""
import json
import pathlib
import subprocess
import sys

SMOKE = pathlib.Path(__file__).resolve().parents[2] / "tests" / "m2_smoke.cubin"


def run(binary, *args, input_text=None, pass_fds=()):
    return subprocess.run([str(binary), *map(str, args)], text=True,
                          capture_output=True, input=input_text, pass_fds=pass_fds)


def debug_help_golden(binary) -> int:
    """Phase 7 round-3 re-review golden gate.

    MemoryScope has no lane dimension (local is a per-warp window), so the
    user-visible debug help must not list `--lane N` as a `mem` scope option;
    the breakpoint/watchpoint conditions line must still document the lane
    mask (`--lane 0xMASK`).
    """
    p = run(binary, "debug", SMOKE, "k", "1", "32", input_text="help\nmem\nq\n")
    if p.returncode != 0:
        print(f"  FAIL  debug_help_golden: debug REPL rc={p.returncode} "
              f"(want 0)")
        print(f"       stderr={p.stderr[:300]!r}")
        return 1
    out, err = p.stdout, p.stderr
    mem_help = "\n".join(l for l in out.splitlines()
                         if l.strip().startswith("mem "))
    conds_help = "\n".join(l for l in out.splitlines()
                           if "conds:" in l)
    results = [
        ("mem scope help has no --lane",
         "--lane" not in mem_help, mem_help),
        ("mem usage (stderr) has no --lane", "--lane" not in err, err),
        ("conds help keeps lane mask", "--lane 0xMASK" in conds_help,
         conds_help),
        ("--lane appears only on the conds line",
         sum("--lane" in l for l in out.splitlines()) == 1,
         out.splitlines()[-6:]),
    ]
    failures = 0
    for name, ok, detail in results:
        print(("  ok  " if ok else "FAIL  ") + name)
        if not ok:
            failures += 1
            print(f"       {detail!r}")
    return 1 if failures else 0


def main() -> int:
    if len(sys.argv) != 3:
        print("usage: cli_smoke_test.py <semu binary> <empty module>",
              file=sys.stderr)
        return 2
    binary = pathlib.Path(sys.argv[1])
    empty = pathlib.Path(sys.argv[2])
    failures = 0

    def check(name, r, expect_code, *needles, stream="out"):
        nonlocal failures
        text = r.stdout if stream == "out" else r.stderr
        ok = r.returncode == expect_code and all(n in text for n in needles)
        print(("  ok  " if ok else "FAIL  ") + name)
        if not ok:
            failures += 1
            print(f"       rc={r.returncode} (want {expect_code})")
            print(f"       stdout={r.stdout[:200]!r}")
            print(f"       stderr={r.stderr[:200]!r}")

    print("cli: --version")
    check("version", run(binary, "--version"), 0,
          "semu 0.1.0", "error model: 1", "capability manifest: 1")

    print("cli: capability manifest")
    r = run(binary, "capability")
    check("summary", r, 0, "semu capability manifest v1", "1414 variants")
    check("full", run(binary, "capability", "--full"), 0, "decode-only")

    for arch, count in (("sm90", 1589), ("sm100", 1380), ("sm120", 1414)):
        r = run(binary, "capability", "--json", "--arch=" + arch)
        check(arch, r, 0, '"arch": "' + arch + '"')
        if r.returncode == 0:
            manifest = json.loads(r.stdout)
            if len(manifest["rows"]) != count or manifest["variants"] != count:
                print(f"FAIL  {arch} wrong capability row count")
                failures += 1
    check("invalid target", run(binary, "capability", "--arch=sm80", "--json"),
          2, "unknown architecture", stream="err")

    print("cli: invalid command line")
    check("unknown command", run(binary, "frobnicate"), 2,
          "unknown command", stream="err")
    check("no args", run(binary), 2, "usage: semu", stream="err")
    check("bad capability option", run(binary, "capability", "--nope"), 2,
          "unknown capability option", stream="err")

    check("group schedule requires mechanism",
          run(binary, "run", "--group-schedule=round-robin", empty, "k", "1", "1"),
          2, "require --mechanism", stream="err")
    check("icache latency requires mechanism",
          run(binary, "run", "--icache-miss-cycles=3", empty, "k", "1", "1"),
          2, "require --mechanism", stream="err")
    check("load delay requires mechanism",
          run(binary, "run", "--ldg-delay=0,0,12", empty, "k", "1", "1"),
          2, "require --mechanism", stream="err")
    for option in ("--clock-khz=0", "--group-schedule=invalid", "--icache-miss-cycles=-1",
                   "--ldg-delay=0,1", "--ldg-delay=0,1,-1", "--ldg-delay=1,1,1,1",
                   "--cluster=1,0,1"):
        check(option, run(binary, "run", "--mechanism", option, empty, "k", "1", "1"),
              2, "invalid option", stream="err")
    for delay in ("1,0,45", "0,1,45"):
        check(delay, run(binary, "run", "--mechanism", "--ldg-delay=" + delay,
                         empty, "k", "1", "32"), 2, "outside launch", stream="err")
    check("repeated warp", run(binary, "run", "--mechanism", "--ldg-delay=0,0,1",
                               "--ldg-delay=0,0,2", empty, "k", "1", "32"),
          2, "invalid option", stream="err")
    for schedule in ("target", "round-robin", "run-to-yield"):
        check(schedule, run(binary, "run", "--mechanism", "--group-schedule=" + schedule,
                            "--clock-khz=1500000", "--icache-miss-cycles=25", empty, "k", "1", "1"),
              1, "empty module", stream="err")

    print("cli: module argument validation")
    check("missing module", run(binary, "load", "/nonexistent/x.cubin"), 1,
          "cannot open module", stream="err")
    check("empty module", run(binary, "load", empty), 1,
          "empty module", "caused by", stream="err")
    check("missing arg", run(binary, "load"), 2, "'load' requires", stream="err")

    print("cli: debug REPL help golden (Phase 7 round 3)")
    # The profiler subscribes to the event stream even when the caller
    # only requests aggregate metrics. Preserve the JSON size distinction.
    for mode in ("--precise", "--fast", "--mechanism"):
        for raw in (False, True):
            extra = ["--l1tex"] if raw else []
            if mode == "--mechanism":
                extra += ["--issue-trace", "--icache-miss-cycles=11"]
            r = run(binary, "run", mode, "--summary", "--profile", *extra,
                    "--global=0000803f000000400000000000000000",
                    "--param-hex=0000000000000000080000000000000002000000",
                    SMOKE, "k", 1, 32)
            check(f"profile {mode} raw={raw}", r, 0, "0000803f00000040000040400000a040")
            if r.returncode == 0:
                result = json.loads(r.stdout)
                mnemonics = {event["mnemonic"] for event in result["profiler"]["aggregate"]}
                if not {"LDG", "STG"} <= mnemonics or ("memory_events" in result) != raw:
                    print(f"FAIL  {mode} profiler events {sorted(mnemonics)} raw={raw}")
                    failures += 1
                if mode == "--mechanism":
                    model = result["mechanism"]
                    cache = model["instruction_cache"]
                    waits = [issue["fetch_wait"] for issue in model["issues"] if issue["fetch"] == "miss"]
                    if waits != [11, 11] or cache["misses"] != 2 or cache["wait_cycles"] != sum(waits):
                        print(f"FAIL  instruction fetch wait {waits} cache={cache}")
                        failures += 1

    if sys.platform.startswith("linux"):
        sys.path.insert(0, str(SMOKE.parents[1]))
        from semu.tools import shared_image

        with shared_image.create() as image:
            fd = image.fileno()
            image.write(bytes.fromhex("0000803f000000400000000000000000"))
            image.flush()

            def mapped(*args):
                return run(binary, "run", "--summary", f"--global-shared-fd={fd}",
                           *args, "--param-hex=0000000000000000080000000000000002000000",
                           SMOKE, "k", 1, 32, pass_fds=(fd,))

            check("unsealed global", mapped(), 2, "invalid option", stream="err")
            shared_image.seal_extent(image)
            check("conflicting global", mapped("--global=00"), 2, "invalid option", stream="err")
            check("conflicting output", mapped("--global-out=/dev/null"), 2, "requires run", stream="err")
            result = mapped()
            check("mapped global", result, 0, "architecture")
            image.seek(0)
            if image.read().hex() != "0000803f00000040000040400000a040":
                print("FAIL  missing stores in the mapped image")
                failures += 1

    failures += debug_help_golden(binary)

    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
