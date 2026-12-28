"""SASS assembler (sm70/sm80/sm90/sm100/sm120) — assemble GPU kernels.

Target arch is selected with ``arch=`` (for example "sm90" Hopper,
"sm100" datacenter Blackwell, or "sm120" RTX Blackwell; process default
sm120), or ``set_arch``/``assembler.arch`` for the default.

Quick start:
    from assembler import assemble, CudaModule

    # Assemble a kernel declaration → cubin bytes
    cubin = assemble('''
        #fn fill(data<8>) {
            LDC.64 {R0,R1}, #param(data);
            MOV32I R1, 0x3f800000;
            STG.E desc[{URZ,URZ}][{R0,R1}], R1;
            EXIT;
        }
    ''')

    # Load and launch on GPU
    mod = CudaModule(cubin)
    d = mod.devmem_alloc(256 * 4)
    mod.launch("fill", grid=(1,), block=(256,), args=[d])
    mod.synchronize()

    # Read results
    result = mod.device_read(d, 256 * 4)

    # Or target Hopper: cubin = assemble(src, arch='sm90')

See also:
    assemble_kernel    — assemble a #fn block → KernelResult
    assemble_flat      — assemble plain instructions → list[(lo,hi)]
    CudaModule         — cubin loader + launcher wrapper
"""

from dataclasses import dataclass
from contextlib import contextmanager

from . import arch as _arch
from .sass_parser import parse_sass, parse_kernel
from .sass_matcher import create_matcher, MatchError
from .sass_encoder import SassEncoder
from .sass_elf import CubinBuilder
from .operand import KernelDecl, ParamDecl
from .runner import CudaModule
from .sass_schedule import schedule_sass, verify_sass
from .machine_ir import import_sass
from .native_protocol import lift_native_protocol
from .scoreboard_streams import ScoreboardStream
from .reuse_planner import ReuseConstraintError, plan_reuse

# db / matcher / encoder are read-only once built; cache them per arch.
_MATCHER_ENCS: dict[str, tuple] = {}


@contextmanager
def _using_arch(name: str | None):
    """Temporarily switch the process arch for the duration of a call."""
    if name is None or name == _arch.current().name:
        yield
        return
    old = _arch.current().name
    _arch.set_arch(name)
    try:
        yield
    finally:
        _arch.set_arch(old)


def _load_db():
    from .sass_isa import load_isa
    return load_isa(_arch.db_path())


def _make_matcher_encoder():
    key = _arch.current().name
    if key == "sm120":
        from .catalog_v2 import sm120_backend
        return sm120_backend()
    if key not in _MATCHER_ENCS:
        db = _load_db()
        assert db is not None
        from .sass_matcher import SassMatcher as _Matcher
        _MATCHER_ENCS[key] = (_Matcher(db), SassEncoder(db))
    return _MATCHER_ENCS[key]


def _prepare_program(source, *, name="", auto_schedule=False, verify=False,
                     indirect_targets=None, indirect_policy="require",
                     instruction_inputs=None, latency_profile=None, completion_waits=None):
    from .sass_program import BoundProgram
    from .sass_schedule import _bound_schedule
    matcher, encoder = _make_matcher_encoder()
    program = BoundProgram.parse(source, matcher, name=name, unscheduled=auto_schedule)
    if instruction_inputs is not None:
        from .catalog_v2 import attach_inputs
        if _arch.current().name != "sm120":
            raise ValueError("instruction_inputs currently require sm120")
        attach_inputs(program, instruction_inputs, matcher.db)
    if auto_schedule or verify:
        _bound_schedule(program, matcher, synthesize=auto_schedule,
                        indirect_targets=indirect_targets,
                        indirect_policy=indirect_policy,
                        latency_profile=latency_profile, completion_waits=completion_waits)
    return program, matcher, encoder


@dataclass
class AssembleResult:
    """Result of assembling a kernel declaration."""
    code: bytes
    kernel_name: str
    encoded: list[tuple[int, int]]
    params: list[tuple[int, int, int]]


