#!/usr/bin/env python3
"""Generate semu's compiled-in C++ ISA tables from the three target databases.

Deterministic generator: identical repo state -> byte-identical outputs.  It
produces the build inputs

    semu/generated/isa_data.hpp
    semu/generated/isa_data.cpp

containing compact tables for the SM120, SM100 and SM90 encoding variants
(fields, format slots, legality conditions, size predicates), the modifier
enums, decode tables and pipe names.  The C++ decoder (src/decoder/) consumes
only these generated tables -- never the raw dump -- satisfying the Phase 1
exit criterion that backends depend only on generated IR.

Usage:
    python3 semu/tools/gen_isa.py --shapes [--output-dir DIR]

Use --db/--sm100-db/--sm90-db to override the JSON paths. The generation
order is part of the decoded-IR contract. SM120 comes first so every
existing variant index and enum value is preserved.
"""
import argparse
import json
import re
from collections import OrderedDict
from pathlib import Path

if __package__:
    from .isa_normalize import normalize_database, write_generated
else:
    from isa_normalize import normalize_database, write_generated

REPO = Path(__file__).resolve().parents[2]
TARGETS = (120, 100, 90)


def barrier_fixed_issue(arch, mnemonic, instruction_type, mio_overrides):
    """Classify a concrete SASS form for the deferred named-barrier interlock."""
    # All eight COUPLED_EMULATABLE mnemonics advanced on B200. On GB202
    # follow the scheduler profile. The override matches the full name,
    # e.g. SM100 UMOV.64 can advance while UMOV waits.
    if instruction_type == "INST_TYPE_COUPLED_EMULATABLE":
        return arch == 100
    return (arch in (100, 120) and instruction_type == "INST_TYPE_COUPLED_MATH"
            and mnemonic not in mio_overrides)


RHS_KIND = {"slot": 0, "slot_attr": 1, "opcode": 2, "num": 3, "star_num": 4,
            "star_slot": 5, "table_fn": 6, "other_fn": 7}


def cident(name: str) -> str:
    """Mangle a SASS name into a valid, unique C++ enum identifier.

    SASS names may contain '.' (e.g. "UIADD3.64") and start with a digit;
    C++ enumerators cannot.  '.' and any other non-alnum char become '_'
    (colon names are already [A-Za-z0-9_], so this only changes mnemonics);
    a leading digit is prefixed with '_'.  Verified collision-free for the
    sm120 corpus (mnemonics and variant classes read back to distinct ids).
    """
    s = re.sub(r"[^A-Za-z0-9_]", "_", name)
    if s and s[0].isdigit():
        s = "_" + s
    return s


def stable_ids(groups):
    """Assign once, appending new names in sorted order for each target."""
    ids = {}
    for group in groups:
        for name in sorted(set(group)):
            ids.setdefault(name, len(ids) + 1)
    if len({cident(name) for name in ids}) != len(ids):
        raise ValueError("ambiguous C++ identifier in ISA enum")
    return list(ids), ids


def emit_category_enums(L, kind, uniq, ids):
    """Append one enum class + 1-based enumerator list to the header lines L."""
    L.append(f"enum class {kind} : std::uint16_t {{")
    L.append("    kUnknown = 0,")
    for name in uniq:
        L.append(f"    k{cident(name)} = {ids[name]},")
    L.append("};")
SCALE_RE = re.compile(r"(.*?)(?:\s+SCALE\s+(\d+))?$")


def cq(s: str) -> str:
    """C string literal (escape backslash, quote, control chars)."""
    out = []
    for ch in s:
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif ord(ch) < 0x20:
            out.append(f"\\x{ord(ch):02x}")
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def variant_fields(v):
    """Deterministic field list: name -> (ranges, width, rhs_kind, rhs, scale)."""
    out = []
    for f in v["encoding"]:
        targets = f["targets"]
        ranges = []
        for hi, lo in targets:
            ranges.append((int(hi), int(lo)))
        rhs = f["rhs"]
        scale = 1
        m = SCALE_RE.match(rhs)
        if m and m.group(2):
            scale = int(m.group(2))
            rhs = m.group(1)
        out.append({
            "name": f["name"],
            "ranges": ranges,
            "width": int(f["width"]),
            "rhs_kind": RHS_KIND[f["rhs_kind"]],
            "rhs": rhs,
            "scale": scale,
        })
    return out


def build_variants(db):
    normalize_database(db)
    vs = []
    for v in db["variants"]:
        vs.append({
            "mnemonic": v["mnemonic"],
            "class": v["class"],
            "opcode": int(v["opcode"]),
            "pipe": v["pipe_suffix"],
            "instruction_type": v["properties"]["INSTRUCTION_TYPE"],
            "alternate": bool(v.get("is_alternate", False)),
            "fields": variant_fields(v),
            "slots": v["format"]["slots"],
            "conds": v["conditions"],
            "preds": [(k, str(val)) for k, val in
                      sorted(v.get("predicates", {}).items())],
        })
    vs.sort(key=lambda v: (v["opcode"], v["mnemonic"], v["class"]))
    return vs


# ---------------------------------------------------------------------------
# Condition-predicate -> C++ emitter (compile-time hardening of kConds).
#
# Each legality condition's predicate string is translated here, at generation
# time, into the body of a C++ lambda `bool(const std::int64_t* CS)` where CS
# is a dense array of the decoded slot values indexed by a global, generated
# slot index.  The decoder therefore never tokenizes/parses/evaluates a string
# at runtime -- it calls the precompiled thunk, and %PARAM/$CONST/`Enum@val`
# are baked as integer literals.  DEFINED TABLES_*(...) / bare-table values
# compile to generated integer-tuple membership/value helpers.
#
# The grammar is a strict port of assembler/sass_cond.py (the reference
# evaluator), restricted to the operators that actually appear in the sm120
# corpus (== != <= && || -> ! & << + - %, slots, @attr, enums, params, consts,
# DEFINED tables).  Generation asserts each predicate compiles with all tokens
# consumed, so runtime decode can never hit an "unresolved" predicate (GAP-04
# totality is enforced at build time).
# ---------------------------------------------------------------------------

COND_ATTR_SUFFIX = {"not": "_not", "invert": "_invert",
                    "negate": "_negated", "absolute": "_abs"}


def cond_tokenize(predicate: str):
    toks = []
    i, n = 0, len(predicate)
    while i < n:
        c = predicate[i]
        if c.isspace():
            i += 1
            continue
        if c == "`":
            j = i + 1
            while j < n and (predicate[j].isalnum() or predicate[j] == "_"):
                j += 1
            typ = predicate[i + 1:j]
            if j < n and predicate[j] == "@":
                j += 1
            if j < n and predicate[j] == '"':
                j += 1
                start = j
                while j < n and predicate[j] != '"':
                    j += 1
                val = predicate[start:j]
                if j < n:
                    j += 1
            else:
                start = j
                while j < n and (predicate[j].isalnum() or predicate[j] in "_."):
                    j += 1
                val = predicate[start:j]
            toks.append(("ENUM", f"{typ}@{val}"))
            i = j
            continue
        two = predicate[i:i + 2]
        if two in ("==", "!=", "<=", ">=", "&&", "||", "->", "<<", ">>"):
            toks.append(("OP", two))
            i += 2
            continue
        if c == "%" and i + 1 < n and (predicate[i + 1].isalnum() or predicate[i + 1] == "_"):
            j = i + 1
            while j < n and (predicate[j].isalnum() or predicate[j] == "_"):
                j += 1
            toks.append(("PARAM", predicate[i + 1:j]))
            i = j
            continue
        if c == "$" and i + 1 < n and (predicate[i + 1].isalnum() or predicate[i + 1] == "_"):
            j = i + 1
            while j < n and (predicate[j].isalnum() or predicate[j] == "_"):
                j += 1
            toks.append(("CONST", predicate[i + 1:j]))
            i = j
            continue
        if c in "()+-*%<>!@,&?:":
            toks.append(("OP", c))
            i += 1
            continue
        if c.isdigit() or (c == "-" and i + 1 < n and predicate[i + 1].isdigit()):
            if predicate[i:i + 2].lower() == "0x":
                j = i + 2
                while j < n and predicate[j] in "0123456789abcdefABCDEF":
                    j += 1
            else:
                j = i + 1
                while j < n and predicate[j].isdigit():
                    j += 1
            toks.append(("NUM", predicate[i:j]))
            i = j
            continue
        if c.isalpha() or c == "_":
            j = i + 1
            while j < n and (predicate[j].isalnum() or predicate[j] == "_"):
                j += 1
            toks.append(("IDENT", predicate[i:j]))
            i = j
            continue
        raise ValueError(f"unclassifiable char {c!r} in condition {predicate!r}")
    return toks


def cpp_enum_value(db, literal: str) -> int:
    """Resolve `Type@Value or Type@\"Value\" to its integer (matching the
    reference evaluator's _enum, including AInteger-style `_64` aliasing).
    Names whose spec value is undefined (null in sm120.json, e.g.
    SQInteger@F64.RN which only appears inside ATOM-arrive size predicates
    that legality conditions forbid) map to -1: they must never compare equal
    to any legal slot value, so the surrounding OR terms stay false."""
    etype, _, value = literal.partition("@")
    value = value.strip('"')
    ev = db["enums"].get(etype, {})

    def lookup(name):
        if name in ev:
            v = ev[name]
            return -1 if v is None else int(v)
        return None

    v = lookup(value)
    if v is not None:
        return v
    if value.startswith("_") and lookup(value[1:]) is not None:
        return lookup(value[1:])
    if not value.startswith("_") and lookup("_" + value) is not None:
        return lookup("_" + value)
    try:
        return int(value, 0)
    except ValueError:
        return 0


