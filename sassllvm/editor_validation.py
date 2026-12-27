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

from .editor_vectors import compare, parse_cases


DEFAULT_TIMEOUT = 15.0
DEFAULT_BYTES = 64 * 1024 * 1024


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

    def _gpu(self, kernel, directory, case):
        spec = {"kernel": kernel.name, "grid": case.grid, "block": case.block,
                "args": [v if isinstance(v, int) else v.hex() for v in case.args]}
        command = [sys.executable, "-I", "-B", str(Path(__file__).with_name("editor_gpu.py").resolve())]
        return self._process(command, directory, case, "pair", json.dumps(spec).encode())

    def run(self, kernel, baseline, candidate, cases):
        if self.backend is None:
            raise ValidationError("execution_disabled", "validation is disabled for this session")
        semu = find_semu() if self.backend == "semu" else None
        reports = []
        try:
            with TemporaryDirectory(prefix="sassllvm-validation-") as workspace:
                directory = Path(workspace)
                (directory / "baseline.cubin").write_bytes(baseline)
                (directory / "candidate.cubin").write_bytes(candidate)
                for case in cases:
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
                        path.unlink()
                    reports.append(dict(compare(case, *images), **info))
        except OSError as error:
            raise ValidationError("execution", str(error), backend=self.backend) from error

        passed = all(r["passed"] for r in reports)
        result = {"scope": "test_vectors", "backend": self.backend, "comparison": "exact_bytes",
                  "ok": passed, "passed": passed, "cases": reports}
        if not passed:
            failed = [r["name"] for r in reports if not r["passed"]]
            result.update(kind="mismatch", error=f"validation failed for {failed}")
        return result
