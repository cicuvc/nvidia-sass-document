"""A bounded, reproducible agent that uses only the editor's JSON protocol."""
from __future__ import annotations

import argparse
from itertools import islice, zip_longest
import json
from pathlib import Path
import subprocess
import sys

from .editor_json import loads


def _fusion_targets(instructions, locked, on_path):
    """Prefer downstream integer sites with a scalar producer in this block."""
    candidates, producers = [], set()
    block = None
    for row in instructions:
        site = row["id"]
        if row["block"] != block:
            block = row["block"]
            producers.clear()
        mnemonic = row["text"].partition(" ")[0]
        scalar = (site not in locked and row["effect"] == "pure" and len(row["defs"]) == 1
                  and (mnemonic in ("MOV", "MOV32I", "IADD", "IADD3", "IMAD", "BREV", "PRMT", "LOP3.LUT")
                       or mnemonic.startswith("SHF.")))
        if scalar and site in on_path and producers.intersection(row["uses"]):
            candidates.append(site)
        producers.difference_update(row["defs"])
        if scalar:
            producers.update(row["defs"])
    return reversed(candidates)


def _targets(info, rows, route, objective):
    selected = {r["id"]: r for r in info["instructions"]}
    locked = set(info["order_locks"])
    on_path = set(selected) if route is None else {r["id"] for r in route["rows"]}
    waits = {}
    if route is not None:
        for r in route["rows"]:
            waits[r["pc"]] = max(waits.get(r["pc"], 0), r["wait_cycles"])
    gaps, banks = {}, {}
    for row in rows:
        site = row["id"]
        if site not in selected or site in locked or site not in on_path:
            continue
        if row["part"] == 0:
            gap = (row["idle_before"] or 0) + waits.get(row["pc"], 0)
            if gap:
                gaps[site] = gap
        score = (row.get("writeback", {}).get("conflict", False),
                 row["banks"]["hot_conflicts"], row["banks"]["conflicts"],
                 selected[site]["choice_count"] > 1)
        if any(score):
            banks[site] = max(score, banks.get(site, ()))

    fuse = (dict(op="fuse", id=site) for site in _fusion_targets(info["instructions"], locked, on_path))
    fill = (dict(op="fill", before=site, depth=2) for site in sorted(gaps, key=gaps.get, reverse=True))
    tune = (dict(op="tune", id=site) for site in sorted(banks, key=banks.get, reverse=True))
    streams = {"banks": (tune, fill, fuse), "size": (fuse, fill, tune),
               "pressure": (fuse, tune, fill)}.get(objective, (fill, fuse, tune))
    if route is not None:
        blockers = {}
        for row in route["rows"]:
            for claim in row["claims"]:
                producer = claim["producer"]
                if claim["limiting"] and producer in selected and producer not in locked:
                    blockers[producer] = max(blockers.get(producer, 0), claim["remaining"])
        hoist = (dict(op="hoist", id=site, depth=3)
                 for site in sorted(blockers, key=blockers.get, reverse=True))
        streams = (fill, hoist, fuse, tune)
    for batch in zip_longest(*streams):
        yield from (request for request in batch if request is not None)


def _combined_fusions(proposals):
    """Try disjoint groups together before one replacement locks the others."""
    sites, moves, replacements = set(), [], []
    for edits in proposals:
        last = edits[-1]
        if sites.isdisjoint(last["ids"]):
            sites.update(last["ids"])
            moves.extend(edits[:-1])
            replacements.append(last)
    if len(replacements) > 1:
        return [*moves, *replacements]