class CondEmitter:
    """Recursive-descent emitter: predicate -> C++ int64 expression over the
    dense cond-slot array `CS` (indexed by `slot_idx[slotkey]`)."""

    def __init__(self, db, slot_idx, table_names=None):
        self.db = db
        self.slot_idx = slot_idx
        self.tables = set(db["tables"].keys())
        self.table_helpers = {}
        self.table_names = table_names or {}
        self.toks = []
        self.pos = 0

    def emit(self, predicate: str) -> str:
        self.toks = cond_tokenize(predicate)
        self.pos = 0
        expr = self.impl()
        if self.pos != len(self.toks):
            raise ValueError(f"unconsumed tokens in condition {predicate!r}")
        return expr

    def slot_ref(self, key):
        """Emit the C++ reference for a slot key: a local `s_<pos>` bound in
        the merged per-variant lambda from its packed slot array."""
        return f"s_{self.slot_idx[key]}"

    def _peek(self):
        return self.toks[self.pos] if self.pos < len(self.toks) else None

    def _peek2(self):
        return self.toks[self.pos + 1] if self.pos + 1 < len(self.toks) else None

    def _eat_op(self, *ops):
        t = self._peek()
        if t and t[0] == "OP" and t[1] in ops:
            self.pos += 1
            return t[1]
        return None

    def impl(self):
        left = self.or_expr()
        if self._eat_op("?"):
            then_e = self.impl()
            if not self._eat_op(":"):
                raise ValueError("missing ':' in ternary condition")
            els_e = self.impl()
            return f"({left} ? ({then_e}) : ({els_e}))"
        if self._eat_op("->"):
            right = self.or_expr()
            return f"(({left}) ? (({right}) ? 1 : 0) : 1)"  # !left || right
        return left

    def or_expr(self):
        v = self.and_expr()
        while self._eat_op("||"):
            r = self.and_expr()
            v = f"(({v}) || ({r}) ? 1 : 0)"
        return v

    def and_expr(self):
        v = self.bitand()
        while self._eat_op("&&"):
            r = self.bitand()
            v = f"(({v}) && ({r}) ? 1 : 0)"
        return v

    def bitand(self):
        v = self.cmp()
        while self._eat_op("&"):
            r = self.cmp()
            v = f"(({v}) & ({r}))"
        return v

    def cmp(self):
        left = self.shift()
        t = self._peek()
        if t and t[0] == "OP" and t[1] in ("==", "!=", "<=", ">=", "<", ">"):
            op = t[1]
            self.pos += 1
            right = self.shift()
            return f"(({left}) {op} ({right}) ? 1 : 0)"
        return left

    def shift(self):
        v = self.add()
        while True:
            t = self._peek()
            if t and t[0] == "OP" and t[1] in ("<<", ">>"):
                self.pos += 1
                r = self.add()
                op = t[1]
                # guard: avoid UB / match Python exactly within int64 range
                v = f"(({r}) < 0 || ({r}) >= 64 ? 0 : ({v}) {op} ({r}))"
            else:
                return v

    def add(self):
        v = self.mul()
        while True:
            t = self._peek()
            if t and t[0] == "OP" and t[1] in ("+", "-"):
                self.pos += 1
                r = self.mul()
                v = f"(({v}) + ({r}))" if t[1] == "+" else f"(({v}) - ({r}))"
            else:
                return v

    def mul(self):
        v = self.unary()
        while True:
            t = self._peek()
            if t and t[0] == "OP" and t[1] in ("%", "*", "/"):
                self.pos += 1
                r = self.unary()
                if t[1] == "%":
                    v = f"(({r}) ? (({v}) % ({r})) : 0)"
                elif t[1] == "*":
                    v = f"(({v}) * ({r}))"
                else:
                    v = f"(({r}) ? (({v}) / ({r})) : 0)"
            else:
                return v

    def unary(self):
        t = self._peek()
        if t and t[0] == "OP" and t[1] == "!":
            self.pos += 1
            return f"(({self.unary()}) ? 0 : 1)"
        if t and t[0] == "OP" and t[1] == "-":
            self.pos += 1
            return f"(-({self.unary()}))"
        if t and t[0] == "OP" and t[1] == "(":
            self.pos += 1
            v = self.impl()
            self._eat_op(")")
            return f"({v})"
        return self.atom()

    def atom(self):
        t = self._peek()
        if not t:
            return "0"
        k, v = t
        if k == "IDENT" and v == "DEFINED":
            return self.defined()
        nxt = self._peek2()
        if k == "IDENT" and nxt and nxt[0] == "OP" and nxt[1] == "@":
            self.pos += 2
            attr = self._peek()
            self.pos += 1
            base = v
            suffix = COND_ATTR_SUFFIX.get(attr[1] if attr else "", attr[1] if attr else "")
            key = base + suffix
            # `X@attr` is a 0/1 predicate flag: normalize the (possibly
            # multi-bit) slot value to 0/1, matching slot_attr's `val ? 1 : 0`.
            return f"(({self.slot_ref(key)}) ? 1 : 0)"
        if k == "IDENT":
            self.pos += 1
            nxt2 = self._peek()
            if nxt2 and nxt2[0] == "OP" and nxt2[1] == "(" and v in self.tables:
                return self.table_value(v)
            return self.slot_ref(v)
        if k == "PARAM":
            self.pos += 1
            return str(int(self.db["parameters"].get(v, 0)))
        if k == "CONST":
            self.pos += 1
            return str(int(self.db["constants"].get(v, 0)))
        if k == "ENUM":
            self.pos += 1
            return str(cpp_enum_value(self.db, v))
        if k == "NUM":
            self.pos += 1
            return str(int(v, 0))
        self.pos += 1
        return "0"

    def resolve_arg(self):
        t = self._peek()
        if not t:
            return "0"
        k, v = t
        if k in ("PARAM", "CONST", "ENUM", "NUM", "IDENT"):
            return self.atom()
        self.pos += 1
        return "0"

    def parse_table_args(self):
        self._eat_op("(")
        args = []
        while True:
            args.append(self.resolve_arg())
            if not self._eat_op(","):
                break
        self._eat_op(")")
        return args

    def defined(self):
        self.pos += 1  # DEFINED
        name_t = self._peek()
        self.pos += 1
        if not name_t or name_t[0] != "IDENT":
            return "0"
        table_name = name_t[1]
        args = self.parse_table_args()
        self.remember_table(table_name, len(args))
        label = self.table_names.get(table_name, table_name)
        return f"tbl_defined_{label}({', '.join(args)})"

    def table_value(self, table_name):
        args = self.parse_table_args()
        self.remember_table(table_name, len(args))
        label = self.table_names.get(table_name, table_name)
        return f"tbl_value_{label}({', '.join(args)})"

    def remember_table(self, table_name, argc):
        self.table_helpers.setdefault(table_name, argc)


def variant_cond_slots(conds, tables):
    """Ordered (first-appearance) list of slot keys referenced by one variant's
    conditions: bare base slots + @attr-suffixed keys (e.g. `Sb@negate` ->
    "Sb_negated").  Table names / DEFINED are excluded (not slot reads)."""
    slots = []
    seen = set()
    for c in conds:
        toks = cond_tokenize(c["predicate"])
        i = 0
        while i < len(toks):
            k, val = toks[i]
            if k == "IDENT":
                if val == "DEFINED" or val in tables:
                    i += 1
                    continue
                if i + 1 < len(toks) and toks[i + 1][0] == "OP" and \
                        toks[i + 1][1] == "@":
                    attr = toks[i + 2][1] if i + 2 < len(toks) else ""
                    key = val + COND_ATTR_SUFFIX.get(attr, attr)
                    if key not in seen:
                        seen.add(key)
                        slots.append(key)
                    i += 3
                    continue
                if val not in seen:
                    seen.add(val)
                    slots.append(val)
            i += 1
    return slots


def emit_table_helpers(db, table_helpers, table_names=None):
    """Generate the shared table membership/value helpers (deduped by table
    name; the integer tuples are baked at generation time)."""
    helper_lines = []
    for tname in sorted(table_helpers):
        label = (table_names or {}).get(tname, tname)
        argc = table_helpers[tname]
        t = db["tables"][tname]
        rows = t["rows"]
        ins = []
        outs = []
        for row in rows:
            ins.append([int(str(a), 0) for a in row["in"]])
            try:
                outs.append(int(str(row["out"]), 0))
            except ValueError:
                outs.append(0)
        if argc < 1:
            raise ValueError(
                f"condition table {tname} has unsupported arg width {argc}")
        params = ", ".join(f"std::int64_t a{i}" for i in range(argc))
        eq = f" && ".join(f"r[{i}] == a{i}" for i in range(argc))
        rows_def = [f"{{{', '.join(str(ins[i][j]) for j in range(argc))}}}"
                    for i in range(len(ins))]
        helper_lines.append(
            f"[[maybe_unused]] inline bool tbl_defined_{label}({params}) {{"
            f"  static const std::int64_t k[][{argc}] = "
            f"{{{', '.join(rows_def)}}};"
            f"  for (auto& r : k) if ({eq}) return true;"
            f"  return false;"
            f"}}")
        rows_val = [
            "{" + ", ".join(str(ins[i][j]) for j in range(argc)) +
            f", {outs[i]}" + "}" for i in range(len(ins))]
        helper_lines.append(
            f"[[maybe_unused]] inline std::int64_t tbl_value_{label}"
            f"({params}) {{"
            f"  static const std::int64_t k[][{argc + 1}] = "
            f"{{{', '.join(rows_val)}}};"
            f"  for (auto& r : k) if ({eq}) return r[{argc}];"
            f"  return 0;"
            f"}}")
    return helper_lines


