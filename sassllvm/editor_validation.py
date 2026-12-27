"""Explicit differential execution, separate from scheduling and patch replay."""
from __future__ import annotations

from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from .editor_edits import EditError
from .editor_vectors import compare, parse_cases


DEFAULT_TIMEOUT = 15.0
DEFAULT_BYTES = 64 * 1024 * 1024


def timing_options(options):
    """Normalize an explicit paired timing request before any execution."""
    ranges = {"pairs": (1, 128), "batch": (1, 256), "seed": (0, 2**32 - 1)}
    if not isinstance(options, dict) or options.keys() - ranges.keys():
        raise EditError("timing needs an object with optional pairs, batch and seed")
    result = {"pairs": 13, "batch": 32, "seed": 47, **options}
    for name, (low, high) in ranges.items():
        if type(result[name]) is not int or not low <= result[name] <= high:
            raise EditError(f"timing.{name} needs an integer in {low}..{high}")
    return result


class ValidationError(ValueError):
    def __init__(self, kind, message, **context):
        super().__init__(message)
        self.fields = {"kind": kind, "passed": False, **context}


def find_semu():
    """The host chooses the executable. A request can never supply a path."""
    root = Path(__file__).resolve().parents[1]
    if override := os.environ.get("SASSLLVM_SEMU"):
        paths = [Path(override)]
    else:
        paths = [root / "semu/build/cli/semu", root / "semu/build-rel/cli/semu"]
        if system := shutil.which("semu"):
            paths.append(Path(system))
    for path in paths:
        if path.is_file() and os.access(path, os.X_OK):
            return path.resolve()
    raise ValidationError("execution", "semu not found, build semu or set SASSLLVM_SEMU", backend="semu")


