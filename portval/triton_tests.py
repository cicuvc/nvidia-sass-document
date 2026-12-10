"""Run upstream correctness tests against native and rescheduled Triton cubins."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile


def _phase(directory, mode, pytest_args, timeout):
    env = os.environ.copy()
    root = str(Path(__file__).resolve().parents[1])
    env["PYTHONPATH"] = os.pathsep.join(filter(None, (root, env.get("PYTHONPATH"))))
    env.update(PORTVAL_RUN=str(directory), PORTVAL_MODE=mode, PYTHONHASHSEED="0",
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


def run(pytest_args, output, timeout=None):
    if pytest_args[:1] == ["--"]:
        pytest_args = pytest_args[1:]
    if not pytest_args:
        raise ValueError("supply a pytest test path or node ID after --")
    output.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix="triton-", dir=output)).resolve()
    native = _phase(directory, "native", pytest_args, timeout)
    scheduled = _phase(directory, "scheduled", pytest_args, timeout)
    cases, ok = compare(native, scheduled)
    summary = dict(ok=ok, pytest_args=pytest_args, cwd=os.getcwd(), cases=cases,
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