def compile_variant_conds(db, variants, table_names=None):
    """Compile legality conditions into ONE merged lambda per variant (no
    cross-variant dedup; L1i-friendly single call per CLASS).  Returns
    (var_meta, shared_table_helper_lines, max_cond_slots) where var_meta[i] is
    None (no conditions) or
        {slot_names: [...], pairs: [(cpp_expr, error, message), ...]}.
    The lambda's slots read `s_<pos>` locals bound from `slots[<pos>]`."""
    tables = set(db["tables"].keys())
    em = CondEmitter(db, {}, table_names)
    var_meta = []
    max_cond_slots = 0
    for v in variants:
        conds = v["conds"]
        if not conds:
            var_meta.append(None)
            continue
        slots = variant_cond_slots(conds, tables)
        max_cond_slots = max(max_cond_slots, len(slots))
        em.slot_idx = {s: i for i, s in enumerate(slots)}
        pairs = []
        for c in conds:
            expr = em.emit(c["predicate"])
            pairs.append((expr, c["error"], c["message"]))
        var_meta.append({"slot_names": slots, "pairs": pairs})
    return var_meta, emit_table_helpers(db, em.table_helpers, table_names), max_cond_slots


# ---------------------------------------------------------------------------
# Operand-width (size predicate) -> per-variant C++ metadata.
#
# Each variant's `*_SIZE` predicates (IDEST_SIZE / ISRC_A_SIZE / ...) are
# compiled to static member functions that extract the width straight from
# the 128-bit word -- no slot map, no string eval at runtime.  The dispatch
# table kSizeFns[vi][key] is what render.cpp consults (see SizeEmitter).
# ---------------------------------------------------------------------------

SIZE_HEAD = {"IDEST": "Dest", "IDEST2": "Dest2", "ISRC": "Source",
             "ILABEL": "Label"}


def collect_size_keys(variants):
    """Sorted list of every `*_SIZE` predicate key used by any variant."""
    seen = set()
    for v in variants:
        for k, _ in v["preds"]:
            if k.endswith("_SIZE"):
                seen.add(k)
    return sorted(seen)


def size_method_name(key):
    """Key -> C++ member name: ISRC_B_SIZE -> getSourceBSize."""
    base = key[: -len("_SIZE")]
    parts = base.split("_")
    head = SIZE_HEAD.get(parts[0], parts[0])
    rest = "".join(p.capitalize() for p in parts[1:])
    return f"get{head}{rest}Size"


def field_slot_key(f):
    """Slot key a field encodes; None when the field is not a bare slot read
    (opcode / fixed literals / table fn / other fn)."""
    rk = f["rhs_kind"]
    rhs = f["rhs"]
    if rk == 0:                     # slot
        return rhs
    if rk == 1:                     # slot@attr
        base, _, attr = rhs.partition("@")
        return base + COND_ATTR_SUFFIX.get(attr, attr)
    if rk == 5 and rhs.startswith("*") and "(" not in rhs:  # *slot
        return rhs[1:]
    return None


def bit_expr(ranges, scale):
    """C++ expression extracting the field's slices from `const semu::Word128& w`
    (hi-first, same order as decoder extract_field; scale folded in)."""
    parts = []
    widths = []
    for hi, lo in ranges:
        w = hi - lo + 1
        widths.append(w)
        if lo >= 64:
            sh = lo - 64
            part = (f"(w.hi >> {sh})" if w == 64 else
                    f"((w.hi >> {sh}) & {((1 << w) - 1)})")
        elif hi < 64:
            part = ("w.lo" if w == 64 else
                    f"((w.lo >> {lo}) & {((1 << w) - 1)})")
        else:
            lo_w = 64 - lo
            hi_w = w - lo_w
            part = (f"((((w.lo >> {lo}) & {((1 << lo_w) - 1)}) | "
                    f"(((w.hi) & {((1 << hi_w) - 1)}) << {lo_w}))")
        parts.append(part)
    expr = parts[0]
    for p, wn in zip(parts[1:], widths[1:]):
        expr = f"((({expr}) << {wn}) | ({p}))"
    if scale and scale != 1:
        expr = f"(({expr}) * {scale})"
    return expr


class SizeEmitter(CondEmitter):
    """Same grammar as CondEmitter, but slot keys resolve to direct Word128
    bit-slice extraction expressions (no packed slot array)."""

    def __init__(self, db, variant):
        super().__init__(db, {})
        self.variant = variant
        self.field_by_key = {}
        for f in variant["fields"]:
            key = field_slot_key(f)
            if key is not None:
                self.field_by_key.setdefault(key, f)

    def slot_ref(self, key):
        f = self.field_by_key.get(key)
        if f is None:
            raise ValueError(
                f"{self.variant['class']}: size predicate references slot "
                f"{key!r} which is not a bare-slot bit field")
        return bit_expr(f["ranges"], f.get("scale"))


def compile_variant_sizes(db, variants, size_keys):
    """Compile each variant's `*_SIZE` predicates into metadata.  Returns one
    entry per variant: None (no size predicates) or
        {mnemonic, class_slug, methods: [(key_idx, key, name, expr), ...]}.
    Fails loudly when any predicate cannot be emitted (generation gate)."""
    key_index = {k: i for i, k in enumerate(size_keys)}
    out = []
    for v in variants:
        size_preds = [(k, val) for k, val in v["preds"] if k.endswith("_SIZE")]
        if not size_preds:
            out.append(None)
            continue
        em = SizeEmitter(db, v)
        methods = []
        for k, val in size_preds:
            methods.append((key_index[k], k, size_method_name(k), em.emit(val)))
        out.append({
            "mnemonic": v["mnemonic"],
            "class_slug": cident(v["class"]),
            "methods": methods,
        })
    for mnem, group in _group_by_mnemonic(out).items():
        slugs = [m["class_slug"] for m in group]
        if len(slugs) != len(set(slugs)):
            raise ValueError(f"size metadata slug collision in {mnem}")
    return out


def _group_by_mnemonic(size_meta):
    groups = {}
    for m in size_meta:
        if m is None:
            continue
        groups.setdefault(m["mnemonic"], []).append(m)
    return groups


