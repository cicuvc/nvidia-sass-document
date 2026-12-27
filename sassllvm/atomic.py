"""Lower LLVM atomic memory orders and typed sm_120 atomic operations."""
from __future__ import annotations


def strong(scope: str) -> str:
    return ".STRONG." + ("SM" if scope == "CTA" else scope)


def barrier(scope: str, order: str) -> str:
    mode = "SC" if order == "seq_cst" else "ALL"
    fence = f"MEMBAR.{mode}.{scope}"
    return fence if scope == "CTA" else fence + "; ERRBAR; CGAERRBAR"


def ordered(mi, text: str) -> str:
    """The strongest of the success and failure orders covers both CAS paths."""
    order = mi["ordering"]
    fence = barrier(mi["scope"], order)
    if order in ("release", "acq_rel", "seq_cst"):
        text = fence + "; " + text
    if order in ("acquire", "acq_rel", "seq_cst"):
        text += "; " + fence
    return text


def atomic(mi, ftz: bool) -> str:
    if mi["op"] == "MEMBAR":
        return barrier(mi["scope"], mi["ordering"])
    kind = mi["atomic_op"]
    wide = mi["bytes"] == 8
    shared = mi["address_space"] == 3
    name = {
        "G_ATOMIC_CMPXCHG": "CAS", "G_ATOMICRMW_XCHG": "EXCH",
        "G_ATOMICRMW_ADD": "ADD", "G_ATOMICRMW_FADD": "ADD",
        "G_ATOMICRMW_AND": "AND", "G_ATOMICRMW_OR": "OR", "G_ATOMICRMW_XOR": "XOR",
        "G_ATOMICRMW_MIN": "MIN", "G_ATOMICRMW_MAX": "MAX",
        "G_ATOMICRMW_UMIN": "MIN", "G_ATOMICRMW_UMAX": "MAX",
        "G_ATOMICRMW_UINC_WRAP": "INC", "G_ATOMICRMW_UDEC_WRAP": "DEC",
    }[kind]
    if kind == "G_ATOMICRMW_FADD":
        dtype = "F64.RN" if wide else "F32.FTZ.RN" if ftz else "F32.RN"
    else:
        sign = kind in ("G_ATOMICRMW_MIN", "G_ATOMICRMW_MAX")
        dtype = ("S" if sign else "U") + ("64" if wide else "32")
    args = "$2, $3" if name == "CAS" else "$2"
    if shared:
        addr = "${1:0}" if "_A64_" in mi["op"] else "$1"
        text = f"ATOMS.{name}.{dtype} $0, [{addr}], {args}"
    else:
        text = f"ATOMG.E.{name}.{dtype}{strong(mi['scope'])} PT, $0, [$1], {args}"
    return ordered(mi, text)
