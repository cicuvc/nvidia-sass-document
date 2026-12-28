from __future__ import annotations
import struct
from pathlib import Path
from dataclasses import dataclass, field
from typing import Optional

from . import arch

MASK64 = (1 << 64) - 1

SHT_NULL = 0
SHT_PROGBITS = 1
SHT_SYMTAB = 2
SHT_STRTAB = 3
SHT_NOTE = 7
SHT_NOBITS = 8
SHT_RELA = 4

SHT_CUDA_INFO = 0x70000000
SHT_CUDA_CONST0 = 0x70000001
SHT_CUDA_CALLGRAPH = 0x70000001
SHT_CUDA_COMPAT = 0x70000086

SHF_WRITE = 1
SHF_ALLOC = 2
SHF_EXEC = 4
SHF_INFO_LINK = 0x40
SHF_CUDA_LINK_ONCE = 0x02000000
SHF_CUDA_RETAIN = 0x01000000


class ElfError(Exception):
    pass


# ---------------------------------------------------------------------------
class StringTable:
    def __init__(self):
        self._buf = b"\x00"
        self._offsets: dict[str, int] = {"": 0}

    def add(self, s: str) -> int:
        if s in self._offsets:
            return self._offsets[s]
        off = len(self._buf)
        self._buf += s.encode() + b"\x00"
        self._offsets[s] = off
        return off

    @property
    def size(self) -> int:
        return len(self._buf)

    @property
    def data(self) -> bytes:
        return self._buf


# ---------------------------------------------------------------------------
STB_LOCAL = 0
STB_GLOBAL = 1
STB_WEAK = 2
STT_NOTYPE = 0
STT_OBJECT = 1
STT_FUNC = 2
STT_SECTION = 3
VIS_HIDDEN = 2


@dataclass
class SymEntry:
    name_off: int = 0
    st_info: int = 0
    st_other: int = 0
    st_shndx: int = 0
    st_value: int = 0
    st_size: int = 0


class SymbolTable:
    def __init__(self):
        self.entries: list[SymEntry] = [SymEntry()]

    def add(self, name_off: int, bind: int, type_: int, shndx: int,
            value: int = 0, size: int = 0, other: int = 0) -> int:
        info = (bind << 4) | type_
        idx = len(self.entries)
        self.entries.append(SymEntry(
            name_off=name_off, st_info=info, st_other=other,
            st_shndx=shndx, st_value=value, st_size=size,
        ))
        return idx

    @property
    def size(self) -> int:
        return len(self.entries) * 24

    def serialize(self) -> bytes:
        buf = b""
        for e in self.entries:
            buf += struct.pack("<IBBHQQ", e.name_off, e.st_info,
                               e.st_other, e.st_shndx,
                               e.st_value, e.st_size)
        return buf

    @property
    def first_nonlocal(self) -> int:
        for i, e in enumerate(self.entries):
            if e.st_info >> 4:
                return i
        return len(self.entries)


# ---------------------------------------------------------------------------
@dataclass
class Section:
    name: str = ""
    sh_type: int = SHT_NULL
    sh_flags: int = 0
    content: bytes = b""
    link_idx: int = 0
    info_idx: int = 0
    addralign: int = 1
    entsize: int = 0
    addr: int = 0
    # filled later
    sh_name_off: int = 0
    sh_offset: int = 0
    sh_size: int = 0
    is_nobits: bool = False

    def __post_init__(self):
        self.sh_size = len(self.content) if not self.is_nobits else self.sh_size
        if self.sh_type == SHT_NOBITS:
            self.is_nobits = True

    def serialize_header(self) -> bytes:
        off = self.sh_offset
        sz = self.sh_size
        return struct.pack("<IIQQQQIIQQ",
                           self.sh_name_off, self.sh_type, self.sh_flags,
                           self.addr, off, sz,
                           self.link_idx, self.info_idx,
                           self.addralign, self.entsize)

    def data(self) -> bytes:
        if self.is_nobits:
            return b""
        return self.content


# ---------------------------------------------------------------------------
def eiattr_sval(etype: int, value: int) -> bytes:
    return struct.pack("<BBHI", 4, etype, 4, value)


def eiattr_hval(etype: int, value: int) -> bytes:
    return struct.pack("<BBH", 3, etype, value & 0xFFFF)


def eiattr_bval(etype: int, value: int) -> bytes:
    return struct.pack("<BBBB", 2, etype, value & 0xFF, 0)


def eiattr_nval(etype: int) -> bytes:
    """Empty EIATTR marker (EIFMT_NVAL)."""
    return struct.pack("<BBH", 1, etype, 0)


def eiattr_sval_list(etype: int, values: list[int]) -> bytes:
    payload = struct.pack(f"<{'I' * len(values)}", *values)
    return struct.pack("<BBH", 4, etype, len(payload)) + payload


def eiattr_regcount(func_sym: int, count: int) -> bytes:
    return struct.pack("<BBHII", 4, 0x2f, 8, func_sym, count)


def eiattr_shader_type(func_sym: int, shader_type: int) -> bytes:
    """EIATTR_SHADER_TYPE (0x49) — function-scoped shader-kind tag.

    Values follow the CUBIN ST_* enum (ST_UNKNOWN=0, ST_VSA=1, ST_GS=2,
    ST_TS=3, ST_CS=4, ST_PS=5, ST_TI=6, ST_TRAP=7, ST_ALL=0x7F).  ptxas omits
    it for compute kernels (driver defaults to CS); emitting a PS/VS tag here
    asks the driver to set up that shader context (e.g. the graphics quad
    network that FSWZADD's cross-lane swizzle depends on).
    """
    return struct.pack("<BBHII", 4, 0x49, 8, func_sym, shader_type)