def emit_hpp(out: Path, mnemonics, classes, pipes,
              mnemonic_id, class_id, pipe_id, max_cond_slots,
              size_keys) -> None:
    L = [
        "// Generated file -- do not edit.  Regenerate with:",
        "//   python3 semu/tools/gen_isa.py",
        "#pragma once",
        "",
        "#include <cstdint>",
        "#include <optional>",
        "#include <string_view>",
        "#include <semu/core/architecture.hpp>",
        "",
        "namespace semu { struct Word128; }  // forward decl (word.hpp)",
        "",
        "namespace semu::isa {",
        "",
        "// Instruction-category enums (1-based; kUnknown=0 reserved).",
        "// DecodedInstruction spans the same enums so execution backends can",
        "// dispatch on cheap integral values instead of strings.",
    ]
    emit_category_enums(L, "Mnemonic", mnemonics, mnemonic_id)
    L.append("")
    emit_category_enums(L, "VariantClass", classes, class_id)
    L.append("")
    emit_category_enums(L, "Pipe", pipes, pipe_id)
    L.append("")
    L += [
        f"inline constexpr std::uint32_t kNumMnemonics = {len(mnemonics)};",
        f"inline constexpr std::uint32_t kNumVariantClasses = {len(classes)};",
        f"inline constexpr std::uint32_t kNumPipes = {len(pipes)};",
        "",
        "// Enum-value -> name tables (index 0 = kUnknown -> \"\").",
        "extern const char* const kMnemonicNames[];",
        "extern const char* const kVariantClassNames[];",
        "extern const char* const kPipeNames[];",
        "",
        "inline const char* mnemonic_name(Mnemonic m) {",
        "    const std::uint32_t i = static_cast<std::uint32_t>(m);",
        "    return i <= kNumMnemonics ? kMnemonicNames[i] : \"\";",
        "}",
        "inline const char* variant_class_name(VariantClass v) {",
        "    const std::uint32_t i = static_cast<std::uint32_t>(v);",
        "    return i <= kNumVariantClasses ? kVariantClassNames[i] : \"\";",
        "}",
        "inline const char* pipe_name(Pipe p) {",
        "    const std::uint32_t i = static_cast<std::uint32_t>(p);",
        "    return i <= kNumPipes ? kPipeNames[i] : \"\";",
        "}",
        "",
        "// Name -> enum lookup (\"\" / unknown -> kUnknown).  Defined in the .cpp.",
        "Mnemonic mnemonic_from_name(const char* name);",
        "VariantClass variant_class_from_name(const char* name);",
        "Pipe pipe_from_name(const char* name);",
        "",
        "// Modifier/operand enums.",
        "struct EnumEntry {",
        "    const char* name;",
        "    std::int32_t value;   // -1 = valueless (presence means print)",
        "};",
        "struct EnumDef {",
        "    const char* name;",
        "    std::uint32_t n;",
        "    const EnumEntry* entries;",
        "};",
        "",
        "// Decode tables (rows' `in` args comma-joined; `out` raw string).",
        "struct TableDef {",
        "    const char* name;",
        "    std::uint32_t n;",
        "    const char* const* in;",
        "    const char* const* out;",
        "    bool illegal;          // *_illegal_encodings rejection table",
        "};",
        "",
        "// Encoding field: one or more disjoint bit ranges (MSB-first).",
        "struct Field {",
        "    const char* name;",
        "    std::uint8_t width;",
        "    std::uint8_t nranges;",
        "    const std::uint8_t* ranges;   // flattened [hi,lo] pairs",
        "    const char* rhs;",
        "    std::uint8_t rhs_kind;        // 0 slot,1 slot_attr,2 opcode,",
        "                                 // 3 num,4 star_num,5 star_slot,",
        "                                 // 6 table_fn,7 other_fn",
        "    std::uint8_t scale;           // decode scale (logical = field*scale)",
        "};",
        "// Format slot.",
        "struct Slot {",
        "    const char* name;",
        "    const char* type;",
        "    const char* dflt;             // raw default string, may be null",
        "    bool modifier;",
        "};",
        "// Per-variant LEGALITY-CHECK RESULT: the first failing condition's",
        "// error type + message, or nullopt when every condition passes.",
        "struct CondResult {",
        "    const char* error_type;",
        "    const char* message;",
        "};",
        "",
        "// Merged per-variant legality check (one lambda per CLASS, L1i-friendly):",
        "// takes the raw instruction word plus THIS variant's own packed",
        "// condition-slot array (length = kVariants[i].ncondslots, keys listed in",
        "// kVariants[i].condslots), and returns the first failing condition's",
        "// CondResult or nullopt.  Compiled from the predicate strings at",
        "// generation time (tools/gen_isa.py): decode never runtime-parses a",
        "// predicate and evaluates all of a variant's conditions in one call.",
        "using CondCheck = std::optional<CondResult> (*)(const semu::Word128&,",
        "                                                const std::int64_t* slots);",
        "",
        "// Legality condition (spec-derived).  `predicate` string kept for",
        "// diagnostics/tests; evaluation happens via the variant's merged CondCheck.",
        "struct Cond {",
        "    const char* error;",
        "    const char* predicate;",
        "    const char* message;",
        "};",
        "",
    ]
    L.append(
        f"inline constexpr std::uint32_t kMaxCondSlots = {max_cond_slots};")
    L += [

        "// Size/pipe predicate (IDEST_SIZE, ISRC_*_SIZE, VIRTUAL_QUEUE, ...).",
        "struct Pred {",
        "    const char* key;",
        "    const char* value;",
        "};",
        "",
        "struct Variant {",
        "    Mnemonic mnemonic;",
        "    VariantClass variant_class;",
        "    std::uint16_t opcode;",
        "    Pipe pipe;",
        "    std::uint16_t nslots;   const Slot* slots;",
        "    std::uint16_t nfields;  const Field* fields;",
        "    std::uint16_t nconds;   const Cond* conds;",
        "    CondCheck check;                    // merged legality check (nullptr: none)",
        "    std::uint16_t ncondslots;           // packed condition-slot count",
        "    const char* const* condslots;       // this variant's condition slot names",
        "    std::uint16_t npreds;   const Pred* preds;",
        "    bool alternate;         // ALTERNATE CLASS (not a decode candidate)",
        "};",
        "",
        "// Flat storage (all rows in one array for locality).",
        "extern const EnumDef kEnums[];       extern const std::uint32_t kNumEnums;",
        "extern const TableDef kTables[];      extern const std::uint32_t kNumTables;",
        "extern const Variant kVariants[];     extern const std::uint32_t kNumVariants;",
        "// Deferred BAR classification by global variant, independent of the dispatch pipe.",
        "bool barrier_fixed_issue(std::uint32_t variant);",
        "// SM120 legacy candidate index: for each of the 8192 13-bit opcodes, the",
        "// [kOpcodeStart[op], kOpcodeStart[op+1]) slice of kVariants.",
        "extern const std::uint32_t kOpcodeStart[8193];",
        "",
        "// Indices address the combined kVariants array. Each target has its",
        "// own enum and table sets, including when their names are identical.",
        "struct TargetData {",
        "    const std::uint32_t* opcode_start;",
        "    const EnumDef* enums;",
        "    std::uint32_t num_enums;",
        "    const TableDef* tables;",
        "    std::uint32_t num_tables;",
        "};",
        "TargetData target_data(Architecture arch);",
        "",
        "extern const char* const kParameters[]; extern const std::int64_t kParameterVals[];",
        "extern const std::uint32_t kNumParameters;",
        "extern const char* const kConstants[]; extern const std::int64_t kConstantVals[];",
        "extern const std::uint32_t kNumConstants;",
        "",
        "}  // namespace semu::isa",
        "",
        "// ---------------------------------------------------------------------------",
        "// Generated operand-width metadata (per-variant, from `*_SIZE` predicates).",
        "// Each variant's widths are static member functions that extract the width",
        "// directly from the 128-bit word (no slot map / string eval at runtime).",
        "// kSizeFns[vi][key] is the dispatch table; a nullptr entry means the variant",
        "// has no such predicate (the renderer falls back to its default width).",
        "namespace semu::isa::metadata {",
    ]
    L.append(f"enum SizeKey : int {{")
    for i, k in enumerate(size_keys):
        L.append(f"    k{size_method_name(k)[3:]} = {i},   // {k}")
    L.append("    kNumSizeKeys,")
    L.append("};")
    L += [
        "",
        f"inline constexpr const char* const kSizeKeyNames[kNumSizeKeys] = {{",
    ]
    for k in size_keys:
        L.append(f"    {cq(k)},")
    L += [
        "};",
        "",
        "// Key name -> column index (std::string_view include in the header).",
        "inline int size_key_index(std::string_view name) {",
        "    for (int i = 0; i < kNumSizeKeys; ++i)",
        "        if (name == kSizeKeyNames[i]) return i;",
        "    return -1;",
        "}",
        "",
        "using SizeFn = std::int64_t (*)(const semu::Word128&);",
        "extern const SizeFn kSizeFns[][kNumSizeKeys];",
        "",
    ]
    L += [
        "",
        "}  // namespace semu::isa::metadata",
        "",
    ]
    write_generated(out, "\n".join(L))


def chunked(lines, values, size=12):
    for i in range(0, len(values), size):
        lines.append("    " + ", ".join(map(str, values[i:i + size])) + ",")


class RowPool:
    """Intern metadata rows and contiguous row sequences across targets.

    Variant fields in the public ABI are pointers to contiguous arrays.
    The compiler expands these constexpr copies, so shared row spellings
    shrink the build input without adding indirection to decode.
    """
    def __init__(self):
        self.rows = {}
        self.order = []
        self.offsets = {}

    def add(self, rows):
        indices = tuple(self.rows.setdefault(row, len(self.rows)) for row in rows)
        if indices not in self.offsets:
            self.offsets[indices] = len(self.order)
            self.order.extend(indices)
        return self.offsets[indices]

    def emit(self, lines, typename, name):
        lines.append(f"constexpr {typename} {name}Row[] = {{")
        lines.extend(f"    {row}," for row in self.rows)
        lines.append("};")
        if len(self.rows) > 65536:
            raise ValueError(f"{typename} row ids exceed uint16_t")
        lines.append(f"constexpr std::uint16_t {name}Ids[] = {{")
        chunked(lines, self.order, 20)
        lines.append("};")
        lines.append(f"constexpr auto {name}Pool = expand({name}Row, {name}Ids);")
        lines.append(f"constexpr const {typename}* {name} = {name}Pool.rows;")
        lines.append("")


def target_suffix(arch):
    # Keep the original names for the SM120-only legacy data.
    return "" if arch == TARGETS[0] else f"Sm{arch}"


def emit_enum_and_table_data(lines, dbs):
    """One name space per target. Identical entries share storage."""
    enums, tables = {}, {}
    enum_defs, table_defs = {}, {}
    enum_entries, table_inputs, table_outputs = [], [], []
    for arch, db in dbs.items():
        enum_defs[arch] = []
        table_defs[arch] = []
        for name, values in sorted(db["enums"].items()):
            if not values:
                continue
            key = tuple(sorted((str(k), -1 if v is None else int(v))
                               for k, v in values.items()))
            if key not in enums:
                enums[key] = len(enum_entries)
                enum_entries.extend(f"{{{cq(k)}, {v}}}" for k, v in key)
            enum_defs[arch].append(
                f"    {{{cq(name)}, {len(key)}, &kEnumEntries[{enums[key]}]}},")
        for name, t in sorted(db["tables"].items()):
            if not t["rows"]:
                continue
            key = tuple((",".join(map(str, r["in"])), str(r["out"]))
                        for r in t["rows"])
            if key not in tables:
                tables[key] = len(table_inputs)
                table_inputs.extend(cq(s) for s, _ in key)
                table_outputs.extend(cq(s) for _, s in key)
            offset = tables[key]
            illegal = "true" if t.get("illegal") else "false"
            table_defs[arch].append(
                f"    {{{cq(name)}, {len(key)}, &kTableIn[{offset}], "
                f"&kTableOut[{offset}], {illegal}}},")
    lines.append("namespace {")
    lines.append("constexpr EnumEntry kEnumEntries[] = {")
    chunked(lines, enum_entries, 5)
    lines.append("};")
    lines.append("constexpr const char* kTableIn[] = {")
    chunked(lines, table_inputs, 6)
    lines.append("};")
    lines.append("constexpr const char* kTableOut[] = {")
    chunked(lines, table_outputs)
    lines.append("};")
    lines.append("}  // namespace")
    for arch in dbs:
        suffix = target_suffix(arch)
        for kind, defs in (("Enum", enum_defs), ("Table", table_defs)):
            lines.append(f"const {kind}Def k{kind}s{suffix}[] = {{")
            lines.extend(defs[arch])
            lines.append("};")
            lines.append(f"const std::uint32_t kNum{kind}s{suffix} = {len(defs[arch])};")
    lines.append("")


