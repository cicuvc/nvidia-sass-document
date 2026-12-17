"""Run upstream correctness tests against native and rescheduled Triton cubins."""
from concurrent.futures import ProcessPoolExecutor, as_completed
import json
import os
from pathlib import Path
import signal
import shutil
import subprocess
import sys
import tempfile


def _schedule_one(native, replacement, report_path, symbol, cfg_scoreboards):
    from .schedule import reschedule_cubin

    try:
        report = reschedule_cubin(native, replacement, symbol=symbol, cfg_scoreboards=cfg_scoreboards)
        report_path.write_text(json.dumps(report.to_dict(), indent=2) + "\n")
        return native.parent.name, None
    except Exception as exc:
        return native.parent.name, f"{type(exc).__name__}: {exc}"


def preschedule(directory, jobs=1, *, cfg_scoreboards="conservative"):
    """Populate a policy-specific replacement for each retained native cubin."""
    from .schedule import replacement_paths

    directory = Path(directory)
    native_path = directory / "native.json"
    if not native_path.exists():
        raise ValueError(f"missing native phase manifest: {native_path}")
    manifest = json.loads(native_path.read_text())
    kernels = manifest.get("kernels", {})
    tasks = []
    for native in sorted((directory / "kernels").glob("*/native.cubin")):
        key = native.parent.name
        replacement, report = replacement_paths(native.parent, cfg_scoreboards)
        if key not in kernels or (replacement.exists() and report.exists()):
            continue
        tasks.append((native, replacement, report, kernels[key]["name"], cfg_scoreboards))
    if not tasks:
        return []
    print(f"preschedule: {len(tasks)} kernels with {jobs} workers", flush=True)
    errors = []
    if jobs <= 1:
        results = map(lambda task: _schedule_one(*task), tasks)
        for index, result in enumerate(results, 1):
            if result[1] is not None:
                errors.append(result)
            if index % 500 == 0:
                print(f"preschedule: {index}/{len(tasks)}", flush=True)
    else:
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            pending = [pool.submit(_schedule_one, *task) for task in tasks]
            for index, future in enumerate(as_completed(pending), 1):
                result = future.result()
                if result[1] is not None:
                    errors.append(result)
                if index % 500 == 0:
                    print(f"preschedule: {index}/{len(tasks)}", flush=True)
    if errors:
        (directory / "preschedule-errors.json").write_text(
            json.dumps(dict(errors), indent=2) + "\n")
        print(f"preschedule: {len(errors)} failures retained for pytest", flush=True)
    return errors


def _phase(directory, mode, pytest_args, timeout, *, cfg_scoreboards="conservative"):
    env = os.environ.copy()
    root = str(Path(__file__).resolve().parents[1])
    env["PYTHONPATH"] = os.pathsep.join(filter(None, (root, env.get("PYTHONPATH"))))
    env.update(PORTVAL_RUN=str(directory), PORTVAL_MODE=mode, PYTHONHASHSEED="0",
               PORTVAL_CFG_SCOREBOARDS=cfg_scoreboards,
               TRITON_CACHE_DIR=str(directory / "triton-cache"))
    command = [sys.executable, "-m", "pytest", "-p", "portval.pytest_triton", *pytest_args]
    log = directory / (mode + ".log")
    print(f"{mode} pytest output: {log}", flush=True)
    with log.open("w") as output:
        proc = subprocess.Popen(command, env=env, start_new_session=True,
                                stdout=output, stderr=subprocess.STDOUT)
        try:
            code = proc.wait(timeout=timeout)
        except (subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
            if isinstance(exc, KeyboardInterrupt):
                raise
            code = 124
    path = directory / (mode + ".json")
    data = json.loads(path.read_text()) if path.exists() else {}
    return {"exit_code": code, "log": log.name, **data}


def compare(native, scheduled):
    cases = {}
    for node in sorted(native.get("tests", {}).keys() | scheduled.get("tests", {}).keys()):
        left = native.get("tests", {}).get(node)
        right = scheduled.get("tests", {}).get(node)
        if left is None or right is None:
            status = "missing"
        elif left["phases"] != right["phases"] or "failed" in left["phases"].values():
            status = "failed"
        elif "skipped" in left["phases"].values():
            status = "skipped"
        elif left["phases"] != dict(setup="passed", call="passed", teardown="passed"):
            status = "incomplete"
        elif left["launches"] != right["launches"]:
            status = "kernel_mismatch"
        elif not left["launches"]:
            status = "no_launch"
        else:
            status = "validated"
        cases[node] = status
    ok = ("validated" in cases.values() and
          all(s in {"validated", "skipped", "no_launch"} for s in cases.values()) and
          all(phase["exit_code"] == 0 and not phase.get("errors") for phase in (native, scheduled)))
    return cases, ok


def run(pytest_args, output, timeout=None, jobs=1, *, cfg_scoreboards="conservative"):
    if pytest_args[:1] == ["--"]:
        pytest_args = pytest_args[1:]
    if not pytest_args:
        raise ValueError("supply a pytest test path or node ID after --")
    output.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix="triton-", dir=output)).resolve()
    native = _phase(directory, "native", pytest_args, timeout)
    # The second process must recompile from the same sources.  Retaining the
    # native Triton cache duplicates hundreds of MiB on large parametrized
    # suites without changing coverage, while the per-kernel native cubins
    # needed for replacement remain in `kernels/`.
    shutil.rmtree(directory / "triton-cache", ignore_errors=True)
    preschedule(directory, jobs=jobs, cfg_scoreboards=cfg_scoreboards)
    scheduled = _phase(directory, "scheduled", pytest_args, timeout, cfg_scoreboards=cfg_scoreboards)
    cases, ok = compare(native, scheduled)
    summary = dict(ok=ok, pytest_args=pytest_args, cwd=os.getcwd(), cases=cases, cfg_scoreboards=cfg_scoreboards,
                   phases={mode: phase["exit_code"] for mode, phase in
                           (("native", native), ("scheduled", scheduled))})
    validated_keys = {key for node, status in cases.items() if status == "validated"
                      for key in scheduled["tests"][node]["launches"]}
    summary["validated_kernels"] = len(validated_keys)
    summary["validated_launches"] = sum(sum(scheduled["tests"][node]["launches"].values())
                                        for node, status in cases.items() if status == "validated")
    report = directory / "report.json"
    report.write_text(json.dumps(summary, indent=2) + "\n")
    count = sum(s == "validated" for s in cases.values())
    print(f"{count}/{len(cases)} tests validated; report: {report}")
    return 0 if ok else 1