def eiattr_cluster_dims(x: int, y: int, z: int) -> bytes:
    """EIATTR_CTA_PER_CLUSTER (0x3d) — cluster dimensions (x, y, z) as 3 u32.

    Matches ptxas output for ``__cluster_dims__(x,y,z)`` kernels: the record
    is emitted in the per-kernel ``.nv.info.<kernel>`` section (no function
    symbol prefix) with payload (x, y, z).  Must be paired with
    ``eiattr_explicit_cluster()`` (EIATTR_EXPLICIT_CLUSTER 0x3e), an empty
    fmt=1 marker that flags the kernel as an explicitly cluster-capable
    launch.
    """
    return struct.pack("<BBHIII", 4, 0x3d, 12, x, y, z)


def eiattr_explicit_cluster() -> bytes:
    """EIATTR_EXPLICIT_CLUSTER (0x3e) — empty fmt=1 marker (from ptxas)."""
    return b"\x01\x3e\x00\x00"


def eiattr_kparam(ordinal: int, offset: int, size: int) -> bytes:
    # EIATTR_KPARAM_INFO size code (bits 16-31, probed from nvcc): the 16-bit
    # code is (size << 2) | 1, e.g. 4 -> 0x0011, 8 -> 0x0021, 16 -> 0x0041,
    # 256 -> 0x0401.  So a pointer (8) is 0x21 and a 256-byte __grid_constant__
    # CUtensorMap is 0x401.  The old 0x21/0x11 if/else only covered 4/8.
    sz_code = (size << 2) | 1
    flags = (sz_code << 16) | 0xf000
    # EIATTR_KPARAM_INFO payload (matches ptxas, CUDA 12.8):
    #   u32[0] = 0
    #   u32[1] = (param byte offset within the cbank buffer) << 16 | param index
    #   u32[2] = flags (size class in bits 16-31, 0xf000 fixed)
    return struct.pack("<BBHIII", 4, 0x17, 12, 0,
                       (offset << 16) | ordinal, flags)


def eiattr_param_cbank(sym_idx: int, base: int, param_size: int) -> bytes:
    packed = (param_size << 16) | base
    return struct.pack("<BBHII", 4, 0x0a, 8, sym_idx, packed)


# ---------------------------------------------------------------------------
def _minimal_section(name: str) -> bytes:
    """Extract a section's content from the reference nvcc cubin by name."""
    with open(Path(__file__).resolve().parent / "minimal.cubin", "rb") as f:
        d = f.read()
    shoff = struct.unpack("<Q", d[0x28:0x30])[0]
    shnum = struct.unpack("<H", d[0x3C:0x3E])[0]
    secs = [struct.unpack("<IIQQQQIIQQ", d[shoff + i * 64: shoff + (i + 1) * 64])
            for i in range(shnum)]
    stroff = secs[1][4]
    for s in secs:
        end = d.index(b"\x00", stroff + s[0])
        if d[stroff + s[0]:end].decode() == name:
            return d[s[4]:s[4] + s[5]]
    raise ElfError(f"section {name!r} not found in minimal.cubin")


def note_nv_tkinfo(target: str = "sm120") -> bytes:
    """Toolkit NOTE, with its embedded ``-arch`` rewritten for *target*."""
    raw = _minimal_section(".note.nv.tkinfo")
    namesz, descsz, ntype = struct.unpack_from("<III", raw, 0)
    name_padded = (namesz + 3) & ~3
    desc_off = 12 + name_padded
    name = raw[12:12 + namesz]
    desc = raw[desc_off:desc_off + descsz]
    arch_spelling = target.replace("sm", "sm_").encode()
    desc = desc.replace(b"sm_120", arch_spelling)
    return (struct.pack("<III", namesz, len(desc), ntype) +
            name.ljust(name_padded, b"\0") +
            desc.ljust((len(desc) + 3) & ~3, b"\0"))


def note_nv_cuver(target_sm: int = 120) -> bytes:
    raw = bytearray(_minimal_section(".note.nv.cuver"))
    namesz = struct.unpack_from("<I", raw, 0)[0]
    desc_off = 12 + ((namesz + 3) & ~3)
    struct.pack_into("<H", raw, desc_off + 2, target_sm)
    return bytes(raw)


def note_nv_cuinfo(target_sm: int, api_version: int = 0x83) -> bytes:
    """CUDA 13.1 Blackwell-Ultra CUDA-information NOTE.

    sm103 first appeared after the older ``.note.nv.cuver`` version-1
    contract.  CUDA 13.1 emits version 2 plus the CUDA API tag instead.
    """
    name = b"NVIDIA Corp\0"
    desc = struct.pack("<HHI", 2, target_sm, api_version)
    return (struct.pack("<III", len(name), len(desc), 1000) + name + desc)


def debug_frame() -> bytes:
    """.debug_frame template (CIE+FDE) from the reference nvcc cubin.

    cuobjdump -elf rejects any cubin whose section #4 is not .debug_frame
    ("cuobjdump fatal : Invalid ELF") — probed empirically: the section must
    exist at exactly index 4 (right after .symtab, mirroring nvcc), but its
    CONTENT is never parsed (a 4-byte zero stub also passes).  The driver,
    cuobjdump -sass and nvdisasm don't care either way.  We emit the genuine
    nvcc template bytes for fidelity.
    """
    return _minimal_section(".debug_frame")



