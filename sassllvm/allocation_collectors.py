"""Track local changes to planned collector reuse as register banks change."""

from collections import Counter, defaultdict, deque


def _correction(row, colors, move):
    """Compare conditional and original hits under the same assignment."""
    fixed, updated = [0, 0], [0, 0]
    for word, hit, blockers in row:
        bank = move.get(word, colors.get(word, word)) & 1
        fixed[bank] += not hit
        if blockers:
            hit = all(move.get(v, colors.get(v, v)) & 1 != bank for v in blockers)
        updated[bank] += not hit
    old, new = max(fixed), max(updated)
    return new - old, max(0, new - 1) - max(0, old - 1)


class CollectorDemand:
    """Adjust the fixed-hit model for rows where parity can affect a hit."""

    def __init__(self, base):
        self.base = base
        self.terms = defaultdict(set)
        self.weights = Counter()

    def _add(self, owner, reads, blockers):
        # One row per distinct physical word set. Even words with
        # unconditional misses matter for the larger of the two counts.
        row = tuple((owner.get(n, n), n in reads.reused, blockers.get(n, ()))
                    for n in reads.even + reads.odd)
        for word, _, others in row:
            for v in (word, *others):
                if isinstance(v, str):
                    self.terms[v].add(row)
        self.weights[row] += 1

    def delta(self, colors, flips):
        cold, hot, _ = self.base.delta(colors, flips)
        if cold > 0:
            return cold, hot, 0
        # With fixed hits, hot conflicts change by the same amount as
        # cycles. The first or last uncached read can break this equality.
        conflicts = hot
        affected = set()
        for v in flips:
            affected.update(self.terms.get(v, ()))
        for row in affected:
            h0, c0 = _correction(row, colors, {})
            h1, c1 = _correction(row, colors, flips)
            hot += (h1 - h0) * self.weights[row]
            conflicts += (c1 - c0) * self.weights[row]
        # A positive value vetoes the change. A tie keeps the old layout.
        return cold, hot if conflicts <= 0 else conflicts, 0

    def scan(self, machine, ids, owners, initial):
        """Index up to eight recent scalar main-collector reads per slot.

        This bounded model only proposes colors. The assembler verifies
        all source groups, annotations and control restrictions afterwards.
        """
        from assembler.reuse_planner import _boundary

        for block in machine.blocks:
            recent = defaultdict(lambda: deque(maxlen=8))
            writes = {}
            for pc in block.instructions:
                inst = machine.instructions[pc]
                if _boundary(inst):
                    recent.clear()
                    continue
                if inst.description["timing"]["instruction_type"] == "INST_TYPE_COUPLED_MATH":
                    self._read(machine, inst, owners[ids[pc]], initial.instructions[pc],
                               recent, writes)
                for file, n in inst.writes:
                    if file == "GPR":
                        writes[n] = pc

    def _read(self, machine, inst, owner, reads, recent, writes):
        blockers = {}
        for slot in ("Ra", "Rb", "Rc"):
            words = [n for (file, n), roles in inst.data_reads.items()
                     if file == "GPR" and n != 255 and slot in roles]
            if not words:
                continue
            history = recent[slot]
            if len(words) != 1:
                history.clear()  # wide operands replace both banks
                continue
            n, = words
            token = owner.get(n, n)
            if len(history) >= 2 and history[-1][0] != token:
                # Keep the ordinary A-B-A preference for the first pass.
                if history[-2][0] == token:
                    self.base.add((token, history[-1][0]), 2)
                # A broadcast would need a hit on every accessing slot.
                if len(inst.data_reads["GPR", n]) == 1:
                    gap = _intervening(machine, history, n, token, slot,
                                       writes.get(n, -1), n in reads.reused)
                    if gap:
                        blockers[n] = gap
            history.append((token, n, inst.id))
        if blockers:
            self._add(owner, reads, blockers)


def _intervening(machine, history, n, token, slot, last_write, hit):
    """A retained word survives only opposite-bank reads of this slot."""
    others = []
    same_bank = False
    for v, reg, producer in reversed(history):
        if producer <= last_write:
            break
        if reg == n:
            # A miss despite opposite banks has some other cause.
            if v == token and (same_bank or hit):
                if slot in dict(machine.instructions[producer].opex_reuse_slots):
                    return tuple(others)
            break
        others.append(v)
        same_bank |= (reg & 1) == (n & 1)
    return ()
