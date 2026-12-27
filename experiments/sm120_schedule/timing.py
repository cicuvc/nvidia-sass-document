"""Paired GPU event timing of equal-length CUDA graphs, without a Python launch loop."""

from contextlib import ExitStack, contextmanager
import ctypes as C
from random import Random
from statistics import median

from assembler import CudaModule
from assembler.runner import _check, _cuda


@contextmanager
def capture(launch, stream, batch):
    """Capture batch calls to launch(stream) after resolving all lazy CUDA state."""
    api = _cuda()
    stream_ptr = C.c_void_p(stream)
    graph, program = C.c_void_p(), C.c_void_p()
    launch(stream)
    CudaModule.stream_sync(stream)
    _check(api.cuStreamBeginCapture_v2(stream_ptr, 1))
    try:
        for _ in range(batch):
            launch(stream)
    finally:
        _check(api.cuStreamEndCapture(stream_ptr, C.byref(graph)))
    try:
        _check(api.cuGraphInstantiateWithFlags(C.byref(program), graph, C.c_ulonglong(0)))
        try:
            yield program
        finally:
            _check(api.cuGraphExecDestroy(program))
    finally:
        _check(api.cuGraphDestroy(graph))


def paired_timings(launchers, *, pairs, batch, seed, check=None):
    """Return per-kernel microseconds. First entry supplies the paired reference.

    One sample averages the times in a random permutation and its reverse.
    All launchers must be idempotent. Keep independent outputs for later checks
    or supply check(name) to inspect each warmup and measured graph after its
    event completes, outside the timed interval.
    """
    if pairs < 1 or batch < 1 or not launchers:
        raise ValueError('positive pairs and batch and at least one launcher required')
    api = _cuda()
    with ExitStack() as stack:
        stream = CudaModule.stream_create()
        stack.callback(CudaModule.stream_destroy, stream)
        ptr = C.c_void_p(stream)
        begin, end = C.c_void_p(), C.c_void_p()
        for event in (begin, end):
            _check(api.cuEventCreate(C.byref(event), 0))
            stack.callback(api.cuEventDestroy_v2, event)
        programs = {name: stack.enter_context(capture(launch, stream, batch))
                    for name, launch in launchers.items()}

        def measure(name):
            elapsed = C.c_float()
            _check(api.cuEventRecord(begin, ptr))
            _check(api.cuGraphLaunch(programs[name], ptr))
            _check(api.cuEventRecord(end, ptr))
            _check(api.cuEventSynchronize(end))
            _check(api.cuEventElapsedTime(C.byref(elapsed), begin, end))
            if check is not None:
                check(name)
            return elapsed.value * 1000 / batch

        order = list(programs)
        reference = order[0]
        data = {name: [] for name in programs}
        rng = Random(seed)
        for name in order * 2:
            measure(name)
        for _ in range(pairs):
            rng.shuffle(order)
            forward = {name: measure(name) for name in order}
            for name in reversed(order):
                data[name].append((forward[name] + measure(name)) / 2)
    results = {}
    for name, times in data.items():
        ratios = sorted(t / ref for t, ref in zip(times, data[reference], strict=True))
        results[name] = dict(median_us=median(times), ratio=median(ratios),
                             p10=ratios[(pairs-1)//10], p90=ratios[-1-(pairs-1)//10],
                             samples_us=times)
    return results
