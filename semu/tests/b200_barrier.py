"""Rebuild the measured B200 barrier kernels and replay them entirely on the CPU."""
import argparse
from collections import Counter
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from semu.tools.b200 import analyze, barriers, evidence  # noqa: E402
from semu.tools.b200.archive import sha  # noqa: E402
from semu.tools.b200.build import Builder  # noqa: E402
from semu.tools.triton_replay import Launch, execute_image  # noqa: E402

DATA = ROOT / "notes/sm100/data/b200"
MEASURES = {"issue": analyze.window, "control": analyze.window, "service": analyze.service,
            "interlock": analyze.interlock, "turnover": analyze.turnover}


def check(got, expected, *context):
    if got != expected:
        raise AssertionError((*context, got, expected))


def captures():
    rows = evidence.load(DATA / "b200.jsonl.gz")
    rows = {key: row for key, row in rows.items() if "trials" in row or "lanes" in row}
    for name in ("faults", "extra-service", "burst"):
        extra = evidence.load(DATA / (name + ".jsonl.gz"))
        if rows.keys() & extra.keys():
            raise AssertionError(f"duplicate {name} entry")
        rows.update(extra)
    check(len(rows), 1814, "B200 barrier coverage")
    confirm = evidence.load(DATA / "confirm.jsonl.gz")
    check(len(confirm), 28, "second issue run")
    for name, row in confirm.items():
        check(row["code"], rows[name]["code"], name, "repeat cubin")
        check(row["initial"], rows[name]["initial"], name, "repeat input")
        check(row["count"], 32, name, "repeat trials")
        rows[name]["trials"].extend(row["trials"])
    return rows


def short(name, row):
    suite, key = name.split("/")
    m = row["meta"]
    if suite == "controls":
        if "adds" in m:
            return m["adds"] == 64
        return (m["bar"], m["middle"], m["op_ctl"]) in {
            ("W2", "W3", "W8"), ("W2", "W3EG", "W8"), ("W1EG", "W1EG+W1", "W8"),
            ("W5EG", "-", "W8"), ("W6", "-", "-")}
    if suite == "issue":
        return (m.get("isa_type") == "INST_TYPE_COUPLED_EMULATABLE" or
                m["op"] in ("umov_copy", "umov_64", "umov_imm64", "uiadd3_copy",
                            "ulepc", "voteu", "depbar", "nop_off", "lds_off", "direct"))
    if suite == "service":
        return key in ("live-serial0-w4", "warp-serial1-w2", "result-serial1-w4",
                       "warps1-idle-serial0-w6", "warps1-idle-n4", "warps1-idle-n5",
                       "warps1-result-n64", "warps4-idle-n8", "warps5-idle-serial0-w2",
                       "warps8-idle-serial0-w4")
    if suite == "turnover":
        return m["delay"] == 124 and not m["gap"]
    if suite == "interlock":
        return m["op"] in ("B2R.live", "B2R.RESULT", "UMOV", "MOV", "BAR.off")
    return True


def fields(kind, meta, sample, warps):
    """Separate observed order and state from estimates of unrelated pipe latencies."""
    if kind == "issue":
        return ["early_before", "early_after"]
    if kind == "control":
        return ["early_after"] + (["old"] if meta["op"] == "LDS" else [])
    if kind == "interlock":
        keys = ["early_before", "early_after", "early_used", "live3", "live4", "next4",
                "prior", "warp_result", "helper_result", "different_state"]
        if meta["op"] not in ("CS2R", "S2R.clock"):
            keys.append("value")
        if not sample["early_after"]:
            keys.append("after_minus_helper")
        if not sample["early_before"]:
            keys.append("before_minus_helper")
        if not sample["early_used"] and meta["op"].startswith("B2R"):
            keys.append("used_minus_helper")
        return keys
    if kind == "turnover":
        return ["first", "second", "first_peer", "second_peer", "observer", "end", "live0",
                "live1", "both_rounds", "saw_idle", "other_words", "period_w2", "different_state"]
    # Multiple streams on a single SMSP contend differently on the device.
    # Require the returned words for those cases, without fitting the arbitration.
    keys = ["different_state", *(f"word_w{i}" for i in range(warps))]
    if warps <= 4:
        keys.append("gaps")
        if warps > 1:
            keys.extend(("peer_start", "peer_gaps"))
    return keys