def emit_variant_pool(lines, variants):
    ranges = {}
    fields, slots, conds, preds = RowPool(), RowPool(), RowPool(), RowPool()
    offsets = []

    def emit_field(f):
        key = tuple(f["ranges"])
        if key not in ranges:
            ranges[key] = sum(2 * len(r) for r in ranges)
        idx = ranges[key]
        return (f"{{{cq(f['name'])}, {f['width']}, {len(f['ranges'])}, "
                f"&kFieldRanges[{idx}], {cq(f['rhs'])}, {f['rhs_kind']}, "
                f"{f['scale']}}}")

    def emit_slot(s):
        dflt = cq(str(s["default"])) if s["default"] is not None else "nullptr"
        return (f"{{{cq(s['name'])}, {cq(s['type'])}, {dflt}, "
                f"{'true' if s['modifier'] else 'false'}}}")

    for v in variants:
        fi = fields.add(emit_field(f) for f in v["fields"])
        si = slots.add(emit_slot(s) for s in v["slots"])
        ci = conds.add(f"{{{cq(c['error'])}, {cq(c['predicate'])}, {cq(c['message'])}}}"
                       for c in v["conds"])
        pi = preds.add(f"{{{cq(k)}, {cq(val)}}}" for k, val in v["preds"])
        offsets.append((fi, si, ci, pi))

    lines += [
        "// Expand compact row-id streams once at compile time. The execution",
        "// path still sees the contiguous metadata spans from the public ABI.",
        "template<class T, std::size_t M, std::size_t N>",
        "constexpr auto expand(const T (&rows)[M], const std::uint16_t (&ids)[N]) {",
        "    struct Pool { T rows[N]; };",
        "    Pool out{};",
        "    for (std::size_t i = 0; i < N; ++i) out.rows[i] = rows[ids[i]];",
        "    return out;",
        "}",
        "",
    ]
    lines.append("constexpr std::uint8_t kFieldRanges[] = {")
    chunked(lines, [n for rs in ranges for pair in rs for n in pair], 20)
    lines.append("};")
    fields.emit(lines, "Field", "kFields")
    slots.emit(lines, "Slot", "kSlots")
    conds.emit(lines, "Cond", "kConds")
    preds.emit(lines, "Pred", "kPreds")
    return offsets


def emit_checks(lines, variants, var_cond_meta, offsets):
    """Share identical inferred legality programs across ISA versions.

    A check includes the full resolved expression, not just the dump's text.
    This preserves differences in enum values, table rows and target limits.
    """
    programs = {}
    slot_groups = {}
    bindings = []
    lines.append("inline CondResult reject(const Cond& c) {")
    lines.append("    return {c.error, c.message};")
    lines.append("}")
    for meta, (_, _, ci, _) in zip(var_cond_meta, offsets):
        if not meta:
            bindings.append(("nullptr", 0, "nullptr"))
            continue
        keys = tuple(meta["slot_names"])
        if keys and keys not in slot_groups:
            i = slot_groups[keys] = len(slot_groups)
            lines.append(f"static const char* const slots{i}[] = {{"
                         + ", ".join(map(cq, keys)) + "};")
        key = (ci, tuple(expr for expr, _, _ in meta["pairs"]))
        if key not in programs:
            i = programs[key] = len(programs)
            lines.append(f"static std::optional<CondResult> check{i}("
                         "const semu::Word128&, [[maybe_unused]] const std::int64_t* s) {")
            for j, (expr, _, _) in enumerate(meta["pairs"]):
                expr = re.sub(r"\bs_(\d+)\b", r"s[\1]", expr)
                lines.append(f"    if (!({expr})) return reject(kConds[{ci + j}]);")
            lines.append("    return std::nullopt;")
            lines.append("}")
        bindings.append((f"&check{programs[key]}", len(keys),
                         f"slots{slot_groups[keys]}" if keys else "nullptr"))
    return bindings


def emit_target_data(lines, by_arch):
    offset = 0
    for arch, variants in by_arch.items():
        suffix = target_suffix(arch)
        # All indices are global, even for non-SM120 targets.
        i = 0
        starts = []
        for op in range(8192):
            starts.append(offset + i)
            while i < len(variants) and variants[i]["opcode"] == op:
                i += 1
        if i != len(variants):
            raise ValueError(f"SM{arch}: opcode outside 13-bit range")
        offset += i
        starts.append(offset)
        lines.append(f"const std::uint32_t kOpcodeStart{suffix}[8193] = {{")
        chunked(lines, starts, 16)
        lines.append("};")

    lines.append("TargetData target_data(Architecture arch) {")
    lines.append("    switch (arch) {")
    for arch in by_arch:
        suf = target_suffix(arch)
        lines.append(f"        case Architecture::kSm{arch}:")
        lines.append(f"            return {{kOpcodeStart{suf}, kEnums{suf}, kNumEnums{suf},"
                     f" kTables{suf}, kNumTables{suf}}};")
    lines.append('    }')
    lines.append('    throw std::invalid_argument("unsupported SASS architecture");')
    lines.append("}")


def emit_size_fns(lines, size_meta):
    """Identical bit extractions share a function even across targets."""
    unique = {}
    bindings = []
    lines.append("namespace semu::isa::metadata {")
    lines.append("namespace {")
    for m in size_meta:
        by_key = {}
        for ki, _, _, expr in m["methods"] if m else ():
            if expr not in unique:
                i = unique[expr] = len(unique)
                lines.append(f"std::int64_t size{i}(const semu::Word128& w) "
                             f"{{ (void)w; return {expr}; }}")
            by_key[ki] = f"&size{unique[expr]}"
        cells = [by_key.get(ki, "nullptr") for ki in range(max(by_key, default=-1) + 1)]
        bindings.append("    {" + ", ".join(cells) + "},")
    lines.append("}  // namespace")
    lines.append("const SizeFn kSizeFns[][kNumSizeKeys] = {")
    lines.extend(bindings)
    lines.append("};")
    lines.append("}  // namespace semu::isa::metadata")


def emit_cpp(out: Path, dbs: dict, by_arch: dict, variants: list,
             mnemonics, classes, pipes, mnemonic_id, class_id, pipe_id,
             var_cond_meta, cond_table_helpers,
             size_keys, size_meta) -> None:
    lines = [
        "// Generated file -- do not edit.  Regenerate with:",
        "//   python3 semu/tools/gen_isa.py",
        "#include \"isa_data.hpp\"",
        "#include <semu/core/word.hpp>",
        "",
        "#include <cstring>",
        "#include <stdexcept>",
        "",
        "namespace semu::isa {",
    ]

    db = dbs[TARGETS[0]]
    emit_enum_and_table_data(lines, dbs)

    # ---- mnemonic / variant-class / pipe name tables (enum-value indexed;
    # index 0 = kUnknown -> "") ----
    lines.append("const char* const kMnemonicNames[] = {")
    lines.append('    "",')
    for n in mnemonics:
        lines.append(f"    {cq(n)},")
    lines.append("};")
    lines.append("")
    lines.append("const char* const kVariantClassNames[] = {")
    lines.append('    "",')
    for n in classes:
        lines.append(f"    {cq(n)},")
    lines.append("};")
    lines.append("")
    lines.append("const char* const kPipeNames[] = {")
    lines.append('    "",')
    for n in pipes:
        lines.append(f"    {cq(n)},")
    lines.append("};")
    lines.append("")

    # ---- name -> enum reverse lookups ----
    lines.append("namespace {")
    lines.append("std::int32_t lookup_name(const char* const* names, "
                 "std::uint32_t n, const char* name) {")
    lines.append("    if (!name) return 0;")
    lines.append("    for (std::uint32_t i = 1; i <= n; ++i)")
    lines.append("        if (std::strcmp(names[i], name) == 0) "
                 "return static_cast<std::int32_t>(i);")
    lines.append("    return 0;  // unknown")
    lines.append("}")
    lines.append("}")
    lines.append("")
    lines.append("Mnemonic mnemonic_from_name(const char* name) {")
    lines.append("    return static_cast<Mnemonic>(lookup_name("
                 "kMnemonicNames, kNumMnemonics, name));")
    lines.append("}")
    lines.append("VariantClass variant_class_from_name(const char* name) {")
    lines.append("    return static_cast<VariantClass>(lookup_name("
                 "kVariantClassNames, kNumVariantClasses, name));")
    lines.append("}")
    lines.append("Pipe pipe_from_name(const char* name) {")
    lines.append("    return static_cast<Pipe>(lookup_name("
                 "kPipeNames, kNumPipes, name));")
    lines.append("}")
    lines.append("")

    # ---- parameters / constants ----
    pkeys = sorted(db["parameters"])
    lines.append("const char* const kParameters[] = {")
    for k in pkeys:
        lines.append(f"    {cq(k)},")
    lines.append("};")
    lines.append("const std::int64_t kParameterVals[] = {")
    for k in pkeys:
        lines.append(f"    {int(db['parameters'][k])},")
    lines.append("};")
    lines.append(f"const std::uint32_t kNumParameters = {len(pkeys)};")
    lines.append("")

    ckeys = sorted(db["constants"])
    lines.append("const char* const kConstants[] = {")
    for k in ckeys:
        lines.append(f"    {cq(k)},")
    lines.append("};")
    lines.append("const std::int64_t kConstantVals[] = {")
    for k in ckeys:
        lines.append(f"    {int(db['constants'][k])},")
    lines.append("};")
    lines.append(f"const std::uint32_t kNumConstants = {len(ckeys)};")
    lines.append("")

    # ---- variants ----
    lines.append("namespace {")
    # shared condition-table membership/value helpers (integer tuples,
    # deduped by table name)
    for h in cond_table_helpers:
        lines.append(h)
    offsets = emit_variant_pool(lines, variants)
    bindings = emit_checks(lines, variants, var_cond_meta, offsets)
    lines.append("}  // namespace")
    lines.append("")

    # variant structs
    lines.append(f"const Variant kVariants[] = {{")
    for i, v in enumerate(variants):
        nf = len(v["fields"])
        ns = len(v["slots"])
        nc = len(v["conds"])
        np_ = len(v["preds"])
        foff, soff, coff, poff = offsets[i]
        chk, ncslots, cslots = bindings[i]
        lines.append(
            f"    {{static_cast<Mnemonic>({mnemonic_id[v['mnemonic']]}), "
            f"static_cast<VariantClass>({class_id[v['class']]}), "
            f"{v['opcode']}, static_cast<Pipe>({pipe_id[v['pipe']]}), "
            f"{ns}, &kSlots[{soff}], {nf}, "
            f"&kFields[{foff}], {nc}, &kConds[{coff}], {chk}, "
            f"{ncslots}, {cslots}, {np_}, "
            f"&kPreds[{poff}], {'true' if v['alternate'] else 'false'}}},")
    lines.append("};")
    lines.append(f"const std::uint32_t kNumVariants = {len(variants)};")
    # CCTL alone spans both classes on SM120. Keep the distinction per
    # form without growing every ISA descriptor. SM90 remains conservative.
    profile = json.loads((REPO / "assembler/targets/sm120/scheduling.json").read_text())
    overrides = set(profile["mio_issue_overrides"])
    fixed = [barrier_fixed_issue(v["arch"], v["mnemonic"], v["instruction_type"], overrides)
             for v in variants]
    lines += ["", "bool barrier_fixed_issue(std::uint32_t variant) {",
              "    static constexpr std::uint64_t fixed[] = {"]
    for i in range(0, len(fixed), 64):
        word = sum(int(value) << j for j, value in enumerate(fixed[i:i + 64]))
        lines.append(f"        0x{word:016x}ull,")
    lines += ["    };",
              f"    return variant < {len(fixed)} && ((fixed[variant / 64] >> (variant % 64)) & 1u);",
              "}"]
    lines.append("")
    emit_target_data(lines, by_arch)
    lines.append("}  // namespace semu::isa")
    lines.append("")
    emit_size_fns(lines, size_meta)

    write_generated(out, "\n".join(lines))


