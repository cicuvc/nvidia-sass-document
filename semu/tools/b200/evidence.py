"""Reduce one portable capture to offline evidence. No CUDA or compiler required.

Keep every timing trial, including rejected trials. For exact cases, keep
per-launch image hashes, B2R lane values and mismatched paired MXFP8
outputs. The latter allows replaying the old scale layout after changing
the producer. The original zipapp and log remain the lossless archive.
"""
import argparse
import gzip
import json
from pathlib import Path

from . import analyze
from .archive import Bundle, encode, sha


def stream_details(case, data):
    """Keep every observer's transient, including the skew between streams."""
    rows = dict(analyze.named_rows(case, data))
    clocks = [v for k, v in rows.items() if k.startswith("t") and k[1:].isdigit()]

    def gaps(lane):
        return [analyze.delta(b[lane], a[lane]) for a, b in zip(clocks, clocks[1:])]

    if case["kind"] == "turnover":
        # Warp 2 is the only observer. The first two warps perform the arrivals.
        words = [v[64] for k, v in rows.items() if k.startswith("v") and k[1:].isdigit()]
        return dict(gaps=gaps(64), words=words)
    result = dict(gaps=gaps(0))
    if len(clocks[0]) > 32:
        peers = range(32, len(clocks[0]), 32)
        result["peer_gaps"] = [gaps(lane) for lane in peers]
        result["peer_start"] = [analyze.delta(clocks[0][lane], clocks[0][0]) for lane in peers]
    return result


def stream(bundle, log):
    source = analyze.records(log, bundle.digest)
    header = next(source)
    yield dict(header, archive=sha(bundle.path.read_bytes()), log=sha(log.read_bytes()),
               format="semu-b200-evidence-v1")
    seen = set()
    for row in source:
        name = row["id"]
        if name in seen:
            raise ValueError(f"duplicate result for {name}")
        seen.add(name)
        case = bundle.cases[name]
        _, before, ref = bundle.payload(case)
        trials = []
        summary = analyze.evaluate(case, row, before, ref, trials)
        item = dict(id=name, code=case["code"], initial=case["initial"], count=row["count"],
                    result=summary, meta=case["meta"])
        if "error" in row:
            item.update(cuda=row.get("cuda"), op=row.get("op"))
        elif trials:
            # Columns are defined by analyze.py. Keep the whole transient
            # for each B2R stream, beyond the eight gaps shown in the CSV.
            if case["kind"] in ("service", "turnover"):
                start, size = case["launch"]["segments"][0]
                for trial, image in zip(trials, analyze.unpack(row, len(before)), strict=True):
                    trial.update(stream_details(case, image[start:start+size]))
            item["trials"] = [{k: v for k, v in t.items() if k not in ("id", "trial")}
                              for t in trials]
        else:
            images = analyze.unpack(row, len(before))
            item.update(reference=case["expected"], images=list(map(sha, images)))
            # All repetitions must agree before we collapse the lane data.
            if "reads" in case["meta"] or name.startswith("pair/mx8_"):
                if len(set(images)) != 1:
                    raise ValueError(f"unstable output in {name}")
                start, size = case["launch"]["segments"][0]
                data = images[0][start:start+size]
                if images[0][:start] != before[:start] or images[0][start+size:] != before[start+size:]:
                    raise ValueError(f"non-output memory changed in {name}")
                if "reads" in case["meta"]:
                    item["lanes"] = [values for _, values in analyze.named_rows(case, data)]
                else:
                    item["output"] = sha(data)
                    if ref is not None and images[0] != ref:
                        item["data"] = data.hex()
        yield item


def load(path):
    with gzip.open(path, "rt") as f:
        header = json.loads(next(f))
        if header["format"] != "semu-b200-evidence-v1":
            raise ValueError("unknown B200 evidence format")
        rows = {}
        for row in map(json.loads, f):
            if row["id"] in rows:
                raise ValueError(f"duplicate B200 evidence for {row['id']}")
            rows[row["id"]] = row
        return rows


def verify_references(cases, directory):
    """Check regenerated input and full reference images against every B200 trial."""
    primary = load(directory / "b200.jsonl.gz")
    fixed = load(directory / "scale-follow.jsonl.gz")
    primary.update(load(directory / "faults.jsonl.gz"))
    todo = {key for key, row in primary.items() if "images" in row}
    checked = 0
    for name, case in cases.items():
        if case["kind"] != "exact":
            continue
        row = primary[name]
        if row["result"]["status"] == "different":
            # The first kit used the wrong B layout. The corrected inputs
            # and the computed reference must match the follow-up capture.
            row = fixed[name + "-64-ref"]
        if case["initial"] != row["initial"] or row["images"] != [case["expected"]] * row["count"]:
            raise AssertionError(f"{name} does not reproduce the B200 input and output")
        checked += 1
        todo.remove(name)
    if todo:
        raise AssertionError(f"missing {len(todo)} B200 references")
    print(f"Reproduced {checked} B200 exact references including isolated successes")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("log", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    bundle = Bundle(args.bundle)
    bundle.verify()
    data = b"".join(encode(row) + b"\n" for row in stream(bundle, args.log))
    with args.output.open("xb") as f:
        with gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=0) as out:
            out.write(data)


if __name__ == "__main__":
    main()