@dataclass(frozen=True)
class Executor:
    backend: str | None
    timeout: float
    byte_budget: int

    def __post_init__(self):
        if self.backend not in (None, "semu", "gpu"):
            raise ValueError("allow_execution must be None, 'semu' or 'gpu'")
        if (type(self.timeout) not in (float, int) or self.timeout <= 0
                or (isinstance(self.timeout, float) and not math.isfinite(self.timeout))):
            raise ValueError("execution_timeout must be a finite positive number of seconds")
        if type(self.byte_budget) is not int or self.byte_budget <= 0:
            raise ValueError("validation_bytes must be a positive integer")

    def prepare(self, kernel, cases):
        if self.backend is None:
            raise ValidationError("execution_disabled", "validation is disabled for this session")
        return parse_cases(kernel, cases, self.byte_budget)

    def _process(self, command, directory, case, stage, payload=None):
        context = {"backend": self.backend, "case": case.name, "stage": stage}
        try:
            run = subprocess.run(command, cwd=directory, input=payload if payload is not None else b"",
                                 capture_output=True, timeout=self.timeout)
        except subprocess.TimeoutExpired:
            raise ValidationError("timeout", f"{self.backend} exceeded {self.timeout}s", **context) from None
        except (OSError, OverflowError) as error:
            raise ValidationError("execution", str(error), **context) from error
        if run.returncode:
            detail = (run.stderr or run.stdout)[:2048].decode(errors="replace").strip()
            raise ValidationError("execution", detail or f"worker exited with status {run.returncode}",
                                  **context)
        try:
            info = json.loads(run.stdout)
            if isinstance(info, dict):
                return info
        except ValueError:
            pass
        raise ValidationError("execution", "worker returned invalid metadata", **context)

    def _simulate(self, binary, kernel, directory, case):
        dims = [str(n) for axis in zip(case.grid, case.block, strict=True) for n in axis]
        arguments = [f"--param-hex={case.params.hex()}"] if case.params else []
        symbol = f"_Z{len(kernel.name)}{kernel.name}"
        result = {}
        for side in ("baseline", "candidate"):
            command = [binary, "run", "--precise", "--summary", "--global-file=memory.bin",
                       f"--global-out={side}.out", *arguments, f"{side}.cubin", symbol, *dims]
            info = self._process(command, directory, case, side)
            if info.get("execution_mode") != "precise" or info.get("architecture") != "sm120":
                raise ValidationError("execution", "expected a precise sm120 simulation",
                                      backend="semu", case=case.name, stage=side)
            result[side] = {k: info.get(k) for k in ("dynamic_instructions", "approximate")}
        return {"simulation": result}

    def _gpu(self, kernel, directory, case, timing=None):
        spec = {"kernel": kernel.name, "grid": case.grid, "block": case.block,
                "args": [v if isinstance(v, int) else v.hex() for v in case.args]}
        stage = "pair"
        if timing is not None:
            spec["timing"] = timing
            stage = "timing"
        command = [sys.executable, "-I", "-B", str(Path(__file__).with_name("editor_gpu.py").resolve())]
        return self._process(command, directory, case, stage, json.dumps(spec).encode())

    def _time(self, kernel, directory, case, report, timing):
        (directory / "memory.bin").write_bytes(case.image)
        info = self._gpu(kernel, directory, case, timing)
        context = {"backend": "gpu", "case": case.name, "stage": "timing"}
        invalid = ValidationError("execution", "missing or inconsistent GPU timing report", **context)
        if not info.get("device") or info["device"] != report.get("device"):
            raise invalid
        if "timing_error" in info:
            failure = info["timing_error"]
            if not isinstance(failure, dict) or set(failure) != {"arm", "phase", "first_difference"}:
                raise invalid
            diff = failure["first_difference"]
            if (not isinstance(diff, dict) or type(diff.get("image_offset")) is not int or
                    not 0 <= diff["image_offset"] < len(case.image)):
                raise invalid
            for region in case.regions:
                if region.start <= diff["image_offset"] < region.stop:
                    diff.update(buffer=region.name, offset=diff["image_offset"] - region.start)
                    break
            else:
                diff["guard"] = True
            raise ValidationError("nonrepeatable",
                                  f"{failure['arm']} changed output during {failure['phase']}",
                                  **failure, **context)
        if (not isinstance(info.get("timing"), dict) or
                not {"baseline", "candidate"} <= info["timing"].keys()):
            raise invalid
        report["timing"] = info["timing"]

    def run(self, kernel, baseline, candidate, cases, timing=None):
        if self.backend is None:
            raise ValidationError("execution_disabled", "validation is disabled for this session")
        if timing is not None and self.backend != "gpu":
            raise EditError("timing requires allow_execution='gpu'")
        semu = find_semu() if self.backend == "semu" else None
        reports = []
        try:
            with TemporaryDirectory(prefix="sassllvm-validation-") as workspace:
                directory = Path(workspace)
                (directory / "baseline.cubin").write_bytes(baseline)
                (directory / "candidate.cubin").write_bytes(candidate)
                for index, case in enumerate(cases):
                    (directory / "memory.bin").write_bytes(case.image)
                    info = (self._simulate(semu, kernel, directory, case) if semu else
                            self._gpu(kernel, directory, case))
                    images = []
                    for side in ("baseline", "candidate"):
                        path = directory / f"{side}.out"
                        if not path.is_file() or path.stat().st_size != len(case.image):
                            raise ValidationError("execution", "worker returned a missing or short image",
                                                  backend=self.backend, case=case.name, stage=side)
                        images.append(path.read_bytes())
                        if timing is not None and side == "baseline":
                            path.rename(directory / f"{index}.expected")
                        else:
                            path.unlink()
                    reports.append(dict(compare(case, *images), **info))
                # Never repeat a kernel until every single-launch check passed.
                if timing is not None and all(r["passed"] for r in reports):
                    for index, (case, report) in enumerate(zip(cases, reports, strict=True)):
                        (directory / f"{index}.expected").replace(directory / "expected.bin")
                        self._time(kernel, directory, case, report, timing)
        except OSError as error:
            raise ValidationError("execution", str(error), backend=self.backend) from error

        passed = all(r["passed"] for r in reports)
        result = {"scope": "test_vectors", "backend": self.backend, "comparison": "exact_bytes",
                  "ok": passed, "passed": passed, "cases": reports}
        if not passed:
            failed = [r["name"] for r in reports if not r["passed"]]
            result.update(kind="mismatch", error=f"validation failed for {failed}")
        return result