_CPP_KEYWORDS = set("""alignas alignof and and_eq asm auto bitand bitor bool break case catch char
char8_t char16_t char32_t class compl concept const consteval constexpr constinit const_cast
continue co_await co_return co_yield decltype default delete do double dynamic_cast else enum
explicit export extern false float for friend goto if inline int long mutable namespace new
noexcept not not_eq nullptr operator or or_eq private protected public register reinterpret_cast
requires return short signed sizeof static static_assert static_cast struct switch template this
thread_local throw true try typedef typeid typename union unsigned using virtual void volatile
wchar_t while xor xor_eq""".split())

SCHED = {"req", "req_bit_set", "usched_info", "batch_t", "pm_pred",
         "reuse_src_a", "reuse_src_b", "reuse_src_c", "reuse_src_d",
         "rd", "wr", "src_rel_sb", "dst_wr_sb"}

OPERAND_KIND = {
    "Register": "kRegister", "NonZeroRegister": "kRegister",
    "ZeroRegister": "kRegister",
    "UniformRegister": "kUniformRegister",
    "NonZeroUniformRegister": "kUniformRegister",
    "ZeroUniformRegister": "kUniformRegister",
    "Predicate": "kPredicate", "UniformPredicate": "kUniformPredicate",
    "SImm": "kSImm", "RSImm": "kSImm",
    "UImm": "kUImm",
    "F32Imm": "kFImm32", "F64Imm": "kFImm64", "F16Imm": "kFImm16",
    "DESC": "kDesc", "TMA": "kDesc",
    "ConstantOperand": "kConstant", "BindlessOperand": "kBindlessConstant",
}


def shape_operand_roles(v):
    """Positional (display-order) operand roles for a variant: distinct
    non-modifier, non-schedule, non-Pg FORMAT slot names, first appearance."""
    roles = []
    seen = set()
    for s in v["slots"]:
        n = s["name"]
        if n == "Pg" or n in SCHED or s["modifier"]:
            continue
        if n in seen:
            continue
        seen.add(n)
        roles.append(s)
    # The ALU on SM90 can read a constant in place of a register or an
    # immediate. Its FORMAT has three slots, e.g. Sc,Sc_bank,Sc_addr.
    # Keep these as one positional source. Real constant-space loads use
    # their own explicit address operands and retain their native shape.
    if v["mnemonic"] not in {"LDC", "LDCU", "ULDC", "CCTL"}:
        for i, op in enumerate(roles):
            if op["type"] not in ("C", "CX"):
                continue
            bound = op["type"] == "C"
            slot = op["name"]
            expected = ([slot + "_bank", slot + "_addr"] if bound else
                        ["UR" + slot[-1], slot + "_offset"])
            if [r["name"] for r in roles[i + 1:i + 3]] != expected:
                raise ValueError(f"{v['class']}: unrecognized constant operand")
            ty = "ConstantOperand" if bound else "BindlessOperand"
            roles[i:i + 3] = [dict(op, type=ty)]
            break
    return roles


def shape_modifier_slots(v):
    return [s for s in v["slots"] if s["modifier"] and s["name"] not in SCHED]


# ---------------------------------------------------------------------------
# Polyvalent-group splitting (arch-specific injection).
#
# The (mnemonic, nops) groups listed in shapes_poly_config.py reuse one
# ops[] position for operands of different meaning across their variants
# (see docs/ops-array-polyvalence.md).  For those groups the generator emits
# one `Decoded<Mnemonic><Nops>_<k>` struct PER KIND-COLLAPSED ROLE
# SIGNATURE: the variant role order with kind-only slots collapsed
# ({Rb,Sb,URb} etc. share one key), so every split struct is
# position-unambiguous.  Automatic detection is deliberately NOT used -- the
# list is curated per arch and injected at generation time.
# ---------------------------------------------------------------------------

# Kind-collapse: FORMAT slot names that are the SAME operand role differing
# only in kind (register / uniform register / immediate).  Two slots in one
# collapse family are never semantically distinct; slots NOT listed keep
# their own key and therefore force a split.
KIND_COLLAPSE = {
    "Rb": "b", "Sb": "b", "URb": "b",
    "Rc": "c", "Sc": "c", "URc": "c",
    "Ra": "a", "URa": "a",
    "Ra_offset": "off", "Sa_offset": "off", "URa_offset": "off",
    "Rb2": "b2", "Sc2": "c2",
}


def load_poly_groups():
    """Arch-specific polyvalent (mnemonic, nops) group set.  Missing config
    or import failure degrades to an empty set (no splits)."""
    try:
        from shapes_poly_config import POLY_GROUPS
        return set(POLY_GROUPS)
    except Exception:
        return set()


def split_signature(roles):
    """Kind-collapsed role signature of a variant (tuple of canonical keys)."""
    return tuple(KIND_COLLAPSE.get(r["name"], r["name"]) for r in roles)


def shape_type_name(key):
    """Decoded<Mnemonic><Nops>[_k] for a (mn, nops[, split]) group key."""
    name = f"Decoded{cident(key[0])}{key[1]}"
    if len(key) > 2:
        name += f"_{key[2]}"
    return name


# Kind-only operand families -> canonical FIELD name.  A position whose slot
# names across variants span one family is a single operand role (register /
# uniform / immediate); the field is named by that role (the kind lives in the
# OperandValue).  Multi-name positions NOT in a family are semantic
# polyvalence — those groups are split by their kind-collapsed signature, so
# they never reach this naming pass (asserted below).
FIELD_FAMILIES = [
    (frozenset({"Rb", "Sb", "URb"}), "b"),
    (frozenset({"Rc", "Sc", "URc"}), "c"),
    (frozenset({"Ra", "URa"}), "a"),
    (frozenset({"Ra_offset", "Sa_offset", "URa_offset"}), "off"),
    (frozenset({"Rb2", "Sc2"}), "b2"),
]


def group_field_names(members):
    """Per-position canonical field names of a decoded-struct group.
    members = [(variant_idx, v, roles)...] (already split by shape signature,
    so every position is either single-named or one kind-only family)."""
    names_by_pos = {}
    for _i, _v, roles in members:
        for p, r in enumerate(roles):
            names_by_pos.setdefault(p, set()).add(r["name"])
    fields = []
    for p in sorted(names_by_pos):
        names = names_by_pos[p]
        if len(names) == 1:
            fields.append(next(iter(names)))
            continue
        fam = None
        for fset, fname in FIELD_FAMILIES:
            if names <= fset:
                fam = fname
                break
        if fam is None:
            raise AssertionError(
                f"unexpected multi-name operand position {sorted(names)} "
                "(group was not split or family map missing)")
        fields.append(fam)
    return fields


def build_shape_groups(variants):
    """Group variants into decoded-struct groups.  Keys are (mnemonic,
    operand-count) normally, or (mnemonic, operand-count, split-k) for the
    polyvalent groups declared in shapes_poly_config.py (split by
    kind-collapsed role signature, k = sorted-signature index).  Returns
    (groups, order, vid2gid, variant_split) where groups[key] =
    [(variant_idx, v, roles)...], order = keys in first-appearance order,
    vid2gid[variant_idx] = group index, variant_split[variant_idx] = split
    ordinal or -1 (no split)."""
    poly = load_poly_groups()
    raw = OrderedDict()
    for i, v in enumerate(variants):
        roles = shape_operand_roles(v)
        key = (v["mnemonic"], len(roles))
        raw.setdefault(key, []).append((i, v, roles))
    groups = OrderedDict()
    order = []
    vi_key = {}  # variant idx -> group key
    for key, members in raw.items():
        # Legacy split names are part of the typed SM120 API. Never let a
        # new target's signature displace an existing group or split id.
        subs = {}
        original = set()
        for m in members:
            sg = split_signature(m[2])
            subs.setdefault(sg, []).append(m)
            if m[1].get("arch", TARGETS[0]) == TARGETS[0]:
                original.add(sg)
        signatures = sorted(original) + sorted(subs.keys() - original)
        unsplit = key not in poly and (len(subs) == 1 or len(original) == 1)
        if key not in poly and len(original) > 1:
            raise ValueError(f"unregistered SM120 shape split: {key}")
        for k, sg in enumerate(signatures):
            gkey = key if unsplit and k == 0 else (*key, k - int(unsplit))
            groups[gkey] = subs[sg]
            order.append(gkey)
            for m in subs[sg]:
                vi_key[m[0]] = gkey
    gid = {k: n for n, k in enumerate(order)}
    vid2gid = [gid[vi_key[i]] for i in range(len(variants))]
    variant_split = [k[2] if len(k) > 2 else -1 for k in
                     (vi_key[i] for i in range(len(variants)))]
    return groups, order, vid2gid, variant_split


