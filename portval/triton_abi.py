"""Recover a Triton launch ABI from PTX, metadata and ELF KPARAM records."""
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re

from sassdbg.lift import extract_params


@dataclass(frozen=True)
class ParamABI:
    ordinal: int
    offset: int
    size: int
    ptx_type: str
    kind: str
    declaration: str
    hidden: bool = False

    def to_dict(self):
        return asdict(self)


@dataclass(frozen=True)
class LaunchABI:
    name: str
    params: tuple[ParamABI, ...]
    param_size: int
    num_warps: int
    num_ctas: int
    block: tuple[int, int, int]
    shared: int
    cluster_dims: tuple[int, int, int]
    global_scratch_size: int
    global_scratch_align: int
    profile_scratch_size: int
    profile_scratch_align: int
    tensordesc_meta: tuple
    launch_pdl: bool
    launch_cooperative_grid: bool
    metadata: dict

    @property
    def user_params(self):
        return tuple(param for param in self.params if not param.hidden)

    @property
    def hidden_params(self):
        return tuple(param for param in self.params if param.hidden)

    def to_dict(self):
        return {
            "name": self.name,
            "params": [param.to_dict() for param in self.params],
            "param_size": self.param_size,
            "num_warps": self.num_warps,
            "num_ctas": self.num_ctas,
            "block": self.block,
            "shared": self.shared,
            "cluster_dims": self.cluster_dims,
            "global_scratch_size": self.global_scratch_size,
            "global_scratch_align": self.global_scratch_align,
            "profile_scratch_size": self.profile_scratch_size,
            "profile_scratch_align": self.profile_scratch_align,
            "tensordesc_meta": self.tensordesc_meta,
            "launch_pdl": self.launch_pdl,
            "launch_cooperative_grid": self.launch_cooperative_grid,
        }


def _metadata_name(metadata):
    name = metadata.get("name")
    if not isinstance(name, str) or not name:
        raise ValueError("Triton metadata has no kernel name")
    return name


def parse_ptx_params(ptx, kernel_name=None):
    """Return (kernel name, declarations) for one .visible .entry."""
    entries = list(re.finditer(r"\.visible\s+\.entry\s+([A-Za-z_][A-Za-z0-9_]*)"
                               r"\s*\((.*?)\)", ptx, re.DOTALL))
    if kernel_name is not None:
        entries = [entry for entry in entries if entry.group(1) == kernel_name]
    if len(entries) != 1:
        raise ValueError(f"expected one PTX entry, got {len(entries)}")
    entry = entries[0]
    declarations = tuple(part.strip() for part in entry.group(2).split(",") if part.strip())
    return entry.group(1), declarations


def _param_type(declaration):
    if ".ptr" in declaration:
        return "pointer", re.search(r"\.u(?:32|64)", declaration).group(0)
    tensor = re.search(r"\.b8\s+\w+\[(\d+)\]", declaration)
    if tensor:
        return "tensor_descriptor", f"b8[{tensor.group(1)}]"
    scalar = re.search(r"\.(?:u|s|b|f)(?:8|16|32|64)\b", declaration)
    if scalar is None:
        raise ValueError(f"unsupported PTX parameter declaration {declaration!r}")
    return "scalar", scalar.group(0)[1:]


def build_launch_abi(ptx, metadata, kparams):
    """Combine PTX declarations, Triton metadata and `(ordinal, offset, size)`."""
    name = _metadata_name(metadata)
    ptx_name, declarations = parse_ptx_params(ptx, name)
    if ptx_name != name:
        raise ValueError(f"PTX kernel {ptx_name!r} != metadata kernel {name!r}")
    by_ordinal = {ordinal: (offset, size) for ordinal, offset, size in kparams}
    if set(by_ordinal) != set(range(len(declarations))):
        raise ValueError(
            f"KPARAM ordinals {sorted(by_ordinal)} do not match "
            f"{len(declarations)} PTX parameters")

    hidden_ordinals = set()
    if len(declarations) >= 2 and (
            "global_scratch_size" in metadata or "profile_scratch_size" in metadata):
        hidden_ordinals = {len(declarations) - 2, len(declarations) - 1}

    params = []
    for ordinal, declaration in enumerate(declarations):
        offset, size = by_ordinal[ordinal]
        kind, ptx_type = _param_type(declaration)
        if ordinal in hidden_ordinals and kind != "pointer":
            raise ValueError(f"hidden scratch parameter {ordinal} is not a pointer")
        params.append(ParamABI(
            ordinal=ordinal, offset=offset, size=size, ptx_type=ptx_type,
            kind=kind, declaration=declaration, hidden=ordinal in hidden_ordinals))

    offsets = [param.offset for param in params]
    if offsets != sorted(offsets):
        raise ValueError(f"KPARAM offsets are not ordered: {offsets}")
    param_size = max((param.offset + param.size for param in params), default=0)
    num_warps = int(metadata.get("num_warps", 0))
    if num_warps <= 0:
        raise ValueError("Triton metadata has invalid num_warps")
    cluster = tuple(metadata.get("cluster_dims", (1, 1, 1)))
    if len(cluster) != 3:
        raise ValueError(f"invalid cluster_dims {cluster!r}")
    return LaunchABI(
        name=name,
        params=tuple(params),
        param_size=param_size,
        num_warps=num_warps,
        num_ctas=int(metadata.get("num_ctas", 1)),
        block=(32 * num_warps, 1, 1),
        shared=int(metadata.get("shared", 0)),
        cluster_dims=cluster,
        global_scratch_size=int(metadata.get("global_scratch_size", 0)),
        global_scratch_align=int(metadata.get("global_scratch_align", 1)),
        profile_scratch_size=int(metadata.get("profile_scratch_size", 0)),
        profile_scratch_align=int(metadata.get("profile_scratch_align", 1)),
        tensordesc_meta=tuple(metadata.get("tensordesc_meta", ())),
        launch_pdl=bool(metadata.get("launch_pdl", False)),
        launch_cooperative_grid=bool(metadata.get("launch_cooperative_grid", False)),
        metadata=metadata,
    )


def infer_artifact_paths(cubin, ptx=None, metadata=None):
    cubin = Path(cubin)
    stem = cubin.name.removesuffix(".cubin")
    ptx = Path(ptx) if ptx is not None else cubin.with_name(f"{stem}.ptx")
    metadata = (Path(metadata) if metadata is not None
                else cubin.with_name(f"{stem}.metadata.json"))
    return ptx, metadata


def inspect_triton_artifact(cubin, ptx=None, metadata=None):
    cubin = Path(cubin)
    ptx_path, metadata_path = infer_artifact_paths(cubin, ptx, metadata)
    metadata_obj = json.loads(metadata_path.read_text())
    ptx_obj = ptx_path.read_text()
    kparams = extract_params(cubin.read_bytes(), _metadata_name(metadata_obj))
    return build_launch_abi(ptx_obj, metadata_obj, kparams)
