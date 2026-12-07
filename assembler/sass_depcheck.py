"""Scoreboard/dependency checking for hand-built SASS.

Implements AUTO_DEP_ANALYSIS.md §8 (V2, CFG): a product of two lattices —
an identity lattice of outstanding scoreboard claims (gen/kill reaching-
definitions) and a per-SB count upper-bound lattice (for DEPBAR.LE partial
drains).  Runs after matching, before encoding, on every kernel assembly.

Diagnostics (all warning-level by default; strict turns them into errors):
    missing_req        consumer reads a variable-latency result without a
                       covering `req` on the producer's SB
    anti_dep           writer clobbers a register a late reader (store /
                       gather) still needs, without waiting its `rd` SB
    missing_wr_sb      variable-latency result is not given a `wr` SB yet is
                       consumed
    divergent_retarget SB re-targeted while a *predicated* claim on it is
                       still outstanding (ITS warp-split hazard)
    sb_capacity        per-SB in-flight upper bound exceeds the 6-bit tally
                       cap without an intervening drain
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from typing import Optional

from .sass_cond import ConditionEvaluator

# --------------------------------------------------------------------------
# Latency classes (from INST_TYPE_* in the instruction DB)
# --------------------------------------------------------------------------
COUPLED = 0            # COUPLED_MATH / COUPLED_EMULATABLE — no SB protocol
RD_SCBD = 1            # DECOUPLED_RD_SCBD / MIO_RD_SCBD — late-read `rd`
RD_WR_SCBD = 2         # DECOUPLED_RD_WR_SCBD / MIO_RD_WR_SCBD
BRU = 3                # DECOUPLED_BRU_DEPBAR_RD_SCBD — branch
WR_SCBD = 4            # DECOUPLED_WR_SCBD — result `wr`, no read obligation
RD_NOREQ = 5           # DECOUPLED_RD_NOREQ_SCBD / BRU_DEPBAR_RD_NOREQ
WR_NOREQ = 6           # DECOUPLED_WR_NOREQ_SCBD

_INST_CLASS = {
    "INST_TYPE_COUPLED_MATH": COUPLED,
    "INST_TYPE_COUPLED_EMULATABLE": COUPLED,
    "INST_TYPE_COUPLED_EMULATABLE_NORD_SCBD": COUPLED,
    "INST_TYPE_COUPLED_EMULATABLE_NOWR_SCBD": COUPLED,
    "INST_TYPE_COUPLED_EMULATABLE_NORD_NOWR_SCBD": COUPLED,
    "INST_TYPE_MATH": COUPLED,
    "INST_TYPE_DECOUPLED_RD_SCBD": RD_SCBD,
    "INST_TYPE_MIO_RD_SCBD": RD_SCBD,
    "INST_TYPE_DECOUPLED_RD_WR_SCBD": RD_WR_SCBD,
    "INST_TYPE_MIO_RD_WR_SCBD": RD_WR_SCBD,
    "INST_TYPE_DECOUPLED_WR_SCBD": WR_SCBD,
    "INST_TYPE_DECOUPLED_RD_NOREQ_SCBD": RD_NOREQ,
    "INST_TYPE_DECOUPLED_WR_NOREQ_SCBD": WR_NOREQ,
    "INST_TYPE_DECOUPLED_BRU_DEPBAR_RD_SCBD": BRU,
    "INST_TYPE_DECOUPLED_BRU_DEPBAR_RD_NOREQ_SCBD": RD_NOREQ,
}
# classes whose result must carry a `wr` SB
_WR_CLASSES = {RD_WR_SCBD, WR_SCBD}
# classes whose register reads are "late" (after issue → anti-dep exposure)
_LATE_RD_CLASSES = {RD_SCBD, RD_WR_SCBD}
# classes that may carry a `rd` scoreboard for late reads
_RD_CLASSES = {RD_SCBD, RD_WR_SCBD}

# --------------------------------------------------------------------------
# Def/use slot-name conventions (see AUTO_DEP_ANALYSIS §7.2)
# --------------------------------------------------------------------------
_DEF_REG_SLOTS = {"Rd", "Rd2", "URd"}
_DEF_PRED_SLOTS = {"Pd", "Pu", "Pv", "Pnz", "Pp"}
_USE_REG_SLOTS = {
    "Ra", "Rb", "Rc", "Re", "URa", "URb", "URc", "Sb",
    "Ra_URb", "Ra_URc", "Ra_URd",
}
_GUARD_SLOTS = {"Pg", "UPg"}
_SRC_SIZE_KEY = {"Ra": "ISRC_A_SIZE", "Rb": "ISRC_B_SIZE", "Rc": "ISRC_C_SIZE",
                 "Re": "ISRC_E_SIZE"}

# address slots (read at issue, not late) for memory/DECOUPLED-RD instructions
_ADDR_SLOTS = {"Ra", "Ra_URb", "Ra_URc", "URa", "URb", "URc"}

# CFG edge construction.
#
# Block-end determination comes from the ISA spec, not a hand-picked list:
#   MEM_SCBD_TYPE == "BB_ENDING_INST"  (BRA/JMP/BRX/BRXU/JMX/JMXU, CALL, RET,
#                                       EXIT, KILL, BREAK, BPT)
#   BRANCH_TYPE in {BRT_RETURN, BRT_BRANCHOUT}   (RET/RTT, EXIT/KILL)
#   (RTT is BRT_RETURN but its MEM_SCBD_TYPE is BARRIER_INST — covered by the
#   BRANCH_TYPE half; see notes/sm90/arch/memory_model.md.)
# Convergence barriers change participation and fall through on sm_120.
_BSSY_MN = {"BSSY", "BSYNC", "BREAK"}
_INDIRECT = {"BRX", "BRXU", "JMP", "JMX", "JMXU"}   # conservative any-successor
_BRT_END = {"BRT_RETURN", "BRT_BRANCHOUT"}           # no successor edge


def _is_block_ender(info) -> bool:
    return (info is not None
            and (info.mem_scbd_type == "BB_ENDING_INST"
                 or info.branch_type in _BRT_END))

REG = "R"
UREG = "UR"
PRED = "P"


def _rk(file: str, index: int) -> tuple[str, int]:
    return (file, index)


@dataclass
class Claim:
    """An outstanding scoreboard usage (wr or rd)."""
    idx: int                 # producing instruction index
    kind: str                # 'wr' | 'rd'
    sb: int                  # 0..5 (7 = none never reaches here)
    regs: set                # covered registers (RegKey)
    predicated: bool = False

    def __hash__(self):
        return hash((self.idx, self.kind, self.sb))


@dataclass
class Diagnostic:
    instr_idx: int
    code: str
    message: str
    reg: Optional[str] = None
    sb: Optional[int] = None
    producer_idx: Optional[int] = None


@dataclass
class InstrInfo:
    idx: int
    mnemonic: str
    cls: int
    defs: set = field(default_factory=set)        # RegKey
    def_preds: set = field(default_factory=set)   # RegKey (predicate defs)
    uses: set = field(default_factory=set)        # RegKey (all reads)
    late_uses: set = field(default_factory=set)   # data reads exposed to anti-dep
    partial_defs: set = field(default_factory=set)
    guards: set = field(default_factory=set)      # predicate guards read
    wr_sb: int = 7
    rd_sb: int = 7
    req_bits: set = field(default_factory=set)
    predicated: bool = False
    depbar_targets: list = field(default_factory=list)  # (sb, cnt_or_None)
    branch: dict = field(default_factory=dict)    # CFG edge info
    stall: int = 1
    mem_scbd_type: str = "BARRIER_INST"   # from PROPERTIES (BB_ENDING_INST etc.)
    fallthrough: bool | None = None
    branch_type: str = ""                 # from PROPERTIES (BRT_* or "")


# --------------------------------------------------------------------------
# extract per-instruction def/use/latency from (inst, match)
# --------------------------------------------------------------------------
def _slot_regs(slot_name: str, slot_map: dict) -> Optional[int]:
    """Starting register number for a slot, or None if RZ/unset."""
    v = slot_map.get(slot_name)
    if v is None:
        return None
    return v if v not in (63, 255) else None   # URZ == 63 in the UR domain


def _eval_size(db: dict, variant: dict, slot_map: dict, key: str) -> Optional[int]:
    preds = variant.get("predicates", {})
    expr = preds.get(key)
    if not expr:
        return None
    return ConditionEvaluator(db, slot_map).eval_int(expr)


def classify(inst_type: str) -> int:
    return _INST_CLASS.get(inst_type, COUPLED)


def depbar_targets(slots):
    """Named LE threshold (None for a UR) and independently zero-drained list."""
    sb = slots.get('sbidx')
    if sb is not None and sb < 6:
        yield sb, slots.get('cnt')
    mask = slots.get('scoreboard_list', 0)
    for sb in range(6):
        if mask & (1 << sb):
            yield sb, 0


def _legacy_effects(info, variant, slot_map, db):
    # dest width (bits) from IDEST_SIZE; None -> 32
    idest = _eval_size(db, variant, slot_map, "IDEST_SIZE")
    n_dest = (idest or 32) // 32
    indexed_rf = any(s["type"] == "RF"
                     for s in variant["format"]["slots"])

    # def registers: first FORMAT def-reg slot (type Register/Uniform) that
    # has a value expands to n_dest registers.  Only trust slots that exist
    # in FORMAT — slot_map may carry default filler names (e.g. LDCU's "Rd").
    for s in variant["format"]["slots"]:
        # In an indexedRF class URd is a read-only selector for a dynamic GPR
        # destination, not a uniform-register destination.
        if indexed_rf and s["name"] == "URd":
            continue
        nm = s["name"]
        if nm not in _DEF_REG_SLOTS:
            continue
        if s["type"] not in ("Register", "NonZeroRegister", "UniformRegister"):
            continue
        start = _slot_regs(nm, slot_map)
        if start is None:
            continue
        if nm.startswith("UR"):
            info.defs = {_rk(UREG, start + k) for k in range(n_dest)}
        else:
            info.defs = {_rk(REG, start + k) for k in range(n_dest)}
        break

    # def predicates: Pu/Pv/Pnz/Pp/Pd with value != 7 (PT = not written)
    for s in variant["format"]["slots"]:
        nm = s["name"]
        if nm not in _DEF_PRED_SLOTS:
            continue
        if s["type"] != "Predicate":
            continue
        v = slot_map.get(nm)
        if v is not None and v != 7 and v < 8:
            info.def_preds.add(_rk(PRED, v))

    # uses: source register slots (incl. desc UR, address base).  Address
    # slots read at issue; for DECOUPLED_RD instructions the *data* sources
    # are late reads (anti-dependency exposure).
    for s in variant["format"]["slots"]:
        nm = s["name"]
        st = s["type"]
        if nm not in _USE_REG_SLOTS:
            continue
        if st not in ("Register", "NonZeroRegister", "UniformRegister"):
            continue
        v = slot_map.get(nm)
        if v is None or v in (63, 255):
            continue
        base = _rk(UREG if st == "UniformRegister" else REG, v)
        key = _SRC_SIZE_KEY.get(nm)
        if key is not None:
            sz = _eval_size(db, variant, slot_map, key)
            n = (sz or 32) // 32
            rset = {_rk(base[0], v + k) for k in range(n)}
        else:
            rset = {base}
        info.uses |= rset
        # data sources (late) for DECOUPLED_RD; address slots are early
        if info.cls in _RD_CLASSES and nm in _ADDR_SLOTS:
            continue
        info.late_uses |= rset

    # guard predicates
    for nm in _GUARD_SLOTS:
        v = slot_map.get(nm)
        if v is not None and v < 8:
            info.guards.add(_rk(PRED, v))


def extract_instr(inst, match, db: dict) -> InstrInfo:
    variant = match.variant
    slot_map = match.slot_map
    props = variant.get("properties") or {}
    cls = classify(props.get("INSTRUCTION_TYPE", ""))
    info = InstrInfo(idx=0, mnemonic=inst.mnemonic, cls=cls)
    info.predicated = inst.pred is not None
    info.mem_scbd_type = props.get("MEM_SCBD_TYPE", "BARRIER_INST")
    info.branch_type = props.get("BRANCH_TYPE", "")

    if "record" in variant and any(e["kind"] != "next" for e in variant["record"]["flow"]):
        from .catalog_v2 import bound_flow
        flow = bound_flow(variant["record"], slot_map, inst.modifiers, db.get("profile", {}), db)
        info.fallthrough = any(e["kind"] == "next" for e in flow)

    if "record" in variant or match.physical_operands is not None:
        from .sass_effects import physical_effects
        from .sass_latencies import model_for
        reads, writes, partial, info.predicated, _ = physical_effects(
            inst, match, db, model_for(db), strict=False)
        files = {"GPR": "R", "UGPR": "UR", "PRED": "P", "UPRED": "UP"}
        info.defs = {(files.get(f, f), i) for f, i in writes}
        info.partial_defs = {(files.get(f, f), i) for f, i in partial}
        for (f, i), roles in reads.items():
            reg = (files.get(f, f), i)
            info.uses.add(reg)
            if roles - _GUARD_SLOTS - _ADDR_SLOTS:
                info.late_uses.add(reg)
    else:
        _legacy_effects(info, variant, slot_map, db)

    info.wr_sb = inst.sched.wr_sb
    info.rd_sb = inst.sched.rd_sb
    info.req_bits = set(inst.sched.req_bits)
    info.stall = inst.sched.stall

    # DEPBAR wait targets: sbidx/cnt/scoreboard_list operands
    if inst.mnemonic == "DEPBAR":
        info.depbar_targets.extend(depbar_targets(slot_map))

    return info


# --------------------------------------------------------------------------
# Reachable CFG on physical PCs with caller-supplied or conservative indirect edges
# --------------------------------------------------------------------------
def build_cfg(insts, infos, addrs, indirect_targets=None, indirect_policy="require"):
    """Build reachable blocks on physical PCs; diagnostics retain source indices."""
    from .operand import OperandKind
    from .sass_cfg import conditional_transfer, partition, target_indices

    if indirect_policy not in ("require", "drain"):
        raise ValueError(f'unsupported indirect policy {indirect_policy!r}')
    real = [i for i, info in enumerate(infos) if info is not None]
    by_address = {addrs[i]: pc for pc, i in enumerate(real)}
    labels = {inst.label: addrs[i] // 16 for i, inst in enumerate(insts) if inst.mnemonic == '_label_'}
    supplied = target_indices(labels, len(real), indirect_targets)
    successors = []
    leaders = {0}
    for pc, i in enumerate(real):
        info, inst = infos[i], insts[i]
        mn = info.mnemonic
        following = [pc + 1] if pc + 1 < len(real) else []
        if mn in _BSSY_MN or not _is_block_ender(info):
            successors.append(following)
            continue
        fallthrough = conditional_transfer(inst) if info.fallthrough is None else info.fallthrough
        if info.branch_type == 'BRT_CALL':
            edges = following
        elif info.branch_type in _BRT_END:
            edges = following if fallthrough else []
        else:
            target = next((by_address.get(addrs[i] + 16 + op.value) for op in inst.operands
                           if op.kind in (OperandKind.IMM_S, OperandKind.IMM_U)), None)
            if pc in supplied:
                edges = list(supplied[pc])
            elif mn in _INDIRECT and indirect_policy == "drain":
                edges = sorted(set(labels.values()))
            elif mn in _INDIRECT or target is None:
                edges = list(range(len(real)))
            else:
                edges = [target]
            if fallthrough or mn == 'JMC':
                edges += following
        successors.append(list(dict.fromkeys(edges)))
        leaders.update(edges)
        leaders.update(following)

    _, ranges = partition(successors, leaders)
    blocks = [[real[pc] for pc in block] for block in ranges]
    pc_block = {pc: b for b, block in enumerate(ranges) for pc in block}
    succ = [list(dict.fromkeys(pc_block[j] for j in successors[block[-1]])) for block in ranges]
    inst_block = [pc_block.get(by_address.get(addr)) for addr in addrs]
    return blocks, succ, inst_block


# --------------------------------------------------------------------------
# Dataflow + diagnostics
# --------------------------------------------------------------------------
def _kill_claims(claims: set, sb: int):
    return {c for c in claims if c.sb != sb}


def _register(claims: set, ub: dict, info: InstrInfo, track_count: bool):
    """Register wr/rd claims (and count) for an instruction.  Shared by the
    dataflow transfer and the diagnostic pass so both stay in sync."""
    if info.cls in _WR_CLASSES and info.defs and info.wr_sb != 7:
        claims.add(Claim(info.idx, 'wr', info.wr_sb, set(info.defs),
                         info.predicated))
        if track_count:
            ub[info.wr_sb] = min(64, ub.get(info.wr_sb, 0) + 1)
    if info.cls in _RD_CLASSES and info.rd_sb != 7:
        claims.add(Claim(info.idx, 'rd', info.rd_sb, set(info.late_uses),
                         info.predicated))
        if track_count:
            ub[info.rd_sb] = min(64, ub.get(info.rd_sb, 0) + 1)


class DepChecker:
    def __init__(self, db: dict, kernel_name: str = ""):
        self.db = db
        self.kernel_name = kernel_name
        self.diags: list[Diagnostic] = []
        self._track_count = False   # count lattice only when DEPBAR.LE cnt>0 present

    # -- fixpoint ----------------------------------------------------------
    def _block_transfer(self, block, infos, in_claims, in_ub):
        """Fold a block: return (out_claims, out_ub)."""
        claims = set(in_claims)
        ub = dict(in_ub)
        for i in block:
            info = infos[i]
            if info is None:
                continue
            # 1. req settlement + DEPBAR kills
            for sb in info.req_bits:
                claims = _kill_claims(claims, sb)
                ub[sb] = 0
            for sb, cnt in info.depbar_targets:
                if cnt == 0:
                    claims = _kill_claims(claims, sb)
                    ub[sb] = 0
                elif self._track_count and cnt is not None and cnt >= 0:
                    ub[sb] = min(ub.get(sb, 0), cnt)
            # 2. register claims + count updates
            _register(claims, ub, info, self._track_count)
        return claims, ub

    def _fixpoint(self, blocks, succ, infos):
        n = len(blocks)
        pred = [[] for _ in range(n)]
        for b in range(n):
            for s in succ[b]:
                if s not in pred[s]:
                    pred[s].append(b)
        IN = [set() for _ in range(n)]
        ub_in = [dict() for _ in range(n)]
        OUT = [set() for _ in range(n)]
        ub_out = [dict() for _ in range(n)]
        # init OUT empty; iterate to fixpoint
        changed = True
        while changed:
            changed = False
            for b in range(n):
                o = set()
                u = {}
                for p in pred[b]:
                    o |= OUT[p]
                    for sb, c in ub_out[p].items():
                        u[sb] = max(u.get(sb, 0), c)
                if o != IN[b] or u != ub_in[b]:
                    changed = True
                IN[b] = o
                ub_in[b] = u
                o2, u2 = self._block_transfer(blocks[b], infos, IN[b], ub_in[b])
                if o2 != OUT[b] or u2 != ub_out[b]:
                    changed = True
                OUT[b] = o2
                ub_out[b] = u2
        return IN, ub_in

    # -- diagnostics -------------------------------------------------------
    def check(self, insts, infos, addrs, strict=False, indirect_targets=None,
              indirect_policy="require"):
        blocks, succ, _ = build_cfg(insts, infos, addrs, indirect_targets,
                                    indirect_policy)
        self._successors = {}
        for b, block in enumerate(blocks):
            for i, following in zip(block, block[1:]):
                self._successors[i] = [following]
            self._successors[block[-1]] = [blocks[k][0] for k in succ[b]]
        IN, ub_in = self._fixpoint(blocks, succ, infos)
        for b, block in enumerate(blocks):
            self._diagnose_block(b, block, insts, infos, IN[b], ub_in[b])
        return self.diags

    def _warn(self, idx, code, message, reg=None, sb=None, prod=None):
        self.diags.append(Diagnostic(idx, code, message, reg, sb, prod))

    def _diagnose_block(self, b, block, insts, infos, in_claims, in_ub):
        claims = set(in_claims)
        ub = dict(in_ub)
        # later-use scan for missing_wr_sb (any subsequent instruction)
        for i in block:
            info = infos[i]
            if info is None:
                continue
            # ---- req settlement / DEPBAR ----
            for sb in info.req_bits:
                claims = _kill_claims(claims, sb)
                ub[sb] = 0
            for sb, cnt in info.depbar_targets:
                if cnt == 0:
                    claims = _kill_claims(claims, sb)
                    ub[sb] = 0
                elif self._track_count and cnt is not None and cnt >= 0:
                    ub[sb] = min(ub.get(sb, 0), cnt)

            # ---- true-dependency: every use needs covering req ----
            for r in sorted(info.uses | info.guards):
                for c in claims:
                    if c.kind == 'wr' and r in c.regs:
                        if c.sb not in info.req_bits:
                            self._warn(
                                i, "missing_req",
                                f"reads {_regname(r)} produced by inst {c.idx} "
                                f"(wr=SB{c.sb}) without req covering SB{c.sb}",
                                reg=_regname(r), sb=c.sb, prod=c.idx)
                        break   # one covering claim is enough

            # ---- anti-dependency: defs vs outstanding rd claims ----
            for r in sorted(info.defs | info.def_preds):
                for c in claims:
                    if c.kind == 'rd' and r in c.regs:
                        if c.sb not in info.req_bits:
                            self._warn(
                                i, "anti_dep",
                                f"defines {_regname(r)} while inst {c.idx} "
                                f"still reads it (rd=SB{c.sb}); add req={{SB{c.sb}}}",
                                reg=_regname(r), sb=c.sb, prod=c.idx)
                        break

            # ---- divergent re-targeting (predicated outstanding claim) ----
            for sb in (info.wr_sb, info.rd_sb):
                if sb == 7:
                    continue
                if any(c.predicated for c in claims if c.sb == sb):
                    self._warn(
                        i, "divergent_retarget",
                        f"retargets SB{sb} while a predicated claim from "
                        f"inst {next(c.idx for c in claims if c.sb == sb and c.predicated)} "
                        f"is outstanding", sb=sb)

            # ---- register claims ----
            if info.cls in _WR_CLASSES and info.defs and info.wr_sb == 7:
                # missing_wr_sb: variable-latency result consumed later
                if self._def_used_later(i, info.defs, infos):
                    self._warn(
                        i, "missing_wr_sb",
                        f"variable-latency result {_regset(info.defs)} has "
                        f"wr=7 (no scoreboard) but is consumed",
                        reg=_regset(info.defs))
            _register(claims, ub, info, self._track_count)

            # ---- capacity (only meaningful when DEPBAR.LE partial drains
            # make the count lattice observable) ----
            if self._track_count:
                for sb, c in ub.items():
                    if c > 63:
                        self._warn(i, "sb_capacity",
                                   f"SB{sb} in-flight upper bound {c} exceeds "
                                   f"the 6-bit tally cap without a drain", sb=sb)

    def _def_used_later(self, i, defs, infos):
        for reg in defs:
            seen = set()
            pending = list(self._successors[i])
            while pending:
                j = pending.pop()
                if j in seen:
                    continue
                seen.add(j)
                info = infos[j]
                if reg in info.uses or reg in info.guards:
                    return True
                if info.predicated or reg in info.partial_defs or reg not in info.defs:
                    pending.extend(self._successors[j])
        return False


def _regname(rk) -> str:
    f, i = rk
    return f"{f}{i}"


def _regset(rs) -> str:
    return ",".join(_regname(r) for r in sorted(rs))


def _fmt_inst(inst) -> str:
    """Render an instruction as assembler text for diagnostics."""
    from .sass_asm import fmt_operand
    parts = [inst.mnemonic]
    if inst.modifiers:
        parts.append("." + ".".join(inst.modifiers))
    if inst.operands:
        parts.append(" ")
        parts.append(", ".join(fmt_operand(o) for o in inst.operands))
    return "".join(parts)


def run_depcheck(db: dict, insts, results, addrs, kernel_name="",
                 strict=False, out=None, indirect_targets=None,
                 indirect_policy="require") -> list[Diagnostic]:
    """Run the checker over an aligned (inst, match_result) sequence.

    insts/results/addrs are parallel; label entries have results[i] = None.
    Diagnostics are written to `out` (stderr default) and returned.
    """
    out = out if out is not None else sys.stderr
    infos = []
    for i, (inst, res) in enumerate(zip(insts, results)):
        if res is None:
            infos.append(None)
            continue
        info = extract_instr(inst, res, db)
        info.idx = i
        infos.append(info)
    checker = DepChecker(db, kernel_name)
    checker._track_count = any(
        info is not None and info.mnemonic == "DEPBAR"
        and any(c is not None and c > 0 for _, c in info.depbar_targets)
        for info in infos)
    diags = checker.check(insts, infos, addrs, indirect_targets=indirect_targets,
                          indirect_policy=indirect_policy)
    for d in diags:
        inst = insts[d.instr_idx]
        line = getattr(inst, "line", 0) or 0
        text = _fmt_inst(inst) if inst is not None else ""
        print(f"[depcheck] {kernel_name} line:{line} [{d.code}] {text}: "
              f"{d.message}", file=out)
    if diags:
        from collections import Counter
        c = Counter(d.code for d in diags)
        summary = ", ".join(f"{k}={v}" for k, v in sorted(c.items()))
        print(f"[depcheck] {kernel_name}: {len(diags)} diagnostic(s): {summary}",
              file=out)
    return diags
