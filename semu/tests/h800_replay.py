"""Replay SM90 functional captures without a driver, compiler or network."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from sassdbg.lift import _elf_sections  # noqa: E402
from semu.tools.h800 import evidence, worker  # noqa: E402
from semu.tools.triton_replay import Launch, execute_image  # noqa: E402

# These probes deliberately resolve exceptional values and rounding
# beyond the default fast contract. Still check their precise fallback.
APPROXIMATE = {"half/rounding", "float/scalar", "operators/fp64-arithmetic"}


def active_text(code, desc, report):
    """Fetch distinct, non-empty issue PCs from the CPU mechanism model."""
    text = _elf_sections(code)[".text." + desc.kernel]
    mechanism = report["mechanism"]
    issues = mechanism["issues"]
    if len(issues) != mechanism["issued"]:
        raise ValueError("incomplete issue trace")
    pcs = sorted({row["pc"] for row in issues if row["mask"]})
    if not pcs or any(pc % 16 or pc < 0 or pc + 16 > len(text) for pc in pcs):
        raise ValueError("invalid text offset")
    return [(pc, text[pc:pc+16]) for pc in pcs]


def inventory_summary(reports, seen):
    """Rank gaps by *static* occurrences, never by inferred execution frequency."""
    matches = [r for r in reports if r["arch"] == "sm90"]
    if len(matches) != 1:
        raise ValueError("expected one sm90 report from audit_compute.py")
    report, = matches
    slots = Counter()
    for row in report["rows"]:
        if row["kind"] != "decoded":
            raise ValueError("incomplete SM90 decode in inventory")
        slots[row["mnemonic"], row["variant_class"]] += row["count"]
    if not slots or sum(slots.values()) != report["slots"]:
        raise ValueError("inconsistent SM90 inventory")
    absent = Counter()
    observed = {m for m, _ in seen}
    missing = []
    for (m, variant), count in slots.most_common():
        if (m, variant) not in seen:
            missing.append(dict(mnemonic=m, variant_class=variant, slots=count))
            if m not in observed:
                absent[m] += count
    return dict(images=report["images"], slots=report["slots"],
                matched_slots=sum(n for key, n in slots.items() if key in seen),
                mnemonics=len({m for m, _ in slots}), classes=len(slots),
                matched_classes=len(slots) - len(missing), missing_classes=missing,
                missing_mnemonics=[dict(mnemonic=m, slots=n) for m, n in absent.most_common()])


def coverage(cli, instructions, output, inventory):
    probe = cli.with_name("semu_probe")
    code = b"".join(word for _, _, word in instructions)
    rows = json.loads(subprocess.check_output(
        [probe, "count-variants", "--arch=sm90"], input=code))["rows"]
    manifest = json.loads(subprocess.check_output(
        [cli, "capability", "--arch=sm90", "--full", "--json"]))["rows"]
    functional = {(r["mnemonic"], r["variant_class"]) for r in manifest
                  if r["state"] == "functional"}
    seen, examples = set(), []
    for item in rows:
        if item["kind"] != "decoded" or not item["handler"]:
            raise ValueError(item)
        seen.add((item["mnemonic"], item["variant_class"]))
        name, pc, _ = instructions[item["first"]]
        examples.append(dict(mnemonic=item["mnemonic"], variant_class=item["variant_class"],
                             case=name, pc=pc))
    counts = Counter(m for m, _ in functional)
    covered = Counter(m for m, _ in seen & functional)
    result = dict(functional=len(functional), observed=len(seen & functional),
                  observed_outside_manifest=sorted(seen - functional),
                  missing_mnemonics=sorted(counts.keys() - covered.keys()),
                  observed_classes=sorted(seen), missing_classes=sorted(functional - seen),
                  examples=examples)
    if inventory:
        summary = inventory_summary(json.loads(inventory.read_bytes()), seen)
        result["inventory"] = summary
        print(f"Static inventory overlap: {summary['matched_classes']}/{summary['classes']} "
              f"classes, {summary['matched_slots']}/{summary['slots']} slots")
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(f"Active simulated PCs in matched launches: {len(covered)}/{len(counts)} mnemonics, "
          f"{len(seen & functional)}/{len(functional)} functional classes")


def replay(cli, path, case, blobs, trace):
    code = blobs[case["replay"]]
    before = blobs[case["initial"]]
    desc = Launch(**case["launch"])
    path.write_bytes(code)
    observed = []
    stats = Counter()
    for mode in ("precise", "mechanism", "fast"):
        extra = ["--instruction-limit=250000"]
        if mode == "mechanism":
            extra.append("--hazards=trap")
            if trace:
                extra.append("--issue-trace")
        with execute_image(cli, desc, path, before, mode, extra, 60) as (data, report):
            actual = worker.digest(data)
            worker.check_guards(case, before, data)
            if report.get("races"):
                raise AssertionError(f"{case['id']} race in {mode}")
            if mode == "mechanism" and trace:
                observed = active_text(code, desc, report)
            if actual == case["image"]:
                stats[mode] += 1
                continue
            if (mode != "fast" or case["id"] not in APPROXIMATE or actual != case["fast"]):
                raise AssertionError(f"{case['id']} {mode}: image {actual} != {case['image']}")
        with execute_image(cli, desc, path, before, mode,
                           extra + ["--fast-fallback=exceptional"], 60) as (data, _):
            if worker.digest(data) != case["image"]:
                raise AssertionError(f"{case['id']}: exceptional fallback differs")
            stats["fallback"] += 1
    return stats, observed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, default=ROOT / "semu/build/cli/semu")
    parser.add_argument("--coverage", type=Path, help="write CPU issue coverage for all controls")
    parser.add_argument("--inventory", type=Path, help="compare --coverage with audit_compute.py --json")
    parser.add_argument("--filter", default="", help="case ID prefix")
    args = parser.parse_args()
    if args.coverage and args.filter:
        parser.error("--coverage requires the full archive")
    if args.inventory and not args.coverage:
        parser.error("--inventory requires --coverage")
    batches, cases, blobs = evidence.load()
    controls = [c for name, c in cases.items() if name.startswith(args.filter)]
    if not controls:
        parser.error("no matching cases")
    stats = Counter()
    instructions = []
    with tempfile.TemporaryDirectory() as tmp:
        for case in controls:
            matches, text = replay(args.cli, Path(tmp) / "probe.cubin", case, blobs, args.coverage)
            stats.update(matches)
            instructions.extend((case["id"], pc, word) for pc, word in text)
    print(f"SM90 {len(controls)} controls from {len(batches)} batches matched: "
          f"precise {stats['precise']}, mechanism {stats['mechanism']}, "
          f"fast {stats['fast']}, with exceptional fallback {stats['fallback']}")
    if args.coverage:
        coverage(args.cli, instructions, args.coverage, args.inventory)


if __name__ == "__main__":
    main()
