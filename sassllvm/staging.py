"""Order async copies after potentially outstanding shared accesses."""
from __future__ import annotations


COPY_OPS = ("CP_ASYNC", "CP_ASYNC_Z")


def protected_copies(blocks) -> set[tuple[str, int]]:
    """Find the first copy after a shared access on any incoming path.

    A basic block can be visited once with a clean entry and once with a
    pending access. The latter state also propagates around loop backedges.
    A straight run of copies needs one guard. Inline SASS is opaque.
    """
    if not any(mi["op"] in COPY_OPS for b in blocks for mi in b["instructions"]):
        return set()
    result = set()
    by_id = {b["id"]: b for b in blocks}
    pending = [(b, False) for b in blocks]
    dirty = set()
    while pending:
        b, seen = pending.pop()
        for n, mi in enumerate(b["instructions"]):
            op = mi["op"]
            if op in COPY_OPS:
                if seen:
                    result.add((b["id"], n))
                seen = False
            elif (mi.get("address_space") == 3 or op == "INLINEASM"
                  or op.startswith(("LDS", "STS", "MATRIX_LOAD", "MATRIX_STORE"))):
                seen = True
        if seen:
            for succ in b["successors"]:
                if succ not in dirty:
                    pending.append((by_id[succ], True))
                    dirty.add(succ)
    return result


def displacement(imm, index):
    return f"{imm[index]:+#x}" if index < len(imm) and imm[index] else ""


def async_copy(op, imm, protect):
    size, bypass = imm[:2]
    shared, source = displacement(imm, 2), displacement(imm, 3)
    mode = ".BYPASS" if bypass else ""
    text = f"LDGSTS.E{mode}.{8*size}"
    if op == "CP_ASYNC_Z":
        text += f".ZFILL [$0{shared}], desc[$3][$1{source}], $2"
    else:
        text += f" [$0{shared}], desc[$2][$1{source}]"
    # The sm_120 contention probes in experiments/ldgsts_dummy_lds
    # observe WAR/WAW failures with only two false LDS requests, or with
    # three long stalls. Keep these three requests attached to the copy.
    return "@!PT LDS RZ, [RZ]; " * (3 if protect else 0) + text