def check_progress(name, meta, sample):
    # When two streams share an SMSP, both finish issuing their first
    # sample before either finishes its second. A burst has an extra
    # interval between the last issue and the next batch (drain).
    starts = [0, *sample["peer_start"]]
    gaps = [sample["gaps"], *sample["peer_gaps"]]
    end = 3 if "count" in meta else 2
    for warp in range(4, len(starts)):
        pair = (warp - 4, warp)
        last_first = max(starts[w] + gaps[w][0] for w in pair)
        first_second = min(starts[w] + sum(gaps[w][:end]) for w in pair)
        if last_first >= first_second:
            raise AssertionError((name, pair, "starved during the initial burst"))


def compare_timing(case, data, trials, races):
    name, kind, meta = case["id"], case["kind"], case["meta"]
    got = MEASURES[kind](case, data)
    if "invalid" in got or not trials:
        raise AssertionError((name, got, "no valid measurement"))
    if kind == "service":
        got.update(evidence.stream_details(case, data))
        if case["launch"]["block"][0] > 128:
            for sample in [got, *trials]:
                check_progress(name, meta, sample)
            if not meta["serial"] and "count" not in meta:
                for warp in range(case["launch"]["block"][0] // 32):
                    if got[f"w{warp}_gap0"] >= min(t[f"period_w{warp}"] for t in trials):
                        raise AssertionError((name, warp, "missed initial burst"))
    if kind == "interlock":
        for s in [got, *trials]:
            for k in ("before", "used"):
                s[k + "_minus_helper"] = s[k] - s["arrival"]
    keys = fields(kind, meta, got, case["launch"]["block"][0] // 32)
    for trial in trials:
        for k in keys:
            check(got[k], trial[k], name, k)
    if kind == "issue" and "prediction" in meta and meta["defer"]:
        check(meta["prediction"], "fixed" if got["early_after"] else "mio", name, "class")
    if kind == "control" and meta["op"] == "LDS":
        check(len(races), 32 * got["old"], name, "racing lanes")
        for race in races:
            check({race["a_insn"], race["b_insn"]}, {"LDS", "STS"}, name, "race")


def run(cli, directory, builder, case, row, full):
    key, kind = case["id"], case["kind"]
    check(case["code"], row["code"], key, "cubin")
    check(case["initial"], row["initial"], key, "input")
    path = directory / "probe.cubin"
    path.write_bytes(builder.data[case["code"]])
    before = builder.data[case["initial"]]
    desc = Launch(**case["launch"])
    modes = [("mechanism", "trap")]
    if kind in ("exact", "fault"):
        modes.extend([("precise", None), ("fast", None)])
        if full:
            modes.extend([("mechanism", "report"), ("mechanism", "stale")])
    for mode, policy in modes:
        extra = ["--instruction-limit=250000"]
        if policy:
            extra.append("--hazards=" + policy)
        try:
            with execute_image(cli, desc, path, before, mode, extra, 30) as (image, report):
                data = bytes(image)
        except RuntimeError as err:
            if kind != "fault" or "CUDA 715" not in str(err):
                raise RuntimeError(f"{key} {mode}/{policy}") from err
            check(row["cuda"], 715, key, "device fault")
            continue
        if kind == "fault":
            raise AssertionError(f"{key} {mode} unexpectedly succeeded")
        start, size = desc.segments[0]
        end = start + size
        if data[:start] != before[:start] or data[end:] != before[end:]:
            raise AssertionError(f"{key} {mode} guard changed")
        if kind == "exact":
            check(row["images"], [sha(data)] * case["repeats"], key, mode, policy)
            check(case["expected"], row["images"][0], key, "B200 vs cross-target controls")
        else:
            compare_timing(case, data[start:end], row["trials"], report["races"])
    return len(modes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, default=ROOT / "semu/build/cli/semu")
    parser.add_argument("--full", action="store_true")
    args = parser.parse_args()
    rows = captures()
    selected = {name for name, row in rows.items() if args.full or short(name, row)}
    with tempfile.TemporaryDirectory() as tmp:
        builder = Builder(Path(tmp), selected=selected)
        barriers.prepare(builder)
        barriers.extended_service(builder)
        check(builder.cases.keys() ^ selected, set(), "missing cases")
        counts = Counter()
        for name, case in builder.cases.items():
            counts[case["suite"]] += run(args.cli, Path(tmp), builder, case, rows[name], args.full)
        print(f"B200: {len(selected)} configurations, {sum(counts.values())} CPU replays", dict(counts))


if __name__ == "__main__":
    main()