# ---------------------------------------------------------------------------
class CubinBuilder:
    def __init__(self):
        self._metadata = None
        self._instructions: list[tuple[int, int]] = []
        self._kernel_name = "my_kernel"
        self._regcount = 4
        self._shader_type: int | None = None
        self._exit_offsets: list[int] = []
        self._params: list[tuple[int, int, int]] = []
        self._pragma_attrs: dict[str, str] = {}
        self._shared_mem = 0
        self._cluster_dims: tuple[int, int, int] | None = None

    def set_code(self, instructions: list[tuple[int, int]],
                 kernel_name: str = "my_kernel", *, metadata=None) -> None:
        self._instructions = instructions
        self._metadata = metadata
        self._kernel_name = kernel_name

    def set_params(self, params: list[tuple[int, int, int]]) -> None:
        self._params = params

    def set_regcount(self, count: int) -> None:
        self._regcount = count

    def set_shader_type(self, st: int) -> None:
        self._shader_type = st

    def set_shared_mem(self, size: int) -> None:
        """Static shared-memory size (bytes) → .nv.shared.<kernel> NOBITS
        section so the driver allocates the CTA shared window."""
        self._shared_mem = size

    def set_cluster_dims(self, dims: tuple[int, int, int] | None) -> None:
        """Cluster dimensions (x, y, z) → EIATTR_CTA_PER_CLUSTER + EXPLICIT
        cluster marker, so the driver accepts a cuLaunchKernelEx cluster
        launch for this kernel."""
        self._cluster_dims = dims

    def set_pragma(self, key: str, value: str) -> None:
        self._pragma_attrs[key] = value

    def set_exit_offset(self, offset: int | list[int]) -> None:
        if isinstance(offset, int):
            self._exit_offsets = [offset]
        else:
            self._exit_offsets = list(offset)

    def set_sass(self, instructions: list[tuple[int, int]],
                 exit_offset: int | list[int] | None = None) -> None:
        self._instructions = instructions
        self._metadata = None
        if exit_offset is not None:
            self.set_exit_offset(exit_offset)

    @staticmethod
    def _compute_regcount(instructions: list[tuple[int, int]]) -> int:
        max_reg = 0
        # Opcodes that carry a 32-bit immediate in bits [63:32], which
        # overlaps the [39:32] scan position and must not be read as a
        # register: MOV32I/MOV (0x802), MOV.64 (0x402) and UMOV (0x882).
        # (UMOV's immediate is UImm(32) at [63:32] — its low byte at
        # [39:32] is NOT a register.  A large immediate such as 0xFFFFE
        # (count encoding for mbarrier.init) used to inflate the computed
        # regcount to 264 and fail the launch with OUT_OF_RESOURCES.)
        imm_lo32_opcodes = {
            0x802, 0x402, 0x882,
            0x80c,  # ISETP immediate: bits [55:32] are the comparison value
            # USETMAXREG immediate/UR forms use bits [41:32]/[37:32] for
            # a count or a UNIFORM register, never a GPR.  Treating the low
            # byte of target 0x80 as R128 silently raised REGCOUNT to 136 and
            # changed the direction of the requested reconfiguration.
            0x9c8, 0x3c8,
        }
        for lo, hi in instructions:
            op = lo & 0xFFF
            positions = (16, 24) if op in imm_lo32_opcodes else (16, 24, 32)
            for pos in positions:
                r = (lo >> pos) & 0xFF
                if r < 255:
                    max_reg = max(max_reg, r)
            r = hi & 0xFF
            if r < 255:
                max_reg = max(max_reg, r)
        # regcount must cover max_reg PLUS a 2-register headroom: the GPU
        # reserves the top 2 registers of each 8-register allocation window
        # (usable = [0, regcount-2); see notes/sm90/arch/sm120_findings.md
        # 10).  Also round max_reg+1 UP to a multiple of 8 even when max_reg
        # sits exactly on a window boundary (24, 32, ...) — otherwise that
        # register falls outside the declared window and the kernel faults
        # CUDA_ERROR_ILLEGAL_INSTRUCTION.
        return max(8, ((max_reg + 10) // 8) * 8) if max_reg else 8

    @staticmethod
    def _compute_mbarrier_offsets(instructions: list[tuple[int, int]]) -> list[bytes]:
        """Build EIATTR_MBARRIER_INSTR_OFFSETS entries for the SYNCS
        (mbarrier) instructions in the kernel.

        Each entry is 16 bytes, matching ptxas (CUDA 12.8):
        {u32 instr_offset, u32 address_gpr, u32 displacement, u32 kind_flags}.  The kind flags
        were captured from nvcc-built sm_120 cubins:
          0x00060100 SYNCS.EXCH               (mbarrier.init)
          0x00060101 SYNCS.ARRIVE.A1T0        (mbarrier.arrive)
          0x00060103 SYNCS.ARRIVE.OPTOUT.A1T0 (mbarrier.arrive_drop)
          0x00060106 SYNCS.PHASECHK           (mbarrier.test_wait)
          0x00060108 SYNCS.CCTL.IV            (mbarrier.inval)
          0x0006010a SYNCS.PHASECHK.TRYWAIT   (mbarrier.try_wait)
          0x0006010b SYNCS.ARRIVE.A0TR        (mbarrier.expect_tx/complete_tx)
          0x0006010c SYNCS.ARRIVE.A0TX        (mbarrier.complete_tx)
        """
        def bits(w, hi, lo):
            return (w >> lo) & ((1 << (hi - lo + 1)) - 1)

        entries = []
        for i, (lo, hi) in enumerate(instructions):
            w = (hi << 64) | lo
            op = ((bits(w, 91, 91) << 12) | bits(w, 11, 0))
            # The 4th u32 of each entry packs (byte0 = kind, byte1 = stride
            # flag (1 = MBARRIER_STRIDE_X4), byte2 = the mbarrier ADDRESS
            # register = Ra_URc [71:64], byte3 = 0).  ptxas example:
            # SYNCS.EXCH.64 URZ, [UR7], UR4 -> 0x00070100 (UR7);
            # PHASECHK...TRYWAIT P0, [UR4], RZ -> 0x0004010a (UR4).
            # The register byte must come from the instruction, not a
            # constant (the old hardcoded 0x06 wrote UR6 even when the
            # mbarrier used UR7/UR20).  Note the SYNCS.EXCH form keeps the
            # address in Sa [31:24] (URa); PHASECHK/CCTL/ARRIVE use
            # Ra_URc [71:64].
            mbar_reg = bits(w, 31, 24) if op == 0x15b2 else bits(w, 71, 64)
            flags = None
            if op == 0x15b2:                      # SYNCS.EXCH
                flags = 0x00000100 | (mbar_reg << 16)
            elif op == 0x19a7:                    # SYNCS.ARRIVE
                optout = bits(w, 75, 75)
                retval = bits(w, 74, 73)
                paramtype = bits(w, 86, 84)
                if optout and paramtype in (1, 5):
                    kind = 0x104 if retval == 1 and paramtype == 5 else 0x103
                    flags = kind | (mbar_reg << 16)
                elif paramtype == 1:              # A1T0
                    flags = 0x00000101 | (mbar_reg << 16)
                elif paramtype == 3:              # A0TR
                    flags = 0x0000010b | (mbar_reg << 16)
                elif paramtype == 4:              # A0TX
                    flags = 0x0000010c | (mbar_reg << 16)
                elif retval == 1 and paramtype == 5:  # TMASK.ART0
                    flags = 0x102 | (mbar_reg << 16)
                elif paramtype == 5:
                    flags = 0x101 | (mbar_reg << 16)
                # A1TR (arrive.expect_tx) is intentionally not listed —
                # ptxas omits it from MBARRIER_INSTR_OFFSETS as well.
            elif op == 0x15a7:                    # SYNCS.PHASECHK
                flags = (0x0000010a if bits(w, 72, 72) else 0x00000106) \
                    | (mbar_reg << 16)
            elif op == 0x19b1:                    # SYNCS.CCTL (per-addr)
                flags = 0x00000108 | (mbar_reg << 16)
            if flags is not None:
                gpr = 255 if op == 0x15b2 else bits(w, 31, 24)
                disp = bits(w, 63, 40)
                if disp & (1 << 23):
                    disp |= 0xff000000
                entries.append(struct.pack("<4I", i * 16, gpr, disp, flags))
        return entries

    @staticmethod
    def _compute_num_barriers(instructions: list[tuple[int, int]]) -> int:
        """Reserve all named barriers for register IDs, or max immediate ID + 1."""
        max_bar = -1
        for lo, hi in instructions:
            if (lo & 0xfff) in (0x31d, 0x51d):
                return 16
            if (lo & 0xfff) in (0x91d, 0xb1d):
                n = (lo >> 54) & 0xF  # Sb at [57:54]
                if n > max_bar:
                    max_bar = n
        return max_bar + 1 if max_bar >= 0 else 0

    @property
    def kernel_name(self) -> str:
        return self._kernel_name

    def strip_optional(self) -> int:
        return 0

    # ------------------------------------------------------------------
    def _mangle(self) -> str:
        return f"_Z{len(self._kernel_name)}{self._kernel_name}"

    # ------------------------------------------------------------------
    def build(self) -> bytes:
        mn = self._mangle()
        tcgen05_cta1 = bool(int(
            self._pragma_attrs.get("TCGEN05_1CTA_USED", "0")))
        tcgen05_entry_v1 = bool(int(self._pragma_attrs.get(
            "AT_ENTRY_FRAGMENT_TMEM_CTA1", "0")))
        tcgen05_entry_v2 = bool(int(self._pragma_attrs.get(
            "AT_ENTRY_FRAGMENT_TMEM_CTA1_V2", "0")))
        if tcgen05_entry_v1 and tcgen05_entry_v2:
            raise ValueError(
                "cannot select both AT_ENTRY_FRAGMENT_TMEM_CTA1 and "
                "AT_ENTRY_FRAGMENT_TMEM_CTA1_V2")
        if tcgen05_entry_v1 and not tcgen05_cta1:
            raise ValueError("AT_ENTRY_FRAGMENT_TMEM_CTA1 requires "
                             "TCGEN05_1CTA_USED")
        if tcgen05_entry_v2 and not tcgen05_cta1:
            raise ValueError("AT_ENTRY_FRAGMENT_TMEM_CTA1_V2 requires "
                             "TCGEN05_1CTA_USED")
        shstr = StringTable()
        strtab = StringTable()
        symtab = SymbolTable()
        secs: list[Section] = []

        def sec(name, type_, content=b"", flags=0, link=0, info=0,
                align=4, entsize=0, nobits=False):
            s = Section(name=name, sh_type=type_, sh_flags=flags,
                        content=content, link_idx=link, info_idx=info,
                        addralign=align, entsize=entsize)
            if nobits or type_ == SHT_NOBITS:
                s.is_nobits = True
                s.sh_size = len(content) if content else 0
                s.content = b""
            secs.append(s)
            return s

        # Section 0: NULL (mandatory)
        secs.append(Section())

        # Section 1: .shstrtab
        sec(".shstrtab", SHT_STRTAB, align=1)

        # 2: .strtab
        sec(".strtab", SHT_STRTAB, align=1)

        # 3: .symtab
        sec(".symtab", SHT_SYMTAB, align=8, entsize=24)

        # 4: .debug_frame — MUST be section index 4 (immediately after
        # .symtab, mirroring every nvcc cubin): cuobjdump -elf rejects the
        # file as "Invalid ELF" when .debug_frame is missing or sits at any
        # other index.  Both arches need it (sm_90 and sm_120 nvcc cubins
        # alike).  Content is not validated by cuobjdump; we emit the nvcc
        # template anyway.
        sec(".debug_frame", SHT_PROGBITS, content=debug_frame(), align=1)

        # 5/6: .note.nv.tkinfo / .note.nv.cuver — Blackwell-only (nvcc sm90
        # cubins carry no note sections; these template bytes would be
        # rejected on Hopper with CUDA_ERROR_NO_BINARY_FOR_GPU).  sm100,
        # sm103 and sm120 share the Blackwell note/compat container ABI.
        _is_blackwell = arch.current().name in (
            "sm100", "sm100a", "sm103", "sm103a", "sm120")
        if _is_blackwell:
            sec(".note.nv.tkinfo", SHT_NOTE,
                content=note_nv_tkinfo(arch.current().name),
                flags=SHF_CUDA_LINK_ONCE)
            target_sm = int(arch.current().name[2:].rstrip("a"))
            if arch.current().name in ("sm103", "sm103a"):
                sec(".note.nv.cuinfo", SHT_NOTE,
                    content=note_nv_cuinfo(target_sm),
                    flags=SHF_INFO_LINK | SHF_CUDA_RETAIN)
            else:
                sec(".note.nv.cuver", SHT_NOTE,
                    content=note_nv_cuver(target_sm),
                    flags=SHF_INFO_LINK | SHF_CUDA_RETAIN)

        # Build symbols early so the EIATTR sections below can reference the
        # correct function / constant0 symbol indices (symbols are fixed-order:
        # NULL(0), .text(1), reservedSmem(2), alias(3), callgraph(4),
        # function(5), constant0(6)). The hardcoded 6/7 that mirrored a ptxas
        # cubin's ordering was wrong for this layout and silently detached the
        # device REGCOUNT EIATTR from the kernel (defaulting the driver to a
        # small register file, which faults on R14+).
        sym_text = symtab.add(strtab.add(f".text.{mn}"),
                              STB_LOCAL, STT_SECTION, 0)
        # nvcc places the shared-section symbol second (STT_SECTION), right
        # after .text — the driver links a kernel's static shared window to
        # this symbol.
        sym_shared = None
        if self._shared_mem:
            sym_shared = symtab.add(strtab.add(f".nv.shared.{mn}"),
                                    STB_LOCAL, STT_SECTION, 0)
        if tcgen05_cta1:
            # Reserved-shared ABI consumed by the driver's TMEM entry/exit
            # fragment machinery.  The unusual weak/undefined offset+cap
            # symbols and STO_RESERVED_SHARED alias match ptxas exactly.
            sym_rsm = symtab.add(strtab.add(".nv.reservedSmem.offset0"),
                                 STB_WEAK, STT_OBJECT, 0,
                                 value=0x40, size=4)
            sym_rsm_sec = symtab.add(strtab.add(".nv.shared.reserved.0"),
                                     STB_LOCAL, STT_SECTION, 0)
            sym_rsma = symtab.add(
                strtab.add("__nv_reservedSMEM_offset_0_alias"),
                STB_WEAK, STT_NOTYPE, 0, value=0x40, other=0xa0)
            if tcgen05_entry_v2:
                # CUDA 13.x V2 replaced the three named V1 words with one
                # opaque 32-byte partition.  The driver entry/exit fragments
                # own its internal layout.
                sym_tcgen05_partition = symtab.add(
                    strtab.add("__nv_reservedSMEM_tcgen05_partition"),
                    STB_WEAK, STT_OBJECT, 0, value=0x40, size=0x20)
            else:
                sym_alloc_phase = symtab.add(
                    strtab.add("__nv_reservedSMEM_allocation_phase"),
                    STB_WEAK, STT_OBJECT, 0, value=0x40, size=1)
                sym_atexit_pc = symtab.add(
                    strtab.add("__nv_reservedSMEM_devtool_atexit_pc"),
                    STB_WEAK, STT_OBJECT, 0, value=0x48, size=8)
                sym_alloc_mask = symtab.add(
                    strtab.add("__nv_reservedSMEM_allocation_mask"),
                    STB_WEAK, STT_OBJECT, 0, value=0x50, size=4)
            sym_rsm_cap = symtab.add(strtab.add(".nv.reservedSmem.cap"),
                                     STB_WEAK, STT_OBJECT, 0,
                                     value=0x400, size=4)
        else:
            sym_rsm = symtab.add(strtab.add(".nv.reservedSmem.offset0"),
                                 STB_LOCAL, STT_OBJECT, 0,
                                 value=0x40, size=4, other=VIS_HIDDEN)
            sym_rsma = symtab.add(
                strtab.add("__nv_reservedSMEM_offset_0_alias"),
                STB_GLOBAL, STT_NOTYPE, 0, value=0x40)
        sym_cg = symtab.add(strtab.add(".nv.callgraph"),
                            STB_LOCAL, STT_SECTION, 0)
        # st_other bit 4 = STO_ENTRY (cuobjdump -symbols prints 0x10 as
        # STO_ENTRY): marks the symbol as a kernel entry point.  Without it
        # the cubin loads and runs normally, but ncu's counter-enabled replay
        # launch fails with "LaunchFailed" for kernels that touch memory.
        # Verified on sm_120 as a flag bit, not an index: any value with 0x10
        # set passes (0x11/0x30/0x90), values without it fail (0x01/0x20).
        # regcount/st_size are irrelevant.
        sym_func = symtab.add(strtab.add(mn), STB_GLOBAL, STT_FUNC, 0,
                              size=len(self._instructions) * 16,
                              other=0x10)
        sym_c0 = symtab.add(strtab.add(f".nv.constant0.{mn}"),
                            STB_LOCAL, STT_SECTION, 0)

        # 7: .nv.info (device-wide)
        regcount = self._regcount
        exit_offsets = self._exit_offsets.copy()
        # Auto-compute regcount from instructions — latest register used
        if self._instructions:
            computed = (max(8, ((self._metadata.max_gpr + 10) // 8) * 8) if self._metadata
                        else self._compute_regcount(self._instructions))
            # An explicit MAXREG_COUNT is authoritative.  This is required
            # for USETMAXREG experiments: inflating the entry REGCOUNT from
            # instruction-bit heuristics changes the CTA-pool accounting and
            # can reverse an INC/DEC direction.  Sources that omit the pragma
            # retain the conservative auto-growth behavior.
            if ("MAXREG_COUNT" not in self._pragma_attrs and
                    "REGCOUNT" not in self._pragma_attrs and
                    computed > regcount):
                regcount = computed
            # Auto-compute EXIT offsets — all EXIT instructions
            if self._metadata and not exit_offsets:
                exit_offsets = self._metadata.exits
            elif not exit_offsets:
                exit_opcode = 0x94d  # EXIT opcode at bits [11:0]
                for i, (lo, hi) in enumerate(self._instructions):
                    if (lo & 0xFFF) == exit_opcode:
                        exit_offsets.append(i * 16)
        nv_info = eiattr_regcount(sym_func, regcount)
        if self._shader_type is not None:
            nv_info += eiattr_shader_type(sym_func, self._shader_type)
        # Leaf-entry spill frames use equal FRAME_SIZE and MIN_STACK_SIZE
        # records. See notes/sm120/arch/local_memory_backing_va.md.
        frame = int(self._pragma_attrs.get("FRAME_SIZE", "0"))
        if not 0 <= frame <= 0xffffffff or frame % 8:
            raise ValueError("FRAME_SIZE must be an 8-byte aligned uint32 byte count")
        nv_info += struct.pack("<BBHII", 4, 0x11, 8, sym_func, frame)  # FRAME_SIZE
        nv_info += struct.pack("<BBHII", 4, 0x12, 8, sym_func, frame)  # MIN_STACK_SIZE
        if not frame:  # retain the original frameless image byte for byte
            nv_info += struct.pack("<BBHII", 4, 0x23, 8, sym_func, 0)  # MAX_STACK_SIZE
        sec(".nv.info", SHT_CUDA_INFO, content=nv_info)

        # 8: .nv.info.<mangled> (per-kernel)
        has_reg_reconfig = self._metadata.reg_reconfiguration if self._metadata else any(
            ((((hi >> 27) & 1) << 12) | (lo & 0xfff)) in (0x19c8, 0x13c8)
            for lo, hi in self._instructions
        )
        # CUDA 13.1 is the first local toolkit observed to emit the V2
        # contract and tags it API 0x83.  V1 retains the CUDA 12.8 value.
        buf = eiattr_sval(0x37, 0x83 if tcgen05_entry_v2 else 0x80)
        for ordinal, offset, size in self._params:
            buf += eiattr_kparam(ordinal, offset, size)
        # A tcgen05.alloc.cta_group::1 kernel needs entry-time allocator
        # state prepared by the driver.  ptxas emits these three markers as
        # a unit: TMEM_CTA1 in AT_ENTRY_FRAGMENTS, reserved shared-memory
        # use, and TCGEN05_1CTA_USED.  Merely encoding UTCATOMSWS is not
        # sufficient to create that state.
        if tcgen05_cta1:
            # Entry-fragment enum: 4=TMEM_CTA1, 6=TMEM_CTA1_V2.  Keep V1 as
            # the compatibility default; V2 must be explicit in source so a
            # probe never silently changes loader ABI with the CUDA version.
            entry_fragment = 6 if tcgen05_entry_v2 else 4
            buf += eiattr_sval(0x4f, entry_fragment)
            buf += eiattr_nval(0x41)     # RESERVED_SMEM_USED
        buf += eiattr_hval(0x50, 0)    # SPARSE_MMA_MASK
        if tcgen05_cta1:
            buf += eiattr_nval(0x51)     # TCGEN05_1CTA_USED
        if tcgen05_entry_v2:
            # CUDA 13.1/13.4 both emit this V2 ABI/version marker.  Current
            # cuobjdump names it "unknown Attribute".
            buf += eiattr_hval(0x5f, 0x101)
        maxreg_count = int(self._pragma_attrs.get("MAXREG_COUNT", 0xff))
        buf += eiattr_hval(0x1b, maxreg_count)  # MAXREG_COUNT
        # Match ptxas: every kernel containing PTX setmaxnreg/USETMAXREG is
        # tagged EIATTR_REG_RECONFIG.  Current sm_120 hardware also executed
        # without the marker, so this is metadata fidelity rather than the
        # mechanism that enables the instruction.
        if has_reg_reconfig:
            buf += eiattr_nval(0x54)  # REG_RECONFIG
        int_wide = self._pragma_attrs.get("INT_WARP_WIDE_OFFSETS")
        if int_wide:
            values = [int(v, 0) for v in int_wide.split(",")]
            buf += eiattr_sval_list(0x31, values)
        coop = self._pragma_attrs.get("COOP_GROUP_INSTR_OFFSETS")
        if coop:
            values = [int(v, 0) for v in coop.split(",")]
            # One mask-register id accompanies each cooperative-group
            # instruction offset.  -1 means no explicit mask GPR for that
            # instruction.  The count is not universally five: nvcc's V1
            # multi-warp allocator has four cooperative-group sites.
            masks_s = self._pragma_attrs.get("COOP_GROUP_MASK_REGIDS")
            masks = ([int(v, 0) for v in masks_s.split(",")]
                     if masks_s else [0xffffffff] * len(values))
            if len(masks) != len(values):
                raise ValueError(
                    "COOP_GROUP_MASK_REGIDS count must match "
                    "COOP_GROUP_INSTR_OFFSETS count")
            buf += eiattr_sval_list(0x29, masks)
            buf += eiattr_sval_list(0x28, values)
        # tcgen05's allocator permit is represented by one 0x80-sized VRC
        # SM-pool allocation.  This exactly matches ptxas for CTA-group::1.
        buf += eiattr_bval(0x4a, 0x80 if tcgen05_cta1 else 0)
        # EXIT_INSTR_OFFSETS — one or more 4-byte offsets
        if exit_offsets:
            exit_buf = struct.pack(f"<{'I' * len(exit_offsets)}",
                                   *exit_offsets)
            buf += struct.pack("<BBH", 4, 0x1c, len(exit_buf)) + exit_buf
        # ptxas records a zero call/reconvergence-stack requirement for its
        # tcgen05 allocator lowering even though its guardrail CALL/RET pairs
        # are NOINC/NODEC.  It is semantically redundant but part of the V1
        # per-kernel metadata contract we mirror.
        if tcgen05_cta1:
            buf += eiattr_sval(0x1e, 0)  # CRS_STACK_SIZE
        # NUM_BARRIERS — named barriers used by BAR.SYNC
        if self._instructions:
            num_bar = self._metadata.barriers if self._metadata else self._compute_num_barriers(self._instructions)
            if num_bar:
                buf += eiattr_bval(0x4c, num_bar)
        # MBARRIER_INSTR_OFFSETS — SYNCS.EXCH / SYNCS.PHASECHK offsets
        if self._instructions:
            mbar_offs = self._metadata.mbarriers if self._metadata else self._compute_mbarrier_offsets(self._instructions)
            if mbar_offs:
                off_buf = b"".join(mbar_offs)
                buf += struct.pack("<BBH", 4, 0x39, len(off_buf)) + off_buf
                # NUM_MBARRIERS — 0xffff if unknown (no CFG), override via #pragma
                num_mbar = int(self._pragma_attrs.get("NUM_MBARRIERS", 0xffff))
                buf += eiattr_hval(0x38, num_mbar)
        if self._cluster_dims is not None:
            buf += eiattr_cluster_dims(*self._cluster_dims)
            buf += eiattr_explicit_cluster()
        total_ps = max((off + sz for _, off, sz in self._params), default=0)
        param_base = arch.current().param_base
        buf += eiattr_hval(0x19, total_ps)  # CBANK_PARAM_SIZE
        buf += eiattr_param_cbank(sym_c0, param_base, total_ps)  # PARAM_CBANK
        buf += eiattr_sval(0x36, 8 if tcgen05_cta1 else 0)  # SW_WAR
        sec(f".nv.info.{mn}", SHT_CUDA_INFO, content=buf,
            flags=SHF_INFO_LINK)

        # 9: .nv.compat — Blackwell driver expectation; nvcc sm90 cubins carry
        # no compat section.
        if _is_blackwell:
            if tcgen05_entry_v2:
                if arch.current().name in ("sm103", "sm103a"):
                    # CUDA 13.1 sm103a omits the sm100 TCGEN05_MMA compat
                    # record and disables opportunistic fastpath finalize.
                    compat = bytes([
                        0x02, 0x09, 0x01, 0x00,
                        0x02, 0x02, 0x02, 0x00,
                        0x03, 0x07, 0x01, 0x01,
                        0x02, 0x03, 0x00, 0x00,
                        0x04, 0x0b, 0x08, 0x00,
                        0x00, 0x00, 0x00, 0x00,
                        0x00, 0x00, 0x00, 0x00,
                    ])
                else:
                    # Exact CUDA 13.1 sm100 V2 compatibility contract:
                    # accelerator target=1, ISA class=2, tcgen05=5,
                    # ABI marker 0x101, tensormap=0, fastpath={9,0}.
                    compat = bytes([
                        0x02, 0x09, 0x01, 0x00,
                        0x02, 0x02, 0x02, 0x00,
                        0x02, 0x05, 0x05, 0x00,
                        0x03, 0x07, 0x01, 0x01,
                        0x02, 0x03, 0x00, 0x00,
                        0x04, 0x0b, 0x08, 0x00,
                        0x09, 0x00, 0x00, 0x00,
                        0x00, 0x00, 0x00, 0x00,
                    ])
            else:
                compat = bytes([
                    0x02, 0x02, 0x03 if tcgen05_cta1 else 0x01, 0x00,
                                             # ISA_CLASS=3 for V1 allocator
                    0x02, 0x05, 0x05, 0x00,  # TCGEN05_MMA=5
                    0x02, 0x03, 0x00, 0x00,  # TENSORMAP_V1=0
                    0x02, 0x06, 0x01, 0x00,  # OPPORTUNISTIC_FINALIZATION=1
                ])
            sec(".nv.compat", SHT_CUDA_COMPAT, content=compat)

        # 10: .nv.callgraph
        cg = struct.pack("<8i", 0, -1, 0, -2, 0, -3, 0, -4)
        sec(".nv.callgraph", SHT_CUDA_CALLGRAPH, content=cg, entsize=8)

        # 11: .text.<mangled>
        raw = b"".join(struct.pack("<QQ", lo & MASK64, hi & MASK64)
                       for lo, hi in self._instructions)
        min_text = 256
        if len(raw) < min_text:
            nop = struct.pack("<QQ", 0x0000000000007918, 0x000fc00000000000)
            raw += nop * ((min_text - len(raw)) // 16 + 1)
            raw = raw[:min_text]
        sec(f".text.{mn}", SHT_PROGBITS, content=raw,
            flags=SHF_ALLOC | SHF_EXEC, align=128)

        # 13: .nv.shared.reserved.0 (NOBITS)
        # tcgen05's software allocator uses the reserved words at 0x40 and
        # 0x50; ptxas therefore grows this otherwise-0x40 section to 0x54.
        reserved_smem_size = (0x60 if tcgen05_entry_v2 else
                              (0x54 if tcgen05_cta1 else 0x40))
        sec(".nv.shared.reserved.0", SHT_NOBITS,
            content=b"\x00" * reserved_smem_size,
            flags=SHF_WRITE | SHF_ALLOC, align=1, nobits=True)

        # 13b: .nv.shared.<kernel> — static shared memory the kernel uses
        # (LDS/STS window).  The driver allocates this many bytes per CTA.
        # flags = SHF_WRITE|SHF_ALLOC|SHF_INFO_LINK (0x43), matching nvcc —
        # the SHF_INFO_LINK bit is what marks it as the real shared image.
        # nvcc pads the declared size by 0x400 (the CTA shared base window):
        # 16KB of __shared__ -> a 0x4400 section, so usable = size - 0x400.
        if self._shared_mem:
            sec(f".nv.shared.{mn}", SHT_NOBITS, content=b"\x00" * (self._shared_mem + 0x400),
                flags=SHF_WRITE | SHF_ALLOC | SHF_INFO_LINK, align=4, nobits=True)

        # 14: .nv.constant0._Z<name>
        c0_size = arch.current().param_base + total_ps
        sec(f".nv.constant0.{mn}", SHT_PROGBITS, content=b"\x00" * c0_size,
            flags=SHF_ALLOC | SHF_INFO_LINK)

        if "CONSTANT3" in self._pragma_attrs:
            image = bytes.fromhex(self._pragma_attrs["CONSTANT3"][2:])
            sec(".nv.constant3", SHT_PROGBITS, content=image,
                flags=SHF_ALLOC, align=16)

        # ---------------------------------------------------------------
        # Build string tables
        for s in secs:
            s.sh_name_off = shstr.add(s.name)

        strtab.add(".nv.reservedSmem.offset0")
        strtab.add("__nv_reservedSMEM_offset_0_alias")
        for s in secs:
            strtab.add(s.name)
        strtab.add(mn)

        # Fix shndx
        text_sec_name = f".text.{mn}"
        shmem_sec_name = ".nv.shared.reserved.0"
        cg_sec_name = ".nv.callgraph"
        c0_sec_name = f".nv.constant0.{mn}"
        shared_sec_name = f".nv.shared.{mn}" if self._shared_mem else None

        for i, s in enumerate(secs):
            if s.name == text_sec_name:
                text_sec_idx = i
            if s.name == shmem_sec_name:
                shmem_sec_idx = i
            if s.name == cg_sec_name:
                cg_sec_idx = i
            if s.name == c0_sec_name:
                c0_sec_idx = i
            if shared_sec_name and s.name == shared_sec_name:
                shared_sec_idx = i

        symtab.entries[sym_text].st_shndx = text_sec_idx
        if tcgen05_cta1:
            symtab.entries[sym_rsm_sec].st_shndx = shmem_sec_idx
            symtab.entries[sym_rsma].st_shndx = shmem_sec_idx
            if tcgen05_entry_v2:
                symtab.entries[sym_tcgen05_partition].st_shndx = shmem_sec_idx
            else:
                symtab.entries[sym_alloc_phase].st_shndx = shmem_sec_idx
                symtab.entries[sym_atexit_pc].st_shndx = shmem_sec_idx
                symtab.entries[sym_alloc_mask].st_shndx = shmem_sec_idx
        else:
            symtab.entries[sym_rsm].st_shndx = shmem_sec_idx
            symtab.entries[sym_rsma].st_shndx = shmem_sec_idx
        symtab.entries[sym_cg].st_shndx = cg_sec_idx
        symtab.entries[sym_func].st_shndx = text_sec_idx
        symtab.entries[sym_c0].st_shndx = c0_sec_idx
        if sym_shared is not None:
            symtab.entries[sym_shared].st_shndx = shared_sec_idx
            # The .nv.shared.<kernel> section's sh_info must point at the
            # .text.<kernel> section index — that is what links the shared
            # allocation to this kernel's code section.
            secs[shared_sec_idx].info_idx = text_sec_idx

        # Fix link/info
        symtab_idx = next(i for i, s in enumerate(secs) if s.name == ".symtab")
        strtab_idx = next(i for i, s in enumerate(secs) if s.name == ".strtab")
        secs[symtab_idx].link_idx = strtab_idx
        secs[symtab_idx].info_idx = sym_func

        nvinfo_krn_name = f".nv.info.{mn}"
        for i, s in enumerate(secs):
            if s.name == ".nv.info":
                s.link_idx = symtab_idx
            if s.name == nvinfo_krn_name:
                s.link_idx = symtab_idx
                s.info_idx = text_sec_idx
            if s.name == ".nv.callgraph":
                s.link_idx = symtab_idx
            if s.name in (".note.nv.cuver", ".note.nv.cuinfo"):
                for j, sj in enumerate(secs):
                    if sj.name == ".note.nv.tkinfo":
                        s.link_idx = j
                    if sj.name == ".nv.compat":
                        s.info_idx = j
            if s.name == text_sec_name:
                s.link_idx = symtab_idx
                s.info_idx = sym_func
            if s.name == c0_sec_name:
                s.info_idx = text_sec_idx

        shstrtab_idx = next(i for i, s in enumerate(secs)
                            if s.name == ".shstrtab")

        # Assign section data
        for s in secs:
            if s.name == ".shstrtab":
                s.content = shstr.data
                s.sh_size = shstr.size
            if s.name == ".strtab":
                s.content = strtab.data
                s.sh_size = strtab.size
            if s.name == ".symtab":
                s.content = symtab.serialize()
                s.sh_size = symtab.size

        # Layout: ELF header first, then section data, then section headers.
        # NOBITS sections share the current offset (occupy no file space).
        cur = 64
        for s in secs:
            if s.sh_type == SHT_NULL:
                s.sh_offset = 0
                continue
            if s.is_nobits:
                s.sh_offset = cur  # same as current — next PROGBITS
                continue
            al = max(s.addralign, 1)
            cur = (cur + al - 1) & ~(al - 1)
            s.sh_offset = cur
            s.sh_size = max(s.sh_size, len(s.content))
            cur += s.sh_size

        shdr_off = cur
        shdr_size = len(secs) * 64

        cfg = arch.current()
        ehdr = struct.pack("<16sHHIQQQIHHHHHH",
                           bytes([
                               0x7f, ord("E"), ord("L"), ord("F"),
                               2, 1, 1, cfg.elf_osabi, cfg.elf_abiver,
                               0, 0, 0, 0, 0, 0, 0,
                           ]),
                           2, 190, 1, 0, 0, shdr_off,
                           cfg.elf_flags, 64, 0, 0, 64,
                           len(secs), shstrtab_idx,
                           )

        # Assemble: ELF header + section data + section headers
        buf = bytearray(ehdr)
        # Write section data
        for s in secs:
            d = s.data()
            if d:
                # Pad to alignment
                al = max(s.addralign, 1)
                pad = (al - (len(buf) % al)) % al
                if pad:
                    buf.extend(b"\x00" * pad)
                buf.extend(d)
        # Write section headers at the end
        for s in secs:
            buf += s.serialize_header()

        return bytes(buf)