def shape_members(group_members, enum_types):
    """Union of typed modifier members across a group's variants.  Returns an
    OrderedDict member_name -> (type_cident_or_'std::uint8_t', source_slot_name),
    with the same collision handling as the type declaration (SAT_/private_)."""
    out = OrderedDict()
    for _i, v, _roles in group_members:
        for s in shape_modifier_slots(v):
            ty = s["type"]
            tyid = cident(ty) if ty in enum_types else "std::uint8_t"
            mn = cident(s["name"])
            if mn == tyid or mn in _CPP_KEYWORDS:
                mn += "_"
            if mn in out:
                continue
            out[mn] = (tyid, s["name"])
    return out


def emit_shapes_hpp(out: Path, db: dict, variants: list) -> None:
    """Emit isa_shapes.hpp: the typed decoded-IR schema (design review + later
    migration).  Pure addition -- does NOT replace the existing DecodedInstruction.
    Groups decoded types by (mnemonic, operand-count); operands are a positional
    union array; modifiers are reusable enums as typed members."""
    L = []
    L.append("// Generated file -- do not edit.  Regenerate with:")
    L.append("//   python3 semu/tools/gen_isa.py --shapes")
    L.append("//")
    L.append("// Typed decoded-IR schema used by the decoder's main storage path.")
    L.append("#pragma once")
    L.append("")
    L.append("#include <cstdint>")
    L.append("#include <cstring>")
    L.append("#include <optional>")
    L.append("#include <memory>")
    L.append("#include <semu/decoder/decoded_base.hpp>")
    L.append('#pragma push_macro("NAN")')
    L.append("#ifdef NAN")
    L.append("#undef NAN")
    L.append("#endif")
    L.append("")
    L.append("namespace semu::shape {")

    # ---- OperandKind + OperandValue ----
    L.append("")
    L.append("enum class OperandKind : std::uint8_t {")
    for k in ("kRegister", "kUniformRegister", "kPredicate",
              "kUniformPredicate", "kSImm", "kUImm", "kFImm16", "kFImm32",
              "kFImm64", "kDesc", "kSpecial", "kConstant", "kBindlessConstant"):
        L.append(f"    {k},")
    L.append("};")
    L.append("")
    L.append("struct OperandValue {")
    L.append("    std::uint8_t kind;   // OperandKind")
    L.append("    std::uint8_t flags;  // bit0 negate, bit1 absolute, bit2 pred_not, bit3 invert")
    L.append("    union {")
    L.append("        std::uint64_t uimm64;  std::int64_t simm64;")
    L.append("        std::uint32_t uimm32;  std::int32_t simm32;")
    L.append("        float fimm32;          double dimm64;")
    L.append("        std::uint16_t uimm16;  std::uint8_t uimm8;")
    L.append("        std::int16_t simm16;   std::int8_t simm8;")
    L.append("        std::int32_t reg_idx;  std::int32_t ureg_idx;")
    L.append("        std::uint8_t pred_idx; std::uint64_t desc;")
    L.append("    } v;")
    L.append("};")  # == 0 if C++ reserves padding

    # ---- reusable modifier enums (deduped by modifier FORMAT type).  A type
    # whose enum has no int-valued entries (e.g. ABSONLY) yields no enum; the
    # corresponding struct member degrades to std::uint8_t.
    modtypes = set()
    for v in variants:
        for s in shape_modifier_slots(v):
            modtypes.add(s["type"])
    enum_types = {t for t in modtypes
                  if any(v is not None for v in db["enums"].get(t, {}).values())}
    L.append("")
    L.append("// Reusable modifier enums (one per modifier FORMAT type).")
    for t in sorted(enum_types):
        enum = db["enums"][t]
        entries = [(str(n), enum[n]) for n in enum if enum[n] is not None]
        L.append(f"enum class {cident(t)} : std::int32_t {{")
        used = set()
        for name, val in sorted(entries, key=lambda x: (str(x[1]), x[0])):
            mid = f"k{cident(str(name))}"
            if mid in used:
                continue
            used.add(mid)
            L.append(f"    {mid} = {int(val)},")
        L.append("};")

    # ---- group variants by (mnemonic, operand-count) ----
    groups, order, vid2gid, variant_split = build_shape_groups(variants)

    L.append("")
    L.append("// Derived decoded types: one per (mnemonic, operand-count); the")
    L.append("// polyvalent groups declared in shapes_poly_config.py emit one")
    L.append("// Decoded<Mnemonic><N>_<k> per kind-collapsed role signature, so")
    L.append("// every struct's ops[] positions are unambiguous.  Operands are")
    L.append("// positional role order; modifiers are typed enum members.")
    L.append("// Every operand is ONE NAMED OperandValue FIELD (no ops[] array):")
    L.append("// each position has a stable field name across the group's")
    L.append("// variants (kind-only families {Rb,Sb,URb} etc. collapse to a")
    L.append("// single field; the OperandValue kind carries register / uniform")
    L.append("// / immediate at runtime).")
    for key in order:
        members = groups[key]
        type_name = shape_type_name(key)
        fields = group_field_names(members)
        L.append(f"struct {type_name} : DecodedInstruction {{")
        L.append("    std::unique_ptr<DecodedInstruction> clone() const override {")
        L.append(f"        return std::make_unique<{type_name}>(*this);")
        L.append("    }")
        if fields:
            L.append("    // Named operand fields (one per role position).")
            for f in fields:
                L.append(f"    OperandValue {f};")
        modseen = shape_members(members, enum_types)
        for mname, (tyid, _src) in modseen.items():
            L.append(f"    {tyid} {mname};")
        # 2b-3 plan-b: subclass flags set at fill time from the variant CLASS
        # name (X/wide/hi/imm64/fp traits), so the interpreter can dispatch
        # without string or slot-id lookups.
        L.append("    std::uint8_t subclass;  // generated semantic flags")
        if key[0] == "BAR":
            # The barrier-id encoding (barname field) is not a FORMAT slot;
            # expose it as a typed member for do_bar.
            L.append("    std::uint8_t barname;  // unsurfaced barrier-id field")
        L.append("};")


    L.append("")
    L.append("}  // namespace semu::shape")
    L.append("")
    L.append("// The per-variant operand-role manifest (ShapeManifest /")
    L.append("// kShapeManifests / kShapeRoles_*) lives in isa_manifest.hpp — a")
    L.append("// decode/CLI/test bridge header NOT included by the interpreter,")
    L.append("// which reads n_ops from DecodedInstruction::n_ops (set at fill")
    L.append("// time) instead.")
    L.append("")
    L.append('#pragma pop_macro("NAN")')
    L.append("")
    write_generated(out, "\n".join(L))


# Semantic subclass bits injected into the typed Decoded* at fill time (2b-3
# plan b): variants whose CLASS name carries a dispatch-relevant trait that has
# no FORMAT-slot/typed-member representation get a compile-time-set flag.  The
# interpreter reads `inst.subclass & <bit>` -- no string/int lookup.
_lookup_subclass = {
    "_x": 1,
    "wide": 2,
    "hi": 4,
    "imm64": 8,
    "_fp": 16,
}


def variant_subclass(cls: str) -> int:
    bits = 0
    for key, bit in _lookup_subclass.items():
        if key in cls:
            bits |= bit
    return bits


def emit_manifest_hpp(out: Path, variants: list) -> None:
    """Emit the role list and dispatch group for each architecture's variants."""
    _, _, ids, _ = build_shape_groups(variants)
    lines = [
        "// Generated file -- do not edit. Regenerate with:",
        "//   python3 semu/tools/gen_isa.py --shapes",
        "#pragma once",
        "",
        "#include <cstdint>",
        '#include "isa_shapes.hpp"',
        "",
        "namespace semu::shape {",
        "",
        "struct ShapeOpRole {",
        "    const char* slot;",
        "    std::uint8_t pos;",
        "    OperandKind kind;",
        "};",
        "static_assert(sizeof(ShapeOpRole) <= 16);",
        "static_assert(sizeof(OperandValue) <= 16);",
        "struct ShapeManifest {",
        "    std::uint16_t n_ops;",
        "    const ShapeOpRole* ops;",
        "    std::uint16_t group;",
        "    std::uint8_t subclass;",
        "};",
        "",
    ]
    roles = {}
    manifests = []
    for i, v in enumerate(variants):
        seq = tuple((s["name"], OPERAND_KIND.get(s["type"], "kSpecial"))
                    for s in shape_operand_roles(v))
        if len(seq) > 16:
            raise ValueError(f"{v['class']} has more than 16 operand roles")
        if seq and seq not in roles:
            roles[seq] = "kShapeRoles_" + str(i)
            rows = ", ".join(f"{{{cq(slot)}, {p}, OperandKind::{kind}}}"
                             for p, (slot, kind) in enumerate(seq))
            lines.append(f"inline constexpr ShapeOpRole {roles[seq]}[] = {{{rows}}};")
        ref = roles.get(seq, "nullptr")
        manifests.append(f"    {{{len(seq)}, {ref}, {ids[i]}, {variant_subclass(v['class'])}}},")
    lines.append("inline constexpr ShapeManifest kShapeManifests[] = {")
    lines.extend(manifests)
    lines.append("};")
    lines.append("}  // namespace semu::shape")
    lines.append("")
    write_generated(out, "\n".join(lines))


