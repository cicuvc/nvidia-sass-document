#!/usr/bin/env python3
"""Inspect Triton kernel ABI, validate async-copy protocols and reschedule cubins."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from portval import (UnsupportedKernel, inspect_triton_artifact, preflight_cubin,
                     reschedule_cubin)
from portval.preflight import group_issues


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    inspect = sub.add_parser("inspect", help="recover a Triton launch ABI")
    inspect.add_argument("cubin", type=Path)
    inspect.add_argument("--ptx", type=Path)
    inspect.add_argument("--metadata", type=Path)

    preflight = sub.add_parser("preflight", help="collect unsupported scheduler forms")
    preflight.add_argument("cubin", type=Path)
    preflight.add_argument("--symbol")
    preflight.add_argument("--json", action="store_true")

    schedule = sub.add_parser("schedule", help="reschedule one cubin kernel")
    schedule.add_argument("native", type=Path)
    schedule.add_argument("output", type=Path)
    schedule.add_argument("--symbol")
    schedule.add_argument("--reuse", choices=("off", "preserve", "planned"),
                          default="planned")
    schedule.add_argument("--json", action="store_true")

    copies = sub.add_parser("async-copy", help="validate a single ordinary cp.async stream across Triton IR and SASS")
    copies.add_argument("ttgir", type=Path)
    copies.add_argument("llir", type=Path)
    copies.add_argument("cubin", type=Path)
    copies.add_argument("--symbol", required=True)

    tests = sub.add_parser("pytest", help="run upstream Triton tests on native and rescheduled cubins")
    tests.add_argument("--output", type=Path, default=Path("portval-runs"))
    tests.add_argument("--timeout", type=float, help="wall-clock seconds per pytest process")
    tests.add_argument("--jobs", type=int, default=1,
                       help="parallel workers for offline cubin rescheduling")
    for command in (schedule, tests):
        command.add_argument("--cfg-scoreboards", choices=("conservative", "bounded"), default="conservative",
                             help="opt into bounded scoreboard sharing across basic blocks")
    tests.add_argument("pytest_args", nargs=argparse.REMAINDER, help="-- PATH [pytest options]")

    args = parser.parse_args()
    if args.command == "pytest":
        from portval.triton_tests import run
        if not args.pytest_args or args.pytest_args == ["--"]:
            tests.error("supply a pytest path or node ID after --")
        return run(args.pytest_args, args.output, args.timeout, jobs=args.jobs,
                   cfg_scoreboards=args.cfg_scoreboards)
    if args.command == "async-copy":
        from portval.async_copy import extract_protocol
        try:
            result = extract_protocol(args.ttgir, args.llir, args.cubin, args.symbol)
        except (ValueError, NameError, RuntimeError) as exc:
            print(f"BLOCKED: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2))
        return 0
    if args.command == "inspect":
        print(json.dumps(inspect_triton_artifact(
            args.cubin, args.ptx, args.metadata).to_dict(), indent=2, default=list))
        return 0

    if args.command == "schedule":
        try:
            result = reschedule_cubin(
                args.native, args.output, symbol=args.symbol, reuse=args.reuse, cfg_scoreboards=args.cfg_scoreboards)
        except UnsupportedKernel as exc:
            report = exc.report
            print(json.dumps(report.to_dict(), indent=2) if args.json else
                  f"{report.name}: BLOCKED with {len(report.issues)} unsupported forms")
            return 2
        print(json.dumps(result.to_dict(), indent=2) if args.json else
              f"{result.name}: {result.instruction_count} instructions, "
              f"{result.changed_controls} controls changed -> {result.output}")
        return 0

    report = preflight_cubin(args.cubin, args.symbol)
    if args.json:
        payload = report.to_dict()
        payload["groups"] = [
            {"mnemonic": mnemonic, "variant": variant, "message": message,
             "instructions": instructions}
            for (mnemonic, variant, message), instructions in group_issues(report).items()
        ]
        print(json.dumps(payload, indent=2))
    else:
        print(f"{report.name}: {report.instruction_count} instructions, "
              f"{'PASS' if report.ok else 'BLOCKED'}")
        for (mnemonic, variant, message), instructions in group_issues(report).items():
            print(f"  {mnemonic} {variant}: {message}; PCs={instructions}")
        print(f"  manual protocol sites: {len(report.manual_sites)}")
    return 0 if report.ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