def assemble(source: str, kernel_name: str = "", *,
             check_deps: bool = True, strict_deps: bool = False,
             arch: str | None = None, auto_schedule: bool = False, indirect_targets=None,
             indirect_policy="require",
             instruction_inputs=None, latency_profile=None, completion_waits=None) -> bytes:
    """Assemble SASS source → cubin bytes.

    Accepts either a ``#fn name(params) {{ ... }}`` kernel declaration or
    standalone SASS instructions (requires ``kernel_name`` for the latter).
    ``check_deps`` (default on) runs the scoreboard dependency checker over
    the kernel; warnings go to stderr.  ``strict_deps`` turns warnings into
    errors.  ``arch`` selects the ISA db / const-bank layout (default: the
    process arch, normally "sm120").
    """
    with _using_arch(arch):
        program, matcher, encoder = _prepare_program(source, name=kernel_name,
            auto_schedule=auto_schedule, indirect_targets=indirect_targets,
            indirect_policy=indirect_policy,
            instruction_inputs=instruction_inputs, latency_profile=latency_profile, completion_waits=completion_waits)
        if not program.kernel.name:
            raise ValueError("kernel_name required for standalone instructions")
        return _emit(program, matcher, encoder, check_deps, strict_deps,
                     indirect_targets, indirect_policy).code


def assemble_kernel(source: str, *, check_deps: bool = True,
                    strict_deps: bool = False,
                    arch: str | None = None, auto_schedule: bool = False, indirect_targets=None,
                    indirect_policy="require",
                    instruction_inputs=None, latency_profile=None, completion_waits=None) -> AssembleResult:
    """Assemble a ``#fn name(params) {{ ... }}`` block → AssembleResult."""
    with _using_arch(arch):
        program, matcher, encoder = _prepare_program(source, auto_schedule=auto_schedule,
            indirect_targets=indirect_targets, indirect_policy=indirect_policy,
            instruction_inputs=instruction_inputs, latency_profile=latency_profile, completion_waits=completion_waits)
        if not program.declared:
            raise SyntaxError("expected #fn kernel declaration")
        return _emit(program, matcher, encoder, check_deps, strict_deps,
                     indirect_targets, indirect_policy)


