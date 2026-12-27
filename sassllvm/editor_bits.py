"""Bounded exact i32 equality for local SASS rewrites with bit operations.

A single reduced ordered binary decision diagram stores both computations.
Input bits have the same level on both sides. Two output bits agree on every
assignment iff their node IDs match. The budgets bound the cost of a request.
"""
from __future__ import annotations


class ProofLimit(ValueError):
    pass


_ZERO = (0,) * 32


class BitVectors:
    def __init__(self, inputs):
        # Interleave registers at a given bit index so addition carries can
        # share subgraphs. Levels strictly increase on every edge.
        self.variables = [(v, n) for n in reversed(range(32)) for v in sorted(set(inputs))]
        terminal = len(self.variables)
        self.nodes = [(terminal, 0, 0), (terminal, 1, 1)]
        self.unique = {}
        self.cache = {}
        self.words = {v: [0] * 32 for v in inputs}
        for level, (v, n) in enumerate(self.variables):
            self.words[v][n] = self._node(level, 0, 1)

    def _node(self, level, low, high):
        if low == high:
            return low
        key = level, low, high
        existing = self.unique.get(key)
        if existing is not None:
            return existing
        if len(self.unique) >= 16384:
            raise ProofLimit("decision diagram exceeds 16384 nodes")
        index = self.unique[key] = len(self.nodes)
        self.nodes.append(key)
        return index

    def _children(self, root, level):
        var, low, high = self.nodes[root]
        return (low, high) if level == var else (root, root)

    def _choose(self, condition, yes, no):
        # Shannon expansion of the conditional. This is the only Boolean
        # primitive needed to build truth tables, carries and selectors.
        if yes == no or condition == 1:
            return yes
        if condition == 0:
            return no
        if yes == 1 and no == 0:
            return condition
        key = condition, yes, no
        cached = self.cache.get(key)
        if cached is not None:
            return cached
        level = min(self.nodes[root][0] for root in key)
        c, y, n = (self._children(root, level) for root in key)
        low = self._choose(c[0], y[0], n[0])
        high = self._choose(c[1], y[1], n[1])
        if len(self.cache) >= 65536:
            raise ProofLimit("decision diagram exceeds 65536 conditionals")
        answer = self.cache[key] = self._node(level, low, high)
        return answer

    def _xor(self, a, b):
        if a == b:
            return 0
        return self._choose(a, self._choose(b, 0, 1), b)

    def _add(self, a, b, carry=0):
        result = []
        for x, y in zip(a, b, strict=True):
            propagate = self._xor(x, y)
            result.append(self._xor(propagate, carry))
            carry = self._choose(propagate, carry, x)
        return tuple(result)

    def _negate(self, a):
        return self._add(tuple(self._choose(x, 0, 1) for x in a), _ZERO, 1)

    def _mul(self, a, b):
        if all(x < 2 for x in a):
            a, b = b, a
        if any(x >= 2 for x in b):
            raise ProofLimit("mixed bit-operation proofs require a constant IMAD multiplier")
        if all(b):
            return self._negate(a)
        result = _ZERO
        for n, bit in enumerate(b):
            if bit:
                result = self._add(result, _ZERO[:n] + a[:32 - n])
        return result

    def _lut(self, a, b, c, table):
        outcomes = [(table >> i) & 1 for i in range(8)]

        def bit(x, y, z):
            def pair(i):
                return self._choose(z, outcomes[i + 1], outcomes[i])
            return self._choose(x, self._choose(y, pair(6), pair(4)),
                                self._choose(y, pair(2), pair(0)))

        return tuple(bit(*args) for args in zip(a, b, c, strict=True))

    def _operation(self, opcode, args, field):
        if opcode in ("MOV", "MOV32I"):
            return args[0]
        if opcode == "IADD":
            return self._add(*args)
        if opcode == "IADD3":
            return self._add(self._add(args[0], args[1]), args[2])
        if opcode == "IMAD":
            return self._add(self._mul(args[0], args[1]), args[2])
        if opcode == "LOP3.LUT":
            return self._lut(*args, field)
        if opcode == "BREV":
            return args[0][::-1]
        if opcode == "PRMT":
            # The selector's low nibble produces destination byte zero.
            # An index with bit 3 set replicates the selected byte's sign.
            source = args[0] + args[1]
            result = ()
            for i in range(4):
                sel = (field >> (4 * i)) & 15
                start = (sel & 7) * 8
                byte = source[start:start + 8]
                result += (byte[7],) * 8 if sel & 8 else byte
            return result
        if opcode.startswith("SHF."):
            # Little-endian bits of {Rc,Ra}. The parser admits only 32-bit
            # formats and immediate amounts. .HI reads the upper half.
            word = args[0] + args[1]
            count = field & 31 if ".W." in opcode else min(field, 32)
            if opcode.startswith("SHF.L."):
                shifted = _ZERO[:count] + word[:64 - count]
            else:
                pad = word[63] if ".S32" in opcode else 0
                shifted = word[count:] + (pad,) * count
            return shifted[32:] if opcode.endswith(".HI") else shifted[:32]
        raise ProofLimit(f"no bit semantics for {opcode}")

    def execute(self, ops, inputs):
        env = {"RZ": _ZERO}
        env.update({f"${i}": tuple(self.words[v]) for i, v in enumerate(inputs, 1)})

        def value(source):
            if isinstance(source, int):
                return tuple((source >> n) & 1 for n in range(32))
            if source.startswith("-"):
                return self._negate(env[source[1:]])
            return env[source]

        for op in ops:
            args = [value(source) for source in op.sources]
            env[op.dest] = self._operation(op.opcode, args, op.field)
        return env["$0"]

    def counterexample(self, before, after):
        # Follow one differing cofactor at each level. Unvisited inputs
        # may take any value. Zero keeps the resulting vector small.
        inputs = dict.fromkeys(self.words, 0)
        a, b = next((x, y) for x, y in zip(before, after, strict=True) if x != y)
        while a >= 2 or b >= 2:
            level = min(self.nodes[a][0], self.nodes[b][0])
            (lo, hi), (other_lo, other_hi) = self._children(a, level), self._children(b, level)
            if lo != other_lo:
                a, b = lo, other_lo
            else:
                v, n = self.variables[level]
                inputs[v] |= 1 << n
                a, b = hi, other_hi

        return {"inputs": inputs, "expected": self.evaluate(before, inputs), "actual": self.evaluate(after, inputs)}

    def evaluate(self, bits, inputs):
        """Evaluate one symbolic word at a concrete assignment."""
        def bit(root):
            while root >= 2:
                level, lo, hi = self.nodes[root]
                v, n = self.variables[level]
                root = hi if inputs[v] & (1 << n) else lo
            return root

        return sum(bit(root) << n for n, root in enumerate(bits))

    def bitwise(self, bits):
        """Does each output bit depend only on inputs at its own bit index?"""
        for index, root in enumerate(bits):
            pending, seen = [root], {0, 1}
            while pending:
                node = pending.pop()
                if node in seen:
                    continue
                level, lo, hi = self.nodes[node]
                if self.variables[level][1] != index:
                    return False
                seen.add(node)
                pending.extend([lo, hi])
        return True


def compare(reference, replacement, inputs):
    """Return a proof size and either no witness or an exact counterexample."""
    diagram = BitVectors(inputs)
    first = diagram.execute(reference, inputs)
    second = diagram.execute(replacement, inputs)
    witness = None if first == second else diagram.counterexample(first, second)
    return len(diagram.unique), witness
