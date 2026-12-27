"""Capture synthetic SM100 experiments on one B200. No network or compiler required."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
from queue import Empty, Queue
import re
import subprocess
import sys
from threading import Thread
import time

from . import analyze
from .archive import Bundle, encode


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def send(**event):
    print(encode(event).decode(), flush=True)


def worker():
    # Only the child touches CUDA. A launch failure ends this process.
    from .driver import CudaError, Driver
    request = json.load(sys.stdin)
    gpu = Driver(request["device"])
    send(type="device", info=gpu.info)
    if not request["ids"]:
        return
    if gpu.info != request["info"] or not is_b200(gpu.info):
        raise ValueError("device changed between preflight and worker")
    bundle = Bundle()
    if request["bundle"] != bundle.digest:
        raise ValueError("bundle changed between preflight and worker")
    gpu.start()
    for name in request["ids"]:
        case = bundle.cases[name]
        if case["suite"] == "fault" and not request["faults"]:
            raise ValueError("fault launch requires explicit opt-in")
        send(type="start", id=name)
        code, before, _ = bundle.payload(case)
        count = request["repeat"] or case["repeats"]
        start = time.monotonic()
        try:
            raw = gpu.run(case, code, before, count)
        except CudaError as error:
            send(type="case", id=name, seconds=time.monotonic()-start, count=0,
                 error=str(error), op=error.op, cuda=error.code)
            return
        send(type="case", id=name, seconds=time.monotonic()-start, count=count, **analyze.pack(raw))
    gpu.close()


def is_b200(info):
    return info["cc"] == [10, 0] and "B200" in info["name"].upper()


class BudgetExpired(Exception):
    pass


def events(program, request, deadline, timeout):
    """Bound both context creation and time to the next complete case."""
    q = Queue()
    proc = subprocess.Popen([sys.executable, "-u", str(program), "_worker"],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            start_new_session=True)

    def read():
        for line in proc.stdout:
            q.put(line)
        q.put(None)

    thread = Thread(target=read, daemon=True)
    thread.start()
    try:
        proc.stdin.write(encode(request))
        proc.stdin.close()
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise BudgetExpired
            try:
                line = q.get(timeout=min(timeout, remaining))
            except Empty:
                if time.monotonic() >= deadline:
                    raise BudgetExpired from None
                raise TimeoutError(f"no progress from CUDA worker for {timeout:g}s") from None
            if line is None:
                status = proc.wait(timeout=2)
                if status:
                    raise RuntimeError(f"worker exited with status {status}")
                return
            yield json.loads(line)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=3)
        thread.join(timeout=1)
        proc.stdout.close()
        proc.stdin.close()


def device_info(bundle, ordinal, deadline, timeout):
    request = dict(device=ordinal, ids=[])
    messages = list(events(bundle.path, request, deadline, timeout))
    if len(messages) != 1 or messages[0]["type"] != "device":
        raise RuntimeError("missing device preflight")
    info = messages[0]["info"]
    print(info, flush=True)
    if not is_b200(info):
        raise ValueError(f"expected a B200 (sm_100) at CUDA ordinal {ordinal}, no launch issued")
    return info


def append(f, row):
    f.write(encode(row) + b"\n")
    f.flush()
    os.fsync(f.fileno())


def prior(path, bundle, info):
    rows = analyze.records(path, bundle.digest)
    if next(rows)["device"] != info:
        raise ValueError("refusing to mix results from different devices or drivers")
    done = set()
    for row in rows:
        case = bundle.cases[row["id"]]
        if "payload" in row:
            analyze.unpack(row, len(bundle.blob(case["initial"])))
        if row["status"] != "error":
            done.add(row["id"])
    # If power was lost inside the last write, retain that fragment outside
    # the append stream. Complete records have already been verified above.
    with path.open("rb+") as f:
        length = f.seek(0, os.SEEK_END)
        f.seek(-1, os.SEEK_END)
        if f.read(1) != b"\n":
            pos = length
            while pos:
                n = min(pos, 65536)
                pos -= n
                f.seek(pos)
                i = f.read(n).rfind(b"\n")
                if i >= 0:
                    end = pos + i + 1
                    f.seek(end)
                    with Path(str(path) + f".partial-{time.time_ns()}").open("xb") as backup:
                        backup.write(f.read())
                    f.truncate(end)
                    break
    return done


def capture(bundle, args, ids, deadline):
    if args.out.exists() and not args.resume:
        raise ValueError(f"{args.out} already exists, use --resume or a new --out")
    if args.resume and not args.out.is_file():
        raise ValueError("--resume requires an existing result file")
    info = device_info(bundle, args.device, deadline, args.timeout)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("ab" if args.resume else "xb") as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        done = prior(args.out, bundle, info) if args.resume else set()
        pending = [key for key in ids if key not in done]
        total = len(pending)
        if not args.resume:
            append(f, dict(type="header", schema=1, bundle=bundle.digest, time=now(),
                           revision=bundle.manifest["revision"], device=info))
        append(f, dict(type="run", time=now(), suite=args.suite, match=args.match,
                       count=total, repeat=args.repeat, seconds=args.seconds))
        counts = Counter()
        active = None
        failed = 0
        errors = 0
        request = dict(device=args.device, info=info, repeat=args.repeat,
                       bundle=bundle.digest, faults=args.allow_faults)

        def health():
            # Each check uses its own context. Verify actual output, not
            # only the return status, before continuing with another fault.
            key = "smoke/entry"
            found = False
            for event in events(bundle.path, dict(request, ids=[key], repeat=1), deadline, args.timeout):
                if event["type"] == "case":
                    _, before, expected = bundle.payload(bundle.cases[key])
                    check = analyze.evaluate(bundle.cases[key], event, before, expected)
                    append(f, dict(type="health", time=now(), **check))
                    if check["status"] != "match":
                        raise RuntimeError(f"post-fault control failed: {check}")
                    found = True
            if not found:
                raise RuntimeError("missing post-fault control")

        try:
            if args.allow_faults and pending:
                health()
            while pending:
                if deadline - time.monotonic() < 1:
                    raise BudgetExpired
                group = bundle.cases[pending[0]]["suite"]
                batch = []
                for key in pending[:1 if args.allow_faults else 256]:
                    if bundle.cases[key]["suite"] != group:
                        break
                    batch.append(key)
                remain = deadline - time.monotonic()
                print(f"[{total-len(pending)}/{total}] {group}  next {len(batch)}  "
                      f"{remain:.0f}s left", flush=True)
                initial_count = len(pending)
                for event in events(bundle.path, dict(request, ids=batch), deadline, args.timeout):
                    if event["type"] == "device":
                        continue
                    if event["type"] == "start":
                        active = event["id"]
                        continue
                    if event["type"] != "case" or active != event["id"] or active != pending[0]:
                        raise RuntimeError("out of sequence worker response")
                    case = bundle.cases[active]
                    _, before, ref = bundle.payload(case)
                    result = analyze.evaluate(case, event, before, ref)
                    status = result["status"]
                    append(f, dict(**event, status=status, time=now()))
                    counts[status] += 1
                    if status in ("error", "different", "invalid", "unexpected_success"):
                        if counts[status] <= 8 or args.allow_faults:
                            print(active, result, flush=True)
                    if status in ("error", "unexpected_success"):
                        errors += 1
                    failed = failed + 1 if status == "error" else 0
                    pending.pop(0)
                    active = None
                    if failed >= 3:
                        raise RuntimeError("three consecutive errors, stopping to preserve the device window")
                if len(pending) == initial_count:
                    raise RuntimeError("worker returned no results")
                if args.allow_faults:
                    health()
        except (BudgetExpired, KeyboardInterrupt):
            append(f, dict(type="stop", reason="budget or interrupt", active=active, time=now()))
            print(f"Stopped with {len(pending)} pending. Saved {args.out}", flush=True)
            return 3
        except Exception as error:
            append(f, dict(type="stop", reason=str(error), active=active, time=now()))
            print(f"Stopped near {active}. Saved {args.out}", file=sys.stderr)
            raise
        append(f, dict(type="end", counts=counts, time=now()))
        print(f"Saved {args.out}  {dict(counts)}", flush=True)
        return 2 if errors else 0


def selection(bundle, args):
    suites = set(args.suite or [])
    unknown = suites - {c["suite"] for c in bundle.cases.values()}
    if unknown:
        raise ValueError("unknown suites: " + ", ".join(sorted(unknown)))
    if args.cmd == "run":
        if args.allow_faults != (suites == {"fault"}) or ("fault" in suites and len(suites) != 1):
            raise ValueError("use --suite fault --allow-faults in a separate run")
    match = re.compile(args.match)
    ids = [key for key, c in bundle.cases.items()
           if (not suites or c["suite"] in suites)
           and (c["suite"] != "fault" or args.cmd != "run" or args.allow_faults)
           and match.search(key)]
    if not ids:
        raise ValueError("empty case selection")
    return ids


def plan(bundle, ids, verbose=False):
    print("Bundle", bundle.digest, "revision", bundle.manifest["revision"])
    groups = Counter()
    launches = Counter()
    for key in ids:
        case = bundle.cases[key]
        group = case["suite"]
        groups[group] += 1
        launches[group] += case["repeats"]
        if verbose:
            print(key, case["repeats"], case["meta"])
    for name, count in groups.items():
        tag = " (separate opt-in only)" if name == "fault" else ""
        print(f"{name:12} {count:4} cases  {launches[name]:6} launches{tag}")
    print("SM120 forms excluded on SM100:", ", ".join(bundle.manifest["exclusions"]))


def main():
    if sys.argv[1:] == ["_worker"]:
        worker()
        return
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    check = sub.add_parser("check", help="verify every archive payload offline and print the plan")
    check.add_argument("--verbose", action="store_true")
    info = sub.add_parser("info", help="verify CUDA device, no launch")
    run = sub.add_parser("run", help="collect a fresh run or resume an interrupted one")
    report = sub.add_parser("report", help="analyze captured data offline")
    for p in (run, report, check):
        p.add_argument("--suite", action="append", help="select a group, may be repeated")
        p.add_argument("--match", default="", help="regular expression over suite/case")
    for p in (run, info):
        p.add_argument("--device", type=int, default=0, help="visible CUDA ordinal")
        p.add_argument("--timeout", type=int, default=45, help="per-case watchdog in seconds")
    for p in (run, report):
        p.add_argument("--out", type=Path, default=Path("b200.jsonl"), help="result log")
    run.add_argument("--seconds", type=int, default=2700, help="wall-time budget including setup")
    run.add_argument("--repeat", type=int, help="override per-case repeats (1 to 128)")
    run.add_argument("--resume", action="store_true")
    run.add_argument("--allow-faults", action="store_true")
    report.add_argument("--csv", type=Path, help="write a new CSV summary")
    report.add_argument("--trials", type=Path, help="write one row per timing trial")
    report.add_argument("--b2r", type=Path, help="write named-barrier lanes to a new JSONL.gz")
    report.add_argument("--extract", type=Path, help="write replay images and measured buffers")
    report.add_argument("--trial", type=int, default=0, help="trial for --extract")
    args = parser.parse_args()
    try:
        deadline = time.monotonic() + getattr(args, "seconds", 45)
        bundle = Bundle()
        if args.cmd == "info":
            device_info(bundle, args.device, deadline, args.timeout)
            return
        ids = selection(bundle, args)
        if args.cmd == "check":
            bundle.verify()
            plan(bundle, ids, args.verbose)
        elif args.cmd == "report":
            if args.trial < 0:
                parser.error("--trial must be nonnegative")
            analyze.report(bundle, args, set(ids))
        else:
            if args.repeat is not None and not 1 <= args.repeat <= 128:
                parser.error("--repeat must be in [1,128]")
            if args.timeout < 1 or args.seconds < 1:
                parser.error("positive --timeout and --seconds required")
            if args.allow_faults and args.repeat not in (None, 1):
                parser.error("only one launch per isolated fault")
            bundle.verify()
            sys.exit(capture(bundle, args, ids, deadline))
    except (ValueError, OSError, RuntimeError, subprocess.TimeoutExpired, re.error) as exc:
        parser.exit(2, f"{exc}\n")
    except (BudgetExpired, KeyboardInterrupt):
        parser.exit(3, "Stopped before collection\n")