def emit_shapes_fill(out: Path, db: dict, variants: list) -> None:
    """Generate one set of typed accessors per shape, shared by all targets.

    Operand kinds, role names and subclass flags vary by variant; dispatch
    only once per group of variants with the same named C++ fields.
    """
    enum_types = {t for t in
                  (s["type"] for v in variants for s in shape_modifier_slots(v))
                  if any(val is not None for val in
                         db["enums"].get(t, {}).values())}
    groups, order, _, _ = build_shape_groups(variants)
    fields = [group_field_names(groups[k]) for k in order]
    mods = [shape_members(groups[k], enum_types) for k in order]
    names = [shape_type_name(k) for k in order]
    if len(set(names)) != len(names):
        raise ValueError("decoded shape type collision")
    lines = [
        "// Generated file -- do not edit. Regenerate with:",
        "//   python3 semu/tools/gen_isa.py --shapes",
        "#pragma once",
        "",
        "#include <cstdint>",
        '#include "isa_manifest.hpp"',
        "#include <semu/decoder/shape_in.hpp>",
        "",
        "namespace semu::shape {",
        "",
        "inline std::unique_ptr<DecodedInstruction> make_by_variant(std::uint32_t vi) {",
        "    if (vi >= isa::kNumVariants) return nullptr;",
        "    switch (kShapeManifests[vi].group) {",
    ]
    for gid, name in enumerate(names):
        lines.append(f"    case {gid}: return std::make_unique<{name}>();")
    lines.extend([
        "    default: return nullptr;",
        "    }",
        "}",
        "",
        "inline void fill_by_variant(std::uint32_t vi, const FillIn& in, void* storage) {",
        "    if (vi >= isa::kNumVariants || !storage) return;",
        "    const auto& mf = kShapeManifests[vi];",
        "    auto fill = [&](OperandValue& op, unsigned pos) {",
        "        const auto& role = mf.ops[pos];",
        "        op.kind = static_cast<std::uint8_t>(role.kind);",
        "        op.flags = in.flags(role.slot);",
        "        operand_set_value(op, role.kind, in.value(role.slot));",
        "    };",
        "    switch (mf.group) {",
    ])
    for gid, name in enumerate(names):
        lines.append(f"    case {gid}: {{")
        lines.append(f"        auto& out = *static_cast<{name}*>(storage);")
        lines.append("        out.n_ops = static_cast<std::uint8_t>(mf.n_ops);")
        lines.append("        out.subclass = mf.subclass;")
        if order[gid][0] == "BAR":
            lines.append('        out.barname = static_cast<std::uint8_t>(in.value("barname"));')
        for p, field in enumerate(fields[gid]):
            lines.append(f"        fill(out.{field}, {p});")
        for field, (_, src) in mods[gid].items():
            lines.append(f"        out.{field} = static_cast<decltype(out.{field})>(in.value({cq(src)}));")
        lines.append("        break;")
        lines.append("    }")
    lines.extend([
        "    }",
        "}",
        "",
        "inline void fill_operand_fields(std::uint32_t vi,",
        "                                const DecodedInstruction* inst,",
        "                                const OperandValue* out[16]) {",
        "    if (!inst || vi >= isa::kNumVariants) return;",
        "    switch (kShapeManifests[vi].group) {",
    ])
    for gid, name in enumerate(names):
        if not fields[gid]:
            continue
        lines.append(f"    case {gid}: {{")
        lines.append(f"        const auto& o = *static_cast<const {name}*>(inst);")
        for p, field in enumerate(fields[gid]):
            lines.append(f"        out[{p}] = &o.{field};")
        lines.append("        break;")
        lines.append("    }")
    lines.extend([
        "    }",
        "}",
        "",
        "inline const OperandValue* operand_field(std::uint32_t vi,",
        "                                         const DecodedInstruction* inst,",
        "                                         std::uint16_t p) {",
        "    if (!inst || vi >= isa::kNumVariants || p >= inst->n_ops ||",
        "        p >= kShapeManifests[vi].n_ops) return nullptr;",
        "    const OperandValue* f[16]{};",
        "    fill_operand_fields(vi, inst, f);",
        "    return f[p];",
        "}",
        "",
        "// Inspect only modifier fields present in this variant. A sibling",
        "// in the same typed group can have a different set of modifiers.",
        "inline std::optional<std::uint64_t> slot_value_by_variant(",
        "    std::uint32_t vi, const DecodedInstruction* inst, const char* name) {",
        "    if (!inst || !name || vi >= isa::kNumVariants) return std::nullopt;",
        "    const auto& mf = kShapeManifests[vi];",
        "    for (std::uint16_t i = 0; i < mf.n_ops; ++i) {",
        "        if (std::strcmp(mf.ops[i].slot, name) != 0) continue;",
        "        if (const auto* op = operand_field(vi, inst, i))",
        "            return static_cast<std::uint64_t>(operand_value_as_i64(*op));",
        "        return std::nullopt;",
        "    }",
        "    const auto& v = isa::kVariants[vi];",
        "    bool present = false;",
        "    for (std::uint16_t i = 0; i < v.nslots; ++i) {",
        "        if (v.slots[i].modifier && std::strcmp(v.slots[i].name, name) == 0) {",
        "            present = true;",
        "            break;",
        "        }",
        "    }",
        "    if (!present) return std::nullopt;",
        "    switch (mf.group) {",
    ])
    for gid, name in enumerate(names):
        if not mods[gid]:
            continue
        lines.append(f"    case {gid}: {{")
        lines.append(f"        const auto& o = *static_cast<const {name}*>(inst);")
        for field, (_, src) in mods[gid].items():
            lines.append(f"        if (std::strcmp(name, {cq(src)}) == 0)")
            lines.append(f"            return static_cast<std::uint64_t>(o.{field});")
        lines.append("        break;")
        lines.append("    }")
    lines.extend([
        "    }",
        "    return std::nullopt;",
        "}",
        "",
        "}  // namespace semu::shape",
        "",
    ])
    write_generated(out, "\n".join(lines))


def build_databases(paths):
    dbs, by_arch = {}, {}
    for arch in TARGETS:
        path = Path(paths[arch])
        if not path.is_file():
            raise SystemExit(f"{path} missing, run python3 tools/parse_sm{arch}.py")
        with path.open(encoding="utf-8") as f:
            db = json.load(f)
        source = db["meta"]["source"].replace("_", "")
        if source != f"sm{arch}instructions.txt":
            raise ValueError(f"{path} is not an SM{arch} database")
        dbs[arch] = db
        by_arch[arch] = build_variants(db)
        for v in by_arch[arch]:
            v["arch"] = arch
    return dbs, by_arch


def merged_shape_enums(dbs):
    """Preserve existing enum names and add new types used by other targets.

    Shape members store the operand's raw modifier value. The authoritative
    name for a raw value is the per-target runtime EnumDef, not the shared
    type declaration (different ISA versions can assign different values).
    """
    merged = {}
    for db in dbs.values():
        for name, enum in db["enums"].items():
            out = merged.setdefault(name, {})
            for key, value in enum.items():
                if out.get(key) is None:
                    out[key] = value
    return {"enums": merged}


def compile_targets(dbs, by_arch, size_keys):
    """Compile with the native DB before sharing emitted code by content."""
    cond_meta, size_meta = [], []
    helper_defs = {}
    tables = {}
    max_slots = 0
    for arch, db in dbs.items():
        aliases = {}
        for name, table in db["tables"].items():
            # Distinct targets may name unrelated lookup tables identically.
            # A helper gets a suffix only if the table contents differ.
            key = (name, json.dumps(table["rows"], sort_keys=True))
            tables.setdefault(key, name + target_suffix(arch))
            aliases[name] = tables[key]
        meta, helpers, count = compile_variant_conds(db, by_arch[arch], aliases)
        cond_meta.extend(meta)
        for helper in helpers:
            helper_defs[helper] = None
        max_slots = max(max_slots, count)
        size_meta.extend(compile_variant_sizes(db, by_arch[arch], size_keys))
    return cond_meta, list(helper_defs), max_slots, size_meta


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=REPO / "sm120.json", help="SM120 database")
    ap.add_argument("--sm100-db", default=REPO / "sm100.json")
    ap.add_argument("--sm90-db", default=REPO / "sm90.json")
    ap.add_argument("--shapes", action="store_true",
                    help="also emit typed shapes and operand-role manifest")
    ap.add_argument("--output-dir", type=Path, default=REPO / "semu" / "generated")
    args = ap.parse_args()
    dbs, by_arch = build_databases({120: args.db, 100: args.sm100_db, 90: args.sm90_db})
    variants = [v for target in by_arch.values() for v in target]

    def ids(field):
        return stable_ids([[v[field] for v in target] for target in by_arch.values()])

    out_dir = args.output_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    mnemonics, mnemonic_id = ids("mnemonic")
    classes, class_id = ids("class")
    pipes, pipe_id = ids("pipe")
    size_keys, _ = stable_ids([collect_size_keys(t) for t in by_arch.values()])
    meta, helpers, max_slots, size_meta = compile_targets(dbs, by_arch, size_keys)
    emit_hpp(out_dir / "isa_data.hpp", mnemonics, classes, pipes,
             mnemonic_id, class_id, pipe_id, max_slots,
             size_keys)
    emit_cpp(out_dir / "isa_data.cpp", dbs, by_arch, variants,
             mnemonics, classes, pipes, mnemonic_id, class_id, pipe_id,
             meta, helpers, size_keys, size_meta)
    if args.shapes:
        db = merged_shape_enums(dbs)
        emit_shapes_hpp(out_dir / "isa_shapes.hpp", db, variants)
        emit_shapes_fill(out_dir / "isa_shapes_fill.hpp", db, variants)
        emit_manifest_hpp(out_dir / "isa_manifest.hpp", variants)

    for arch, target in by_arch.items():
        print(f"sm{arch}: {len(target)} variants, "
              f"{len({v['mnemonic'] for v in target})} mnemonics")
    print(f"wrote {len(variants)} variants to {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
