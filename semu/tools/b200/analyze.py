"""Decode portable results. All timing comparisons are relative within one CTA."""
import base64
from collections import Counter, defaultdict
import csv
import gzip
import json
from statistics import median, mode
import struct
import sys
import zlib

from .archive import encode, sha


def pack(raw):
    return dict(sha256=sha(raw), payload=base64.b64encode(zlib.compress(raw, 3)).decode())


def unpack(row, stride):
    count = row["count"]
    if not 1 <= count <= 128:
        raise ValueError("bad repeat count")
    stream = zlib.decompressobj()
    raw = stream.decompress(base64.b64decode(row["payload"], validate=True), stride * count + 1)
    if (not stream.eof or stream.unused_data or len(raw) != stride * count
            or sha(raw) != row["sha256"]):
        raise ValueError(f"corrupt sample data: {row['id']}")
    return [raw[k:k+stride] for k in range(0, len(raw), stride)]


def delta(a, b):
    """Signed difference for SR_CLOCKLO, including rollover."""
    return ((a - b + 2**31) & 0xffffffff) - 2**31


def exact(case, images, reference):
    desc, meta = case["launch"], case["meta"]
    changed = [i for i, image in enumerate(images) if image != reference]
    result = dict(status="different" if changed else "match", differing_trials=len(changed),
                  distinct=len(set(images)))
    if case["suite"] == "scaled":
        start, size = desc["segments"][-1]
        digest = sha(images[0][start:start+size])
        result.update(output_hash=digest, matches_h100=(digest == meta["h100"]),
                      matches_gb202=(digest == meta["gb202"]))
    if not changed:
        return result
    trial = changed[0]
    image = images[trial]
    pos = next(i for i, (x, y) in enumerate(zip(reference, image)) if x != y)
    loc = "guard"
    for segment, (start, length) in enumerate(desc["segments"]):
        if start <= pos < start + length:
            offset = pos - start
            loc = f"segment {segment}+{offset}"
            if "reads" in meta:
                i, tid = divmod(offset // 4, desc["block"][0])
                if i < len(meta["reads"]):
                    loc = f"read #{i} {meta['reads'][i]} tid={tid}"
            elif case["id"] == "float/mufu":
                op, lane = divmod(offset, meta["stride"])
                if op:
                    loc = f"{meta['ops'][op-1]} tid={lane // 4}"
            break
    off = pos // 4 * 4
    result.update(trial=trial, where=loc, first_byte=pos,
                  actual=image[off:off+4][::-1].hex(), expected=reference[off:off+4][::-1].hex(),
                  differing_bytes=sum(a != b for a, b in zip(reference, image)))
    return result


def window(case, data):
    rows = list(struct.iter_unpack("<4I", data))
    start, x, after, _ = rows[0]
    arrival = delta(rows[32][0], start)
    if (any(r != rows[0] for r in rows[1:32]) or any(r != rows[32] for r in rows[33:])
            or any(r[3] for r in rows)):
        return {"invalid": "nonuniform or missing write"}
    elapsed = delta(after, start)
    if not (256 < arrival < 1000000 and 0 < elapsed < 1000000):
        return {"invalid": "missed delay window"}
    result = dict(arrival=arrival, after=elapsed, after_minus_helper=elapsed-arrival,
                  early_after=int(elapsed < arrival))
    meta = case["meta"]
    if case["kind"] == "issue":
        before = delta(x, start)
        if not 0 < before <= elapsed:
            return {"invalid": "clock order"}
        result.update(before=before, early_before=int(before < arrival))
        obs = [before < arrival, elapsed < arrival]
    else:
        if meta.get("adds") and any(row[1] != meta["adds"] for row in rows):
            return {"invalid": "wrong UIADD3 chain result"}
        old = meta["op"] == "LDS" and x == 0
        if meta["op"] == "LDS":
            if x not in (0, 1):
                return {"invalid": "bad shared word"}
            result["old"] = int(old)
        obs = [elapsed < arrival, old]
    if "gb202" in meta:
        result["different_gb202"] = int(obs != meta["gb202"])
    return result


def named_rows(case, data):
    nt = case["launch"]["block"][0]
    for i, key in enumerate(case["meta"]["reads"]):
        yield key, struct.unpack_from(f"<{nt}I", data, i*nt*4)


def interlock(case, data):
    rows = dict(named_rows(case, data))
    for key, values in rows.items():
        if key != "value" and any(len(set(w)) != 1 for w in (values[:32], values[32:])):
            return {"invalid": f"nonuniform {key}"}
    start = rows["base"][0]
    late = delta(rows["helper"][32], start)
    pre, post, used = (delta(rows[key][0], start) for key in ("pre", "post", "used"))
    if not (256 < late < 1000000 and 0 < pre <= post <= used < 1000000):
        return {"invalid": "missed interlock window"}
    bar = case["meta"]["bar"]
    reduction = bar.startswith("RED")
    live = 0x90201101 if reduction else 0x80202001
    final = 17 if reduction else 64
    changed = (any(rows["end3"]) or any(rows["end4"]) or rows["prior"][32] != 1 or
               rows["live3"][32] != live or rows["helper_result"][32] != final or
               rows["result"][0] != (1 if bar == "ARV" else final))
    return dict(arrival=late, before=pre, after=post, used=used, early_before=int(pre < late),
                early_after=int(post < late), early_used=int(used < late),
                after_minus_helper=post-late, live3=rows["live3"][32], live4=rows["live4"][32],
                next4=rows["next4"][32], prior=rows["prior"][32],
                value=rows["value"][0], warp_result=rows["result"][0],
                helper_result=rows["helper_result"][32], different_state=int(changed))


def service(case, data):
    rows = list(named_rows(case, data))
    nt = case["launch"]["block"][0]
    result = dict(different_state=0)
    for warp in range(nt // 32):
        start = warp * 32
        clocks, words = [], []
        for key, values in rows:
            lanes = values[start:start+32]
            if len(set(lanes)) != 1:
                return {"invalid": f"nonuniform {key}"}
            if key.startswith("t"):
                clocks.append(lanes[0])
            else:
                words.append(lanes[0])
        if any(word != case["meta"]["word"] for word in words):
            result["different_state"] = 1
        result[f"word_w{warp}"] = mode(words)
        intervals = [delta(y, x) for x, y in zip(clocks, clocks[1:])]
        if min(intervals) <= 0 or max(intervals) > 1000000:
            return {"invalid": "clock order"}
        if "count" in case["meta"]:
            # The burst experiment alternates issue spans and drain
            # spans. Each even clock waits for all preceding reads.
            result[f"issue_span_w{warp}"] = median(intervals[::2])
            result[f"drain_span_w{warp}"] = median(intervals[1::2])
        else:
            result[f"period_w{warp}"] = median(intervals[8:])
        for i, value in enumerate(intervals[:8]):
            result[f"w{warp}_gap{i}"] = value
    return result


def turnover(case, data):
    rows = dict(named_rows(case, data))
    for key, values in rows.items():
        if any(len(set(values[w:w+32])) != 1 for w in (0, 32, 64)):
            return {"invalid": f"nonuniform {key}"}
    anchor = rows["h0"][32]
    clocks = [delta(rows[f"t{i}"][64], anchor) for i in range(48)]
    if any(b <= a for a, b in zip(clocks, clocks[1:])):
        return {"invalid": "observer clock order"}
    values = [rows[f"v{i}"][64] for i in range(48)]
    first, second = rows["live0"][32], rows["live1"][32]
    previous = [i for i, word in enumerate(values) if word == first]
    following = [i for i, word in enumerate(values) if word == second]
    both = bool(first and second and first != second and previous and following)
    between = values[previous[-1]+1:following[0]] if both else []
    changed = (first != 0x80202001 or second != 0x90201101 or any(rows["end"])
               or rows["observer"][64] != 19
               or any((rows["first"][i], rows["second"][i]) != (64, 17) for i in (0, 32)))
    return dict(first=rows["first"][0], second=rows["second"][0], different_state=int(changed),
                first_peer=rows["first"][32], second_peer=rows["second"][32],
                observer=rows["observer"][64], end=rows["end"][0],
                pre=delta(rows["pre"][0], anchor), post=delta(rows["post"][0], anchor),
                h1=delta(rows["h1"][32], anchor), live0=first, live1=second,
                both_rounds=int(both), saw_idle=int(0 in between),
                other_words=sum(x not in (0, first, second) for x in values),
                period_w2=median(b-a for a, b in zip(clocks[8:], clocks[9:])))


def evaluate(case, row, before, reference, trial_rows=None):
    if "error" in row:
        known = (case["kind"] == "fault" and row.get("cuda") == case["meta"]["error"]
                 and row.get("op") in ("cuLaunchKernel", "cuCtxSynchronize"))
        return dict(status="expected_fault" if known else "error", message=row["error"])
    images = unpack(row, len(before))
    if case["kind"] == "fault":
        return dict(status="unexpected_success")
    if reference is not None:
        return exact(case, images, reference)
    start, length = case["launch"]["segments"][0]
    end = start + length
    measure = {"issue": window, "control": window, "interlock": interlock,
               "service": service, "turnover": turnover}[case["kind"]]
    valid, invalid = [], Counter()
    for trial, image in enumerate(images):
        if image[:start] != before[:start] or image[end:] != before[end:]:
            return dict(status="error", message="output guard changed")
        sample = measure(case, image[start:end])
        if trial_rows is not None:
            trial_rows.append(dict(id=case["id"], trial=trial, **sample))
        if "invalid" in sample:
            invalid[sample["invalid"]] += 1
        else:
            valid.append(sample)
    result = dict(status="observed" if valid else "invalid", valid=len(valid))
    if invalid:
        result["rejected"] = dict(invalid)
    if valid:
        for k in valid[0]:
            values = [r[k] for r in valid]
            if k.startswith(("early_", "different_")) or k in ("old", "both_rounds", "saw_idle"):
                result[k] = sum(values)
            elif (k.startswith(("word_w", "live")) or k in ("next4", "warp_result", "helper_result",
                  "value", "prior", "first", "second", "first_peer", "second_peer", "observer", "end")):
                # Taking the median of two distinct bit patterns could print
                # a state word which was never observed on any lane.
                result[k] = mode(values)
                result[k + "_distinct"] = len(set(values))
            else:
                result[k] = median(values)
        if result.get("different_state"):
            result["status"] = "state_difference"
        if result.get("different_gb202"):
            result["status"] = "changed" if result["different_gb202"] == len(valid) else "mixed"
    return result


def records(path, digest):
    with path.open("rb") as f:
        header = json.loads(f.readline())
        if header.get("type") != "header" or header.get("bundle") != digest:
            raise ValueError("mismatched results and experiment bundle")
        yield header
        for line in f:
            if not line.endswith(b"\n"):
                print("Ignoring incomplete last record", file=sys.stderr)
                return
            row = json.loads(line)
            if row["type"] == "case":
                yield row


def save_case(root, case, row, bundle, trial):
    code, before, ref = bundle.payload(case)
    images = unpack(row, len(before))
    if trial >= len(images):
        raise ValueError("trial index out of range: " + case["id"])
    out = root / case["id"]
    out.mkdir(parents=True, exist_ok=False)
    (out / "launch.json").write_bytes(encode(case["launch"]))
    (out / "kernel.cubin").write_bytes(code)
    (out / "initial.bin").write_bytes(before)
    (out / "meta.json").write_bytes(encode(dict(case=case, trial=trial, bundle=bundle.digest)))
    if ref is not None:
        (out / "reference.bin").write_bytes(ref)
    (out / ("expected.bin" if ref else "timing.bin")).write_bytes(images[trial])


def issue_classes(rows):
    """Call a class only with a delayed plain-SYNC control and clean markers."""
    pairs = defaultdict(dict)
    for row in rows:
        if "prediction" in row:
            pairs[row["op"]][row["defer"]] = row
    observed = defaultdict(list)
    disagree = []
    for name, pair in pairs.items():
        if 1 not in pair:
            continue
        test, plain = pair[1], pair.get(0, {})
        classification = "inconclusive"
        if (plain.get("valid") and not plain["early_before"] and not plain["early_after"]
                and test.get("valid") and test["early_before"] == test["valid"]):
            classification = {test["valid"]: "fixed", 0: "mio"}.get(test["early_after"], "mixed")
        observed[classification].append(name)
        test["observed"] = classification
        if classification in ("mio", "fixed") and test["prediction"] != classification:
            disagree.append(name)
    for label, names in observed.items():
        print("deferred " + label, len(names), " ".join(names))
    if disagree:
        print("Different from SM100 ISA + scheduler prediction:", " ".join(disagree))


def write_csv(path, rows):
    if not rows:
        raise ValueError(f"no rows selected for {path}")
    with path.open("x", newline="") as f:
        writer = csv.DictWriter(f, list(dict.fromkeys(k for row in rows for k in row)))
        writer.writeheader()
        writer.writerows(rows)


def report(bundle, args, ids):
    rows, groups = [], defaultdict(Counter)
    trials = [] if args.trials else None
    source = records(args.out, bundle.digest)
    device = next(source)["device"]
    print(device)
    results = {r["id"]: r for r in source if r["id"] in ids}
    if not results:
        raise ValueError("no completed cases match the selection")
    if not args.suite:
        present = {bundle.cases[name]["suite"] == "fault" for name in results}
        ids = {name for name in ids if (bundle.cases[name]["suite"] == "fault") in present}
    for name, row in results.items():
        case = bundle.cases[name]
        before = bundle.blob(case["initial"])
        result = evaluate(case, row, before, bundle.blob(case["expected"]), trials)
        groups[case["suite"]][result["status"]] += 1
        fields = dict(id=name, trials=row["count"], seconds=row["seconds"], **result)
        fields.update({k: v for k, v in case["meta"].items() if k != "reads"})
        rows.append(fields)
        if args.extract and "payload" in row:
            save_case(args.extract, case, row, bundle, args.trial)
    for suite, counts in groups.items():
        print(f"{suite:12} {sum(counts.values()):4}", dict(counts))
    print(f"Recorded {len(rows)}/{len(ids)} selected cases")
    issue_classes(rows)
    for row in rows:
        if "matches_h100" in row:
            print(row["id"], "matches H100", row["matches_h100"],
                  "matches GB202", row["matches_gb202"], "distinct outputs", row["distinct"])
        if row.get("gap") == 4 and "period_w0" in row:
            print(row["id"], "median interval", row["period_w0"], "cycles")
    if args.csv:
        write_csv(args.csv, rows)
    if args.trials:
        write_csv(args.trials, trials)
    if args.b2r:
        with gzip.open(args.b2r, "xt") as f:
            for name, row in results.items():
                case = bundle.cases[name]
                if "reads" not in case["meta"] or "payload" not in row or case["kind"] != "exact":
                    continue
                start, size = case["launch"]["segments"][0]
                for i, image in enumerate(unpack(row, len(bundle.blob(case["initial"])))):
                    for key, lanes in named_rows(case, image[start:start+size]):
                        item = dict(device=device["name"], case=name.split("/")[1], trial=i,
                                    read=key, lanes=lanes)
                        print(json.dumps(item), file=f)