def _round(ask, ranking, budget):
    """Compare independent candidates on one immutable revision."""
    request = dict(compact=True, ids=[], **ranking)
    first = ask(op="orders", **request)
    baseline = first["baseline_score"]
    record = {"before": baseline, "examined": 0, "queries": 0, "rejected": 0, "unscored": 0}
    best = None
    fusions = []

    def consider(result):
        nonlocal best
        record["queries"] += 1
        for score, trial in zip(result["candidate_scores"], result["candidates"], strict=True):
            record["examined"] += 1
            if not trial["ok"]:
                record["rejected"] += 1
            elif score is None:
                record["unscored"] += 1
            else:
                if trial["edits"] and trial["edits"][-1]["op"] == "rewrite_region":
                    fusions.append(trial["edits"])
                if score < (best[0] if best else baseline):
                    best = score, trial

    consider(first)
    if record["examined"] < budget:
        info = ask(op="inspect", compact=True)
        rows = ask(op="check", compact=True, scenarios=ranking.get("scenarios", {}))["rows"]
        route = None
        if ranking["objective"] == "cycles":
            trace = (dict(pattern=ranking["pattern"]) if "pattern" in ranking else dict(path=first["path"]))
            route = ask(op="trace", compact=True, scenario=ranking["scenario"],
                        scenarios=ranking["scenarios"], **trace)
        # Also bound discovery queries when many sites have no legal edits.
        for query in islice(_targets(info, rows, route, ranking["objective"]), budget - 1):
            left = budget - record["examined"] - int(bool(fusions))
            if left <= 0:
                break
            consider(ask(**query, **request, limit=min(left, 4)))
        if record["examined"] < budget and (batch := _combined_fusions(fusions)):
            consider(ask(op="preview", candidates=[batch], **request))

    if best:
        score, chosen = best
        record.update(after=score, edits=chosen["edits"], revision=chosen["revision"])
        if ranking["objective"] == "cycles":
            old = first["path"]
            new = chosen["delta"]["paths"][old]["after"]
            record.update(path=old, next_path=new)
            if "pattern" in ranking:
                record.update(pattern=ranking["pattern"], next_pattern=chosen["summary"]["paths"][new]["pattern"])
    return record, first["score_fields"]


def optimize(dispatch, *, objective="stalls", rounds=3, budget=16, latencies=None,
             path=None, pattern=None, pressure_file=None, cases=None, timing=None):
    """Apply at most one improving batch per round to a dedicated session.

    dispatch takes the same JSON objects as Session.dispatch. Any earlier
    successful rounds remain in the session if a later call fails.
    """
    if type(rounds) is not int or rounds < 1:
        raise ValueError("rounds must be a positive integer")
    if type(budget) is not int or budget < 4:
        raise ValueError("budget must allow at least four order candidates")
    ranking = {"objective": objective}
    if latencies is not None:
        ranking.update(scenario="target", scenarios={"target": latencies})
    if path is not None:
        ranking["path"] = path
    if pattern is not None:
        if objective != "cycles" or path is not None:
            raise ValueError("pattern requires the cycles objective without a path index")
        ranking["pattern"] = pattern
    if pressure_file is not None:
        ranking["pressure_file"] = pressure_file
    revision = None

    def ask(**query):
        if revision is not None:
            query["base"] = revision
        reply = dispatch(query)
        if not reply["ok"]:
            raise ValueError(f"{query['op']} failed ({reply.get('kind', 'request')}): {reply['error']}")
        return reply

    info = ask(op="inspect", compact=True, ids=[])
    if timing is not None:
        from .editor_validation import timing_options
        timing = timing_options(timing)
        if cases is None or info["validation_backend"] != "gpu":
            raise ValueError("timing requires trusted cases and GPU execution")
    revision = info["revision"]
    result = {"kernel": info["kernel"], "initial": revision, "schedule": info["schedule_mode"],
              "ranking": ranking.copy(), "budget": budget, "rounds": []}

    def compare(edits, target, **options):
        report = ask(op="validate", reference=reference, edits=edits, cases=cases,
                     expected_revision=target, **options)
        if report.get("reference_revision") != result["initial"]:
            raise ValueError("validation reference differs from the search starting point")
        if report.get("candidate_revision") != target:
            raise ValueError("validated revision differs from preview")
        return report

    if cases is not None:
        # Validate the objective and chosen path before running a kernel.
        ask(op="preview", candidates=[], compact=True, ids=[], **ranking)
        # A compiler launched with --patch can already differ from its
        # original image. Use the exact search starting point throughout.
        start = ask(op="patch", checked=True)["patch"]
        reference = "initial" if start["base"] == revision else start
        validation = compare([], revision)
        result["validation"] = dict(backend=validation["backend"], cases=len(cases), reference_revision=revision)
    for _ in range(rounds):
        record, result["score_fields"] = _round(ask, ranking, budget)
        result["rounds"].append(record)
        if "edits" not in record:
            break
        edits = record["edits"]
        if cases is not None:
            compare(edits, record["revision"])
        applied = ask(op="apply", edits=edits, compact=True, ids=[], expected_revision=record["revision"])
        revision = applied["revision"]
        if revision != record["revision"]:
            raise ValueError("applied revision differs from preview")
        if "next_pattern" in record:
            ranking["pattern"] = record["next_pattern"]
        elif "next_path" in record:
            ranking["path"] = record["next_path"]
    if timing is not None:
        comparison = compare([], revision, timing=timing)
        result["timing"] = {
            "reference_revision": comparison["reference_revision"], "candidate_revision": revision,
            "cases": [dict(name=r["name"], device=r["device"], **r["timing"]) for r in comparison["cases"]],
        }
    result.update(revision=revision, patch=ask(op="patch", checked=True)["patch"])
    return result


