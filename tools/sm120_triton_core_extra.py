"""Exercise selected Triton 3.7.1 test_core skips on sm120 in an isolated pytest tree.

Only select nodes skipped by the supplied native baseline. Keep kernel sources,
reference checks and random inputs intact. --exact-recurrence runs a separate
BF16 stress test with exactly representable inputs and intermediates.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from portval.schedule import sm120_sass_image
from portval.triton_tests import _phase, compare, preschedule
from sassdbg.cubin import load_kernel

CORE = Path("python/test/unit/language/test_core.py")
# The large dot3d configurations exceed the RTX 5090 shared memory limit.
# Keep that check, all HIP-only checks and invalid unsigned-input checks.
SKIPS = (
    "bfloat16 compare not supported before sm90",
    "Skipping linear_recurrence scan on bfloat16 due to accuracy issues",
    "float8e4b15 not supported on CUDA >= 9.0",
    "float8e4b15 not supported on ROCm or CUDA >= 9.0",
    "Dot op does not support fp8e4b15 on CUDA arch >= 90",
    "Only IEEE precision is supported for float64 dot",
)


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"expected one Triton 3.7.1 source match for {old!r}")
    return text.replace(old, new)


def overlay(text, exact):
    for reason in SKIPS:
        text = replace_once(text, f'pytest.skip("{reason}")', 'pass')
    small = 'if not is_interpreter() and (BLOCK_M < 16 or BLOCK_N < 16):'
    text = replace_once(text, small + '\n            pytest.skip("small dots are supported only on HIP at the moment")',
                        small + '\n            pass')
    if exact:
        # Every 64 elements reset the product in either scan direction.
        # All intermediate affine compositions have |a| <= 1 and |b| <= 64.
        anchor = "    if op == 'linear_recurrence' and dtype_str in int_dtypes:"
        text = replace_once(text, anchor, """    if op == 'linear_recurrence' and dtype_str == 'bfloat16':
        x = rs.randint(-1, 2, shape).astype('float32')
        y = rs.randint(-1, 2, shape).astype('float32')
        np.moveaxis(x, axis, 0)[::64] = 0
    elif op == 'linear_recurrence' and dtype_str in int_dtypes:""")
    # Record the actual result before the independent upstream accuracy check.
    anchor = "    z_tri = to_numpy(z_tri)\n    # compare\n    if dtype_str not in int_dtypes:"
    text = replace_once(text, anchor, """    z_tri = to_numpy(z_tri)
    if op == 'linear_recurrence' and dtype_str == 'bfloat16':
        import os
        case = os.environ['PYTEST_CURRENT_TEST'].split('::')[-1].split(' (call)')[0]
        path = os.path.join(os.environ['PORTVAL_RUN'], os.environ['PORTVAL_MODE'] + '-' + case)
        np.save(path, z_tri, allow_pickle=False)
    # compare
    if dtype_str not in int_dtypes:""")
    if exact:
        save = "        np.save(path, z_tri, allow_pickle=False)"
        text = replace_once(text, save, save + "\n        np.testing.assert_array_equal(z_ref, z_tri)")
    return text


def select(baseline, exact):
    for node, record in baseline["tests"].items():
        if "skipped" not in record["phases"].values() or not node.startswith(f"{CORE}::"):
            continue
        case = node.split("::")[-1]
        if exact:
            if case.startswith("test_scan2d[linear_recurrence-bfloat16-"):
                yield node
        elif case.startswith(("test_abs_fp8[", "test_permute[", "test_dot_max_num_imprecise_acc[",
                              "test_scan2d[cummax-bfloat16-", "test_scan2d[linear_recurrence-bfloat16-")):
            yield node
        elif case.startswith("test_dot[") and "-float64-float64-" in case:
            yield node
        elif case.startswith("test_dot3d["):
            params = case.split("[", 1)[1].split("-")
            if min(int(params[5]), int(params[6])) < 16:
                yield node


def run(source, baseline, output, jobs, exact):
    data = json.loads((baseline / "native.json").read_text())
    nodes = list(select(data, exact))
    if not nodes:
        raise ValueError("no applicable skipped test_core nodes in the native baseline")
    text = overlay(source.read_text(), exact)
    output.mkdir(parents=True, exist_ok=True)
    root = Path(tempfile.mkdtemp(prefix="exact-" if exact else "extra-", dir=output)).resolve()
    print(f"{len(nodes)} cases in {root}", flush=True)
    target = root / CORE
    target.parent.mkdir(parents=True)
    target.write_text(text)
    shutil.copyfile(source.parents[2] / "conftest.py", root / "python/test/conftest.py")
    args = [f"--rootdir={root}", "-q", "--tb=short", *(str(root / node) for node in nodes)]
    native = _phase(root, "native", args, None)
    if set(native.get("tests", {})) != set(nodes):
        raise RuntimeError(f"incomplete native collection, see {root / 'native.log'}")
    # Use the same private cache in both phases so both see identical cubins.
    preschedule(root, jobs)
    scheduled = _phase(root, "scheduled", args, None)
    return report(root, native, scheduled, exact, baseline, data)


def ieee_aliases(root, native, baseline, data):
    """Compare instruction words, as debug information can change cubin hashes."""
    aliases = {}
    for node, case in native["tests"].items():
        if "::test_dot[" not in node:
            continue
        ieee = re.sub(r"-(?:tf32|tf32x3|bf16x[36])-float64-", "-ieee-float64-", node)
        reference = data["tests"].get(ieee, {})
        if ieee == node or len(case["launches"]) != 1 or len(reference.get("launches", {})) != 1:
            continue
        key, = case["launches"]
        original, = reference["launches"]
        a = load_kernel(root / "kernels" / key / "native.cubin", require_patchable_entry=False)
        b = load_kernel(baseline / "kernels" / original / "native.cubin", require_patchable_entry=False)
        if a.words == b.words:
            aliases[node] = ieee
    return aliases


def report(root, native, scheduled, exact, baseline, data):
    cases, upstream_ok = compare(native, scheduled)
    aliases = ieee_aliases(root, native, baseline, data)
    invalid_images = []
    launched = {key for c in scheduled.get("tests", {}).values() for key in c["launches"]}
    for key in sorted(launched):
        rec = scheduled.get("kernels", {}).get(key, {})
        path = root / "kernels" / key / "scheduled.cubin"
        if (not path.is_file() or
                hashlib.sha256(sm120_sass_image(path.read_bytes())).hexdigest() != rec.get("loaded_sha256")):
            invalid_images.append(key)

    # compare() reports failed reference checks first. Compare launches and
    # recurrence results independently, including cases that failed on native.
    recurrences = {}
    different_launches = []
    for node in cases:
        left = native.get("tests", {}).get(node, {})
        right = scheduled.get("tests", {}).get(node, {})
        if not left.get("launches") or left.get("launches") != right.get("launches"):
            different_launches.append(node)
        case = node.split("::")[-1]
        if case.startswith("test_scan2d[linear_recurrence-bfloat16-"):
            a, b = (root / f"{mode}-{case}.npy" for mode in ("native", "scheduled"))
            recurrences[node] = a.is_file() and b.is_file() and a.read_bytes() == b.read_bytes()
    totals = dict(Counter(cases.values()))
    ok = (upstream_ok and set(totals) == {"validated"} and not invalid_images
          and not different_launches and all(recurrences.values()))
    summary = dict(ok=ok, exact_recurrence=exact, totals=totals, cases=cases, ieee_aliases=aliases,
                   native_failures=[n for n, c in native["tests"].items() if "failed" in c["phases"].values()],
                   scheduled_failures=[n for n, c in scheduled.get("tests", {}).items()
                                       if "failed" in c["phases"].values()],
                   different_launches=different_launches, invalid_images=invalid_images,
                   recurrence_bitwise_equal=recurrences)
    (root / "report.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(f"{totals}, {len(launched)} kernels, {len(aliases)} IEEE aliases, "
          f"{sum(recurrences.values())}/{len(recurrences)} identical recurrence outputs, "
          f"{len(different_launches)} launch mismatches, {len(invalid_images)} invalid images")
    return 0 if ok else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="upstream Triton 3.7.1 test_core.py")
    parser.add_argument("baseline", type=Path, help="full sm120 portval run containing native.json")
    parser.add_argument("--output", type=Path, default=Path("portval-runs"))
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--exact-recurrence", action="store_true",
                        help="only run BF16 linear_recurrence with bounded exact inputs")
    args = parser.parse_args()
    sys.exit(run(args.source.resolve(), args.baseline, args.output, args.jobs, args.exact_recurrence))
