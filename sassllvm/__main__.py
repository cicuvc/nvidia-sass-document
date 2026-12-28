"""Command-line compiler and JSON-lines edit session."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

from .compiler import select_ir
from .editor import Session
from .editor_json import loads
from .editor_validation import DEFAULT_BYTES, DEFAULT_TIMEOUT
from .ordering import STRATEGIES
from .pipeline import SCOREBOARD_POLICIES


def _parser():
    p = argparse.ArgumentParser(prog="python3 -m sassllvm", description=__doc__)
    p.add_argument("input", help="LLVM IR or bitcode, or - for stdin")
    p.add_argument("--kernel", help="which definition to compile")
    p.add_argument("-o", "--output", type=Path, help="default stdout, or write at EOF in interactive mode")
    p.add_argument("--emit", choices=["sass", "cubin", "mir", "inspect", "check", "patch"],
                   default="sass")
    p.add_argument("--prepare", action="store_true",
                   help="inline device helpers and promote private allocas before selection")
    p.add_argument("--dump-mir", action="store_true", help="dump LLVM GlobalISel stages on stderr")
    p.add_argument("--interactive", action="store_true", help="read one JSON request per stdin line")
    p.add_argument("--allow-execution", choices=("semu", "gpu"),
                   help="permit explicit validate requests to run trusted kernels on this backend")
    p.add_argument("--execution-timeout", type=float, default=DEFAULT_TIMEOUT, metavar="SECONDS",
                   help="timeout per validation worker (default %(default)s)")
    p.add_argument("--validation-bytes", type=int, default=DEFAULT_BYTES,
                   help="total input image budget for a validation request (default %(default)s)")
    p.add_argument("--patch", type=Path, help="replay a saved apply request")
    p.add_argument("--max-regs", type=int, default=254)
    p.add_argument("--pin", action="append", default=[], metavar="VREG=BASE")
    p.add_argument("--reserve", action="append", default=[], metavar="R0,R1,P2")
    p.add_argument("--schedule", choices=["default", "tuned"], default="default",
                   help="tuned uses measured sm_120 forwarding and grouped scoreboards")
    p.add_argument("--scoreboards", choices=SCOREBOARD_POLICIES,
                   help="override scoreboard allocation without changing the latency or reuse profile")
    ordering = p.add_mutually_exclusive_group()
    ordering.add_argument("--order", choices=STRATEGIES, default="default",
                          help="initial per-block scheduling priority")
    ordering.add_argument("--no-order", dest="order", action="store_const", const="source",
                          help="keep selected instruction order (alias for --order source)")
    p.add_argument("--pressure-retry", action="store_true",
                   help="try other initial orders before rematerializing or spilling")
    p.add_argument("--uniform", action="store_true",
                   help="use LDCU and uniform sources for encodable kernel arguments")
    p.add_argument("--zero-pairs", action="store_true",
                   help="clear proven-zero GPR tuples with CS2R from SRZ")
    p.add_argument("--phi-split", action="store_true",
                   help="compare scheduled placements for preserving loop-carried PHI values")
    p.add_argument("--writeback-aware", action="store_true",
                   help="try to reduce dense same-bank writes near a predicted hot LDG completion")
    p.add_argument("--no-bank-aware", action="store_true")
    p.add_argument("--rematerialize", action="store_true",
                   help="try rebuilding constants and invariant values under pressure")
    p.add_argument("--spill", action="store_true",
                   help="allow local-memory spills if coloring fails")
    p.add_argument("--no-spill-predicates", action="store_true",
                   help="fail on excess predicate pressure instead of saving predicates in GPRs")
    p.add_argument("--no-reuse", action="store_true")
    return p


def _constraints(args):
    pins, reserved = {}, {}
    for pin in args.pin:
        name, _, base = pin.partition("=")
        if not name or not base.isdecimal() or name in pins:
            raise ValueError(f"expected one VREG=BASE per value, got {pin!r}")
        pins[name] = int(base)
    for group in args.reserve:
        for word in group.split(","):
            m = re.fullmatch(r"(R|UR|P)([0-9]+)", word)
            if not m:
                raise ValueError(f"invalid reserved word {word!r}")
            reserved.setdefault(m[1], []).append(int(m[2]))
    return pins, reserved


def _emit(session, kind):
    if kind == "cubin":
        return session.compiled.cubin
    if kind == "sass":
        return session.compiled.sass.encode()
    if kind == "mir":
        return session.compiled.machine.to_mir().encode()
    request = {"op": kind}
    if kind == "patch":
        request["checked"] = True
    response = session.dispatch(request)
    if not response["ok"]:
        raise ValueError(response["error"])
    if kind == "patch":
        response = response["patch"]
    return (json.dumps(response, indent=2, sort_keys=True) + "\n").encode()


def _serve(session):
    for line in sys.stdin:
        try:
            request = loads(line)
            response = session.dispatch(request)
        except ValueError as exc:
            response = {"ok": False, "kind": "json", "error": str(exc), "revision": session.revision}
        print(json.dumps(response, allow_nan=False, separators=(",", ":")), flush=True)


def run(args):
    if args.interactive and args.input == "-":
        raise ValueError("interactive mode needs a kernel file, stdin is used for edits")
    pins, reserved = _constraints(args)
    source = sys.stdin.buffer.read() if args.input == "-" else Path(args.input).read_bytes()
    k = select_ir(source, kernel=args.kernel, dump_mir=args.dump_mir, prepare=args.prepare,
                  zero_pairs=args.zero_pairs)
    if args.uniform:
        from .uniform import select_uniforms
        k = select_uniforms(k, pins=pins, reserved=reserved)
    session = Session(k, order_strategy=args.order, pressure_retry=args.pressure_retry,
                      allow_execution=args.allow_execution, execution_timeout=args.execution_timeout,
                      validation_bytes=args.validation_bytes,
                      pins=pins, reserved=reserved,
                      max_regs=args.max_regs, schedule_mode=args.schedule, scoreboards=args.scoreboards,
                      rematerialize=args.rematerialize, spill=args.spill,
                      spill_predicates=not args.no_spill_predicates, phi_split=args.phi_split,
                      bank_aware=not args.no_bank_aware, writeback_aware=args.writeback_aware,
                      reuse=not args.no_reuse)
    if args.patch:
        patch = loads(args.patch.read_text())
        if not isinstance(patch, dict) or patch.get("op") != "apply":
            raise ValueError("expected a saved apply request")
        result = session.dispatch(patch)
        if not result["ok"]:
            raise ValueError(result["error"])
    if args.interactive:
        _serve(session)
        if not args.output:
            return
    data = _emit(session, args.emit)
    if args.output:
        args.output.write_bytes(data)
    elif args.emit == "cubin" and sys.stdout.isatty():
        raise ValueError("specify -o for binary cubin output or redirect stdout")
    else:
        sys.stdout.buffer.write(data)


def main():
    try:
        run(_parser().parse_args())
    except (OSError, ValueError) as error:
        sys.exit(f"sassllvm: {error}")


if __name__ == "__main__":
    main()
