"""Pytest worker for tools/port_validate.py pytest (one process per mode)."""
from collections import Counter
from functools import wraps
import hashlib
import json
import os
from pathlib import Path
import random

import pytest
# Import before pytest prepends the upstream checkout's unbuilt python/ tree.
import triton
from triton.runtime import driver

from .schedule import UnsupportedKernel, replacement_paths, reschedule_cubin, sm120_sass_image


def pytest_configure(config):
    directory = os.environ.get("PORTVAL_RUN")
    if directory:
        if getattr(config.option, "numprocesses", None) or hasattr(config, "workerinput"):
            raise pytest.UsageError("portval records launches in the pytest process; use serial pytest")
        worker = Worker(Path(directory), os.environ["PORTVAL_MODE"])
        config.pluginmanager.register(worker)
        config.add_cleanup(worker.patch.undo)


class Worker:
    def __init__(self, directory, mode):
        self.directory = directory
        self.mode = mode
        self.cfg_scoreboards = os.environ.get("PORTVAL_CFG_SCOREBOARDS", "conservative")
        self.patch = pytest.MonkeyPatch()
        self.handles = {}
        self.kernels = {}
        self.tests = {}
        self.errors = []
        self.current = None
        self.environment = {}

    def event(self, **fields):
        with (self.directory / (self.mode + ".jsonl")).open("a") as stream:
            print(json.dumps(fields), file=stream)

    def save(self):
        path = self.directory / (self.mode + ".json")
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(dict(environment=self.environment, tests=self.tests,
                                       kernels=self.kernels, errors=self.errors),
                                  indent=2) + "\n")
        tmp.replace(path)

    def pytest_sessionstart(self, session):
        import torch
        active = driver.active
        target = active.get_current_target()
        if (target.backend, target.arch) != ("cuda", 120):
            raise pytest.UsageError(f"sm120 port validation needs a CUDA sm120 device, found {target}")

        self.environment = dict(triton=triton.__version__, torch=torch.__version__,
                                gpu=torch.cuda.get_device_name(), arch=target.arch)
        load_binary = active.utils.load_binary
        launch = active.launcher_cls.__call__

        @wraps(load_binary)
        def load(name, image, shared, device, *args, **kwargs):
            key = hashlib.sha256(name.encode() + b"\0" + image).hexdigest()
            directory = self.directory / "kernels" / key
            directory.mkdir(parents=True, exist_ok=True)
            native = directory / "native.cubin"
            record = self.kernels.setdefault(key, {"name": name, "loads": 0})
            try:
                if torch.cuda.get_device_capability(device) != (12, 0):
                    raise ValueError(f"{name}: Triton loaded a kernel on a non-sm120 device {device}")
                if not native.exists():
                    native.write_bytes(image)
                if self.mode == "scheduled":
                    replacement, report_path = replacement_paths(directory, self.cfg_scoreboards)
                    if not record["loads"]:
                        record["cfg_scoreboards"] = self.cfg_scoreboards
                        if not replacement.exists():
                            report = reschedule_cubin(native, replacement, symbol=name,
                                                      cfg_scoreboards=self.cfg_scoreboards)
                            report_path.write_text(
                                json.dumps(report.to_dict(), indent=2))
                        if report_path.exists():
                            record["changed_controls"] = json.loads(
                                report_path.read_text())["changed_controls"]
                    cached = replacement.read_bytes()
                    image = sm120_sass_image(cached)
                    if image is not cached:
                        record["cached_sha256"] = hashlib.sha256(cached).hexdigest()
                result = load_binary(name, image, shared, device, *args, **kwargs)
            except Exception as exc:
                failure = dict(test=self.current, kernel=key, error=str(exc))
                if isinstance(exc, UnsupportedKernel):
                    failure["preflight"] = exc.report.to_dict()
                self.errors.append(failure)
                self.event(event="error", **failure)
                raise
            self.handles[result[1]] = key
            record["loads"] += 1
            record["loaded_sha256"] = hashlib.sha256(image).hexdigest()
            self.event(event="load", test=self.current, kernel=key, **record)
            return result

        @wraps(launch)
        def dispatch(launcher, gridX, gridY, gridZ, stream, function, *args, **kwargs):
            key = self.handles[function]
            result = launch(launcher, gridX, gridY, gridZ, stream, function, *args, **kwargs)
            if self.current is not None:
                self.tests[self.current]["launches"][key] += 1
            return result

        self.patch.setattr(active.utils, "load_binary", load)
        self.patch.setattr(active.launcher_cls, "__call__", dispatch)
        self.save()

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtest_protocol(self, item, nextitem):
        import numpy as np
        import torch
        self.current = item.nodeid
        self.tests[item.nodeid] = dict(phases={}, launches=Counter())
        self.event(event="start", test=item.nodeid)
        seed = int.from_bytes(hashlib.sha256(item.nodeid.encode()).digest()[:4], "big")
        random.seed(seed)
        np.random.seed(seed)
        torch.manual_seed(seed)
        try:
            return (yield)
        finally:
            self.current = None
            self.event(event="finish", test=item.nodeid, **self.tests[item.nodeid])

    @pytest.hookimpl(trylast=True)
    def pytest_runtest_teardown(self, item):
        if self.tests[item.nodeid]["launches"]:
            import torch
            torch.cuda.synchronize()

    def pytest_runtest_logreport(self, report):
        case = self.tests.get(report.nodeid)
        if case is not None:
            case["phases"][report.when] = report.outcome
            if report.failed:
                case["failure"] = report.longreprtext

    def pytest_sessionfinish(self, session, exitstatus):
        self.save()
