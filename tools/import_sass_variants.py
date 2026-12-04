"""Regenerate the private pilot forms, or inspect one fully expanded form."""
import argparse
import gzip
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from assembler.sass_cond import ConditionEvaluator
from assembler.sass_variants import TARGET, catalog, operands, reviewed


def controls(db, variant, field):
    table, args = field["rhs"].rstrip(")").split("(")
    names = args.split(",")
    reuse = [n.removeprefix("reuse_src_") for n in names[2:]]
    checks = [c["predicate"] for c in variant["conditions"]
              if "usched_info" in c["predicate"] and not c["predicate"].startswith("DEFINED ")]
    modes = defaultdict(set)
    expected = {}
    for row in db["tables"][table]["rows"]:
        values = tuple(map(int, row["in"]))
        slots = dict(zip(names, values, strict=True))
        results = [ConditionEvaluator(db, slots).evaluate_tristate(p) for p in checks]
        if None in results:
            raise ValueError(f"{table}: unresolved control predicate at {slots}")
        if False in results:
            continue
        batch, code, *flags = values
        mask = sum(flag << "abcd".index(letter) for letter, flag in zip(reuse, flags))
        encoded = ((batch | mask) << 5) | code
        if encoded != int(row["out"]):
            raise ValueError(f"{table} packing mismatch at {values}")
        expected[values] = encoded
        mode = "drain" if code == 0 else "end_group" if code < 16 else "wait"
        sources = tuple("R" + letter for letter, flag in zip(reuse, flags) if flag)
        modes[batch, sources, mode].add(code & 15)
    cases = []
    actual = {}
    for (batch, sources, mode), stalls in sorted(modes.items()):
        bounds = [min(stalls), max(stalls)]
        cases.append(dict(batch=batch, reuse=sources, mode=mode, stall_range=bounds))
        flags = tuple(int("R" + letter in sources) for letter in reuse)
        mask = sum(1 << "abcd".index(s[1]) for s in sources)
        for stall in range(bounds[0], bounds[1] + 1):
            code = stall + (16 if mode == "wait" else 0)
            actual[(batch, code, *flags)] = ((batch | mask) << 5) | code
    if actual != expected:
        raise ValueError(f"{table} legal control domain differs")
    return dict(source=table, cases=cases)


def generate(db):
    forms = {}
    imported = set()
    variants = {v["class"]: v for v in db["variants"]}
    for key, rule in reviewed()["variants"].items():
        v = variants[rule.get("source_class", key)]
        if v["class"] in imported:
            raise ValueError(f"ambiguous variant binding for {v['class']}")
        imported.add(v["class"])
        flow = rule["flow"]
        fields = {f["name"]: f for f in v["encoding"]}
        slots = {s["name"] for s in v["format"]["slots"]}
        referenced = list(flow.get("guards", []))
        referenced.extend(flow[k] for k in ("target", "mode", "barrier", "sync_target") if k in flow)
        for role in referenced:
            if role not in slots:
                raise ValueError(f"{key}: unknown slot {role}")
        physical = operands(v)
        by_slot = {op["slot"]: op for op in physical}
        for slot, access in rule.get("access", {}).items():
            if slot not in by_slot or access not in ("read", "write", "read_write"):
                raise ValueError(f"{key}: invalid operand access {slot}={access}")
            by_slot[slot]["access"] = access
        record = dict(id=key, source_class=v["class"], mnemonic=v["mnemonic"], opcode=v["opcode"],
                      form=v["format"]["raw"], operands=physical, events=rule.get("events", []),
                      properties=v["properties"], widths=v["predicates"], flow=flow,
                      encoding=v["encoding"], controls=controls(db, v, fields["opex"]))
        record["controls"]["claims"] = {k: ("programmable" if "VarLat" in fields[k]["rhs"]
                                              else int(fields[k]["rhs"].strip("*")))
                                         for k in ("src_rel_sb","dst_wr_sb")}
        forms[key] = record
    return {"schema": 1, "target": "sm120", "source": db["meta"]["source"], "variants": forms}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    from assembler.arch import ARCHES
    from assembler.sass_isa import compile_isa, TARGETS
    architectures = sorted({Path(cfg.db).stem for cfg in ARCHES.values()})
    parser.add_argument("--arch", choices=architectures, default="sm120")
    parser.add_argument("--show", metavar="CLASS")
    args = parser.parse_args()
    dest = TARGETS / args.arch
    image = dest / "isa.json.gz"
    if args.show:
        with gzip.open(image, "rt") as f:
            variants = json.load(f)["variants"]
        form = next((v for v in variants if v["class"] == args.show), None)
        if form is None:
            parser.error(f"{args.arch}: unknown form {args.show}")
        if args.arch == "sm120":
            form["reviewed"] = catalog()["variants"].get(args.show)
        print(json.dumps(form, indent=2))
    else:
        db = json.loads((ROOT / (args.arch + ".json")).read_text())
        data = json.dumps(compile_isa(db), separators=(",", ":")).encode()
        dest.mkdir(exist_ok=True)
        image.write_bytes(gzip.compress(data, mtime=0))
        if args.arch == "sm120":
            (dest / "variants.json").write_text(json.dumps(generate(db), indent=2) + "\n")
