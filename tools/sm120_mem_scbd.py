"""Group sm120 instruction forms by their own MEM_SCBD and MEM_SCBD_TYPE."""
import argparse
from collections import Counter, defaultdict
import csv
import gzip
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
ISA = ROOT / "assembler/targets/sm120/isa.json.gz"
NOTE = ROOT / "notes/sm120/mem_scbd_zh.md"
START = "<!-- sm120_mem_scbd begin -->"
END = "<!-- sm120_mem_scbd end -->"


def rows():
    with gzip.open(ISA, "rt") as stream:
        variants = json.load(stream)["variants"]
    for v in variants:
        p = v["properties"]
        slots = {s["name"] for s in v["format"]["slots"]}
        yield dict(role=p["MEM_SCBD"], kind=p["MEM_SCBD_TYPE"],
                   wait=int(p["MIN_WAIT_NEEDED"]), pipe=v["pipe_suffix"],
                   mnemonic=v["mnemonic"], form=v["class"], alternate=v["is_alternate"],
                   instruction_type=p["INSTRUCTION_TYPE"],
                   queue=v["predicates"].get("VIRTUAL_QUEUE", ""),
                   rd="src_rel_sb" in slots, wr="dst_wr_sb" in slots,
                   opcode=hex(v["opcode"]))


def markdown(records):
    groups = defaultdict(list)
    details = defaultdict(list)
    for row in records:
        pair = row["role"], row["kind"]
        groups[pair].append(row)
        details[pair + (row["wait"], row["pipe"])].append(row)

    lines = [START, "", "| MEM_SCBD | MEM_SCBD_TYPE | 主类 | 备选类 | 合计 | 助记符数 | MIN_WAIT_NEEDED（形式数） |",
             "|---|---|---:|---:|---:|---:|---|"]
    for (role, kind), forms in sorted(groups.items()):
        alt = sum(f["alternate"] for f in forms)
        names = {f["mnemonic"] for f in forms}
        counts = Counter(f["wait"] for f in forms)
        waits = "、".join(f"{w} ({n})" for w, n in sorted(counts.items()))
        lines.append(f"| `{role}` | `{kind}` | {len(forms)-alt} | {alt} | "
                     f"{len(forms)} | {len(names)} | {waits} |")

    for role, kind in sorted(groups):
        lines.extend(["", f"### `{role}` / `{kind}`", "",
                      "| MIN_WAIT_NEEDED | pipe | 形式数 | 助记符 |", "|---:|---|---:|---|"])
        for (r, k, wait, pipe), forms in sorted(details.items()):
            if (r, k) == (role, kind):
                names = " ".join(sorted({f["mnemonic"] for f in forms}))
                lines.append(f"| {wait} | `{pipe}` | {len(forms)} | `{names}` |")
    return "\n".join(lines + ["", END])


def survey(records, run):
    """Count static sites in paired port_validate images, stopping at the first non-NONE."""
    sys.path.insert(0, str(ROOT))
    from sassdbg.cubin import load_kernel

    roles = {}
    names = defaultdict(set)
    coupled = defaultdict(set)
    for row in records:
        op = int(row["opcode"], 16) & 0xfff
        names[op].add(row["mnemonic"])
        coupled[op].add(row["instruction_type"] == "INST_TYPE_COUPLED_MATH")
        pair = row["role"], row["kind"]
        if roles.setdefault(op, pair) != pair:
            raise ValueError(f"ambiguous MEM_SCBD pair at {op:#x}")
    kernels = json.loads((run / "native.json").read_text())["kernels"]
    for mode in ("native", "scheduled"):
        bars = short = 0
        noncoupled = Counter()
        first = Counter()
        claims = Counter()
        for key, kernel in kernels.items():
            path = run / "kernels" / key / f"{mode}.cubin"
            words = load_kernel(str(path), kernel["name"], require_patchable_entry=False).words
            for i, (lo, hi) in enumerate(words):
                op = lo & 0xfff
                if op in roles and roles[op][0].startswith("SOURCE"):
                    wr, rd = (hi >> 46) & 7, (hi >> 49) & 7
                    claims[roles[op], wr < 6, rd < 6] += 1
                # Unpredicated BAR.SYNC.DEFER_BLOCKING 0 with no count.
                if lo != 0x7b1d or hi & ((1 << 41) - 1) != 0x10000:
                    continue
                bars += 1
                distance = 0
                for j in range(i + 1, min(i + 6, len(words))):
                    stall = (words[j - 1][1] >> 41) & 15
                    if not stall:
                        raise ValueError(f"zero stall in BAR window {path} at {j-1}")
                    distance += stall
                    if distance >= 6:
                        break
                    short += int(j == i + 1)
                    target = words[j][0] & 0xfff
                    name = "/".join(sorted(names[target]))
                    if coupled[target] == {False}:
                        noncoupled[name] += 1
                    elif coupled[target] != {True}:
                        raise ValueError(f"unknown or ambiguous instruction type at {target:#x}")
                    if roles[target][0] != "NONE":
                        first[name, roles[target], distance] += 1
                        break
        print(mode, len(kernels), "kernels,", bars, "BARs,", short, "short,", sum(first.values()), "non-NONE")
        print(" decoupled occurrences through first non-NONE", dict(noncoupled))
        for key, count in sorted(first.items()):
            print(" first (mnemonic, pair, gap)", key, count)
        for key, count in sorted(claims.items()):
            print(" claims (pair, wr, rd)", key, count)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--csv", action="store_true", help="print one row per instruction form")
    group.add_argument("--check", action="store_true", help="check the tables in the note")
    group.add_argument("--core", type=Path, help="survey an existing Triton port_validate run")
    args = parser.parse_args()
    records = list(rows())
    if args.csv:
        writer = csv.DictWriter(sys.stdout, fieldnames=records[0])
        writer.writeheader()
        writer.writerows(records)
    elif args.core:
        survey(records, args.core)
    elif args.check:
        if markdown(records) not in NOTE.read_text():
            sys.exit(f"stale classification tables in {NOTE}")
        print(f"{len(records)} forms, {len({r['mnemonic'] for r in records})} mnemonics verified")
    else:
        print(markdown(records))
