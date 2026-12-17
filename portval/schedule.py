"""Static Triton/upstream cubin rescheduling pipeline."""
from dataclasses import asdict, dataclass
from pathlib import Path
import struct

from assembler import import_sass, lift_native_protocol
from assembler.sass_cfg import machine_control_flow
from assembler.native_protocol import NativeCompletion
from sassdbg.cubin import load_kernel
from sassdbg.lift import dump_cubin, lift_function, normalize_source

from .preflight import PreflightReport, preflight_function


CONTROL = ((1 << 20) - 1) << 41


def sm120_sass_image(image: bytes) -> bytes:
    """Select the patched .text for the CUDA 13.1 sm120 Triton images.

    With the retained Mercury capsule, even an EXIT substituted at entry
    can be ignored on RTX 5090. Use the standalone SASS flag for loading
    only. Keep the cached cubin, target and toolkit fields unchanged.
    """
    if (image.startswith(b"\x7fELF\x02\x01") and
            image[0x30:0x34] == struct.pack("<I", 0x09007802) and
            b".nv.capmerc.text." in image):
        return image[:0x30] + b"\x04" + image[0x31:]
    return image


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
    cfg_scoreboards: str = "conservative"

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


def replacement_paths(directory, cfg_scoreboards):
    """Keep cached replacements separate when replaying one native manifest."""
    if cfg_scoreboards == "bounded":
        return directory / "scheduled.bounded.cubin", directory / "schedule.bounded.json"
    if cfg_scoreboards != "conservative":
        raise ValueError(f"unknown CFG scoreboard policy: {cfg_scoreboards!r}")
    return directory / "scheduled.cubin", directory / "schedule.json"


def reschedule_cubin(native, output, *, symbol=None, reuse="planned", indirect_targets=None,
                     cfg_scoreboards="conservative"):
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

    section = load_kernel(str(native), raw.name, require_patchable_entry=False)
    relocated = {(offset - section.entry_off) // 16 for offset in section.relocs
                 if section.entry_off <= offset < section.entry_off + section.n_insts * 16}
    function = import_sass(normalize_source(lift_function(raw)), controls="observed",
                           relocated_instructions=relocated, indirect_targets=indirect_targets)
    # Native claim and req bits are inputs to protocol reconstruction.
    if function.encode() != section.words:
        raise ValueError("lifted words differ from native before protocol extraction")

    preflight = preflight_function(function)
    if not preflight.ok:
        raise UnsupportedKernel(preflight)
    original = function.instructions
    native_reuse = _reuse_count(function)
    function = lift_native_protocol(function)
    if reuse != "off":
        function = function.plan_reuse(add=reuse == "planned").function
    scheduled = function.schedule(cfg_scoreboards=cfg_scoreboards)
    scheduled.verify_schedule()
    words = scheduled.encode()
    reachable = machine_control_flow(function, 'require').reachable
    # An opaque CALL may enter separately compiled code in this section.
    # Keep original words in islands the scheduling CFG never visited.
    for pc, native_word in enumerate(section.words):
        if pc not in reachable:
            words[pc] = native_word
    planned_reuse = sum((inst if pc in reachable else original[pc]).reuse_mask.bit_count()
                        for pc, inst in enumerate(scheduled.instructions))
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
        cfg_scoreboards=cfg_scoreboards,
    )