def _emit(program, matcher, encoder, check_deps, strict_deps,
          indirect_targets, indirect_policy="require"):
    k = program.kernel
    encoded = program.encode(encoder)
    if check_deps:
        from .sass_depcheck import run_depcheck
        insts, results, addrs = zip(*program.rows) if program.rows else ([], [], [])
        diagnostics = run_depcheck(matcher.db, insts, results, addrs, kernel_name=k.name,
                                   strict=strict_deps, indirect_targets=indirect_targets,
                                   indirect_policy=indirect_policy)
        if strict_deps and diagnostics:
            raise ValueError(f'{k.name}: {diagnostics[0].code}: {diagnostics[0].message}')
    from .sass_metadata import CodeMetadata
    metadata = CodeMetadata.collect(program, matcher.db)
    cb = CubinBuilder()
    cb.set_code(encoded, kernel_name=k.name, metadata=metadata)

    def _attr_values(name):
        value = k.attributes.get(name)
        if value is None:
            return None
        return [int(v, 0) for v in str(value).split(",")]

    # These EIATTR lists are layout properties.  Infer them after labels
    # and zero-width directives have been resolved.  Legacy numeric
    # pragmas remain accepted, but annotations/opcode inference win and a
    # stale manual list is rejected rather than silently emitted.
    inferred_int = metadata.warp_wide
    manual_int = _attr_values("INT_WARP_WIDE_OFFSETS")
    if manual_int is not None and manual_int != inferred_int:
        raise ValueError(
            "INT_WARP_WIDE_OFFSETS does not match final VOTEU/REDUX "
            f"layout: pragma={manual_int}, inferred={inferred_int}")
    if inferred_int:
        cb.set_pragma("INT_WARP_WIDE_OFFSETS",
                      ",".join(hex(v) for v in inferred_int))

    inferred_coop = program.coop_offsets
    inferred_masks = program.coop_masks
    manual_coop = _attr_values("COOP_GROUP_INSTR_OFFSETS")
    manual_masks = _attr_values("COOP_GROUP_MASK_REGIDS")
    if inferred_coop:
        if manual_coop is not None and manual_coop != inferred_coop:
            raise ValueError(
                "COOP_GROUP_INSTR_OFFSETS does not match #coop_group "
                f"annotations: pragma={manual_coop}, "
                f"inferred={inferred_coop}")
        if manual_masks is not None and manual_masks != inferred_masks:
            raise ValueError(
                "COOP_GROUP_MASK_REGIDS does not match #coop_group "
                f"annotations: pragma={manual_masks}, "
                f"inferred={inferred_masks}")
        coop_values, mask_values = inferred_coop, inferred_masks
    else:
        coop_values = manual_coop or []
        mask_values = (manual_masks if manual_masks is not None
                       else [0xffffffff] * len(coop_values))
    if len(mask_values) != len(coop_values):
        raise ValueError(
            "COOP_GROUP_MASK_REGIDS count must match "
            "COOP_GROUP_INSTR_OFFSETS count")
    if coop_values:
        cb.set_pragma("COOP_GROUP_INSTR_OFFSETS",
                      ",".join(hex(v) for v in coop_values))
        cb.set_pragma("COOP_GROUP_MASK_REGIDS",
                      ",".join(hex(v) for v in mask_values))
    if k.params:
        cb.set_params([(i, p.ordinal, p.size)
                       for i, p in enumerate(k.params)])
    cb.set_regcount(int(k.attributes.get(
        "REGCOUNT", k.attributes.get("MAXREG_COUNT", 8))))
    if "REGCOUNT" in k.attributes:
        cb.set_pragma("REGCOUNT", str(k.attributes["REGCOUNT"]))
    if "MAXREG_COUNT" in k.attributes:
        # Dynamic register allocation (USETMAXREG / PTX setmaxnreg)
        # requires the per-kernel EIATTR_MAXREG_COUNT to describe the
        # warp's entry allocation.  ptxas writes the same value as the
        # kernel REGCOUNT selected by -maxrregcount.
        cb.set_pragma("MAXREG_COUNT", str(k.attributes["MAXREG_COUNT"]))
    if "SHARED" in k.attributes:
        cb.set_shared_mem(int(k.attributes["SHARED"]))
    if "SHADER_TYPE" in k.attributes:
        cb.set_shader_type(int(k.attributes["SHADER_TYPE"]))
    if "CLUSTER" in k.attributes:
        dims = tuple(int(v, 0) for v in k.attributes["CLUSTER"].split(","))
        cb.set_cluster_dims(dims)
    for attr_name, attr_val in k.attributes.items():
        if (attr_name.startswith("MBARRIER_") or
                attr_name in ("NUM_MBARRIERS", "TCGEN05_1CTA_USED",
                              "AT_ENTRY_FRAGMENT_TMEM_CTA1",
                              "AT_ENTRY_FRAGMENT_TMEM_CTA1_V2",
                              "REGCOUNT", "FRAME_SIZE", "CONSTANT3",
                              )):
            cb.set_pragma(attr_name, str(attr_val))
    return AssembleResult(
        code=cb.build(),
        kernel_name=k.name,
        encoded=encoded,
        params=[(p.ordinal, _arch.current().param_base + p.ordinal, p.size)
                for p in k.params],
    )


def assemble_flat(source: str, arch: str | None = None, *,
                  auto_schedule: bool = False, indirect_targets=None, instruction_inputs=None,
                  indirect_policy="require", latency_profile=None, completion_waits=None) -> list[tuple[int, int]]:
    """Assemble plain SASS (no ``#fn``) → list of ``(lo64, hi64)``."""
    with _using_arch(arch):
        program, _, encoder = _prepare_program(source, auto_schedule=auto_schedule,
            indirect_targets=indirect_targets, indirect_policy=indirect_policy,
            instruction_inputs=instruction_inputs, latency_profile=latency_profile, completion_waits=completion_waits)
        return program.encode(encoder) if not program.declared else []
