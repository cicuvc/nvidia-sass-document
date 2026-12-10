"""Collect scheduling capability gaps before mutating or launching a kernel."""
from dataclasses import asdict, dataclass

from assembler.catalog_v2 import sm120_backend
from assembler.sass_cfg import opaque_islands
from assembler.sass_dependencies import machine_operation
from assembler.sass_latencies import model_for
from sassdbg.lift import dump_cubin, lift_function, normalize_source


@dataclass(frozen=True)
class SupportIssue:
    instruction: int
    mnemonic: str
    variant: str
    message: str


@dataclass(frozen=True)
class ManualSite:
    instruction: int
    mnemonic: str


@dataclass(frozen=True)
class PreflightReport:
    name: str
    instruction_count: int
    issues: tuple[SupportIssue, ...]
    manual_sites: tuple[ManualSite, ...]

    @property
    def ok(self):
        return not self.issues

    def to_dict(self):
        return {
            "name": self.name,
            "instruction_count": self.instruction_count,
            "ok": self.ok,
            "issues": [asdict(issue) for issue in self.issues],
            "manual_sites": [asdict(site) for site in self.manual_sites],
        }


def preflight_function(function):
    matcher, _ = sm120_backend()
    model = model_for(matcher.db)
    issues, manual = [], []
    outside = opaque_islands(function)
    for inst, match in zip(function.instructions, function._matches()):
        if inst.id in outside:
            continue
        try:
            operation = machine_operation(inst, match, model)
        except ValueError as exc:
            issues.append(SupportIssue(
                instruction=inst.id,
                mnemonic=inst.mnemonic,
                variant=inst.variant.get("class", ""),
                message=str(exc),
            ))
            continue
        if operation.manual:
            manual.append(ManualSite(inst.id, inst.mnemonic))
    return PreflightReport(
        name=function.name,
        instruction_count=len(function.instructions),
        issues=tuple(issues),
        manual_sites=tuple(manual),
    )


def preflight_cubin(cubin, symbol=None):
    from assembler import import_sass

    functions = dump_cubin(str(cubin))
    if symbol is None:
        if len(functions) != 1:
            raise ValueError(f"expected one kernel, got {len(functions)}")
        raw = functions[0]
    else:
        matches = [function for function in functions if symbol in function.name]
        if len(matches) != 1:
            raise ValueError(f"expected one matching kernel, got {len(matches)}")
        raw = matches[0]
    function = import_sass(normalize_source(lift_function(raw)), controls="observed")
    return preflight_function(function)


def group_issues(report):
    grouped = {}
    for issue in report.issues:
        grouped.setdefault(
            (issue.mnemonic, issue.variant, issue.message), []).append(issue.instruction)
    return grouped