def _run(compiler_args, **options):
    """Exercise the same persistent JSON-lines process as an external agent."""
    command = [sys.executable, "-m", "sassllvm", "--interactive", *compiler_args]
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          text=True, encoding="utf8") as process:
        def dispatch(request):
            print(json.dumps(request, allow_nan=False), file=process.stdin, flush=True)
            line = process.stdout.readline()
            if not line:
                raise ValueError("compiler exited before replying")
            return loads(line)

        try:
            result = optimize(dispatch, **options)
        except BaseException:
            # EOF can publish a requested compiled file. Abort without EOF
            # on a failed validation or an interrupted search.
            process.terminate()
            process.wait()
            raise
        process.stdin.close()
        if process.wait():
            raise ValueError("compiler failed to emit its final image")
    return result


def main():
    p = argparse.ArgumentParser(prog="python3 -m sassllvm.editor_optimize", description=__doc__,
                                epilog="Pass the LLVM file and compiler options after --.")
    p.add_argument("--objective", choices=("stalls", "cycles", "size", "banks", "pressure"), default="stalls")
    p.add_argument("--rounds", type=int, default=3)
    p.add_argument("--budget", type=int, default=16, help="maximum candidate evaluations per round")
    p.add_argument("--path", type=int, help="baseline trace index for the cycles objective")
    p.add_argument("--pattern", help="JSON list of loop path indices to repeat periodically")
    p.add_argument("--latencies", help="JSON latency table for the cycles objective")
    p.add_argument("--pressure-file", choices=("R", "P", "UR"))
    p.add_argument("--cases", type=Path, help="JSON array of trusted test vectors for explicit validation")
    p.add_argument("--timing", nargs="?", const="{}", metavar="JSON",
                   help="time repeatable GPU cases against the initial image, optional JSON pairs/batch/seed")
    p.add_argument("--report", type=Path, help="write the decision log to this JSON file")
    p.add_argument("-o", "--output", type=Path, help="write the replayable patch here (default stdout)")
    p.add_argument("compiler", nargs=argparse.REMAINDER)
    args = p.parse_args()
    compiler = args.compiler[1:] if args.compiler[:1] == ["--"] else args.compiler
    if not compiler:
        p.error("provide the LLVM file and compiler options after --")
    try:
        pattern = loads(args.pattern) if args.pattern is not None else None
        if args.pattern is not None and not isinstance(pattern, list):
            raise ValueError("--pattern needs a JSON list")
        latencies = loads(args.latencies) if args.latencies is not None else None
        if args.latencies is not None and not isinstance(latencies, dict):
            raise ValueError("--latencies needs a JSON object")
        cases = loads(args.cases.read_text()) if args.cases else None
        if args.cases and not isinstance(cases, list):
            raise ValueError("--cases needs a JSON array")
        timing = loads(args.timing) if args.timing is not None else None
        if args.timing is not None and not isinstance(timing, dict):
            raise ValueError("--timing needs a JSON object")
        result = _run(compiler, objective=args.objective, rounds=args.rounds, budget=args.budget,
                      pressure_file=args.pressure_file, path=args.path, pattern=pattern, latencies=latencies,
                      cases=cases, timing=timing)
        data = json.dumps(result.pop("patch"), indent=2) + "\n"
        if args.output:
            args.output.write_text(data)
        else:
            sys.stdout.write(data)
        if args.report:
            args.report.write_text(json.dumps(result, indent=2) + "\n")
        elif timing is not None:
            print(json.dumps(result["timing"]), file=sys.stderr)
    except (OSError, ValueError) as error:
        p.exit(1, f"{p.prog}: {error}\n")


if __name__ == "__main__":
    main()
