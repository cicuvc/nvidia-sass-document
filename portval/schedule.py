"""Static Triton/upstream cubin rescheduling pipeline."""
from dataclasses import asdict, dataclass
from pathlib import Path
import struct

from assembler import import_sass, lift_native_protocol
from assembler.native_protocol import NativeCompletion
from sassdbg.cubin import load_kernel
from sassdbg.lift import dump_cubin, lift_function, normalize_source

from .preflight import PreflightReport, preflight_function


CONTROL = ((1 << 20) - 1) << 41


class UnsupportedKernel(ValueError):
    def __init__(self, report):
        self.report = report
        super().__init__(
            f"{report.name}: {len(report.issues)} unsupported scheduling forms")


@dataclass(frozen=True)
class StaticScheduleReport:
    name: str
    instruction_count: int
    changed_controls: int
    native_reuse: int
    planned_reuse: int
    preflight: PreflightReport
    output: str
    native_completions: tuple[NativeCompletion, ...]

    def to_dict(self):
        result = asdict(self)
        result["preflight"] = self.preflight.to_dict()
        return result


def _reuse_count(function):
    return sum(
        bool(inst.reuse_mask & 1) + bool(inst.reuse_mask & 2) +
        bool(inst.reuse_mask & 4)
        for inst in function.instructions)


def _replace_words(image, section, words):
    if len(words) != section.n_insts:
        raise ValueError("replacement instruction count changed")
    text = b"".join(struct.pack("<QQ", *word) for word in words)
    return image[:section.file_off] + text + image[section.file_off + len(text):]


def reschedule_cubin(native, output, *, symbol=None, reuse="planned"):
    native, output = Path(native), Path(output)
    if native.resolve() == output.resolve():
        raise ValueError("native and output paths must be distinct")
    functions = dump_cubin(str(native))
    if symbol is None:
        if len(functions) != 1:
            raise ValueError(f"expected one kernel, got {len(functions)}")
        raw = functions[0]
    else:
        matches = [function for function in functions if symbol in function.name]
        if len(matches) != 1:
            raise ValueError(f"expected one matching kernel, got {len(matches)}")
        raw = matches[0]

    section = load_kernel(str(native), raw.name)
    function = import_sass(normalize_source(lift_function(raw)), controls="observed")
    # Native claim and req bits are inputs to protocol reconstruction.
    if function.encode() != section.words:
        raise ValueError("lifted words differ from native before protocol extraction")

    preflight = preflight_function(function)
    if not preflight.ok:
        raise UnsupportedKernel(preflight)
    native_reuse = _reuse_count(function)
    function = lift_native_protocol(function)
    if reuse != "off":
        function = function.plan_reuse(add=reuse == "planned").function
    scheduled = function.schedule()
    scheduled.verify_schedule()
    planned_reuse = _reuse_count(scheduled)
    words = scheduled.encode()
    for got, want in zip(words, section.words, strict=True):
        if got[0] != want[0] or ((got[1] ^ want[1]) & ~CONTROL):
            raise ValueError("non-control word changed after scheduling")
    output.write_bytes(_replace_words(native.read_bytes(), section, words))
    return StaticScheduleReport(
        name=raw.name,
        instruction_count=len(words),
        changed_controls=sum(
            got != want for got, want in zip(words, section.words, strict=True)),
        native_reuse=native_reuse,
        planned_reuse=planned_reuse,
        preflight=preflight,
        output=str(output),
        native_completions=function.native_completions,
    )
