"""Condition-predicate evaluator for SASS encodings.

The sm120 ISA description attaches ``CONDITIONS`` blocks to each CLASS variant.
Each condition is ``<ERROR_TYPE> / <predicate> : "message"``: the predicate must
hold for the encoding to be legal; the named error fires when it is FALSE.

The predicate is a boolean expression over operand/modifier slot values.  See
``notes/sm90/arch/encoding_classification.md`` / ``AGENTS.md`` for the language:

    expr   := or
    or     := and ('||' and)*
    and    := cmp  ('&&' cmp)*
    impl   := or  ('->' or)?            # A->B == !A || B  (loosest)
    cmp    := add (('=='|'!='|'<='|'>='|'<'|'>') add)?
    add    := mul (('+'|'-') mul)*
    mul    := unary (('%'|'*'|'/') unary)*
    unary  := '!' unary | '-' unary | '(' expr ')' | atom
    atom   := slot | slot@attr | `Enum@Value | %param | $const | num
            | DEFINED TABLES_name(arg, ...)

Values are integers (booleans are 0/1).  ``DEFINED`` returns 1 if the argument
tuple appears as a row in the named table.

Unresolvable references are treated leniently (slot -> 0, unknown enum -> 0,
unknown table -> not defined) so an encoding is never falsely rejected just
because a field is absent from the slot_map.
"""

import operator
from functools import lru_cache
from typing import Any, Optional


@lru_cache(maxsize=4096)
def tokenize(predicate: str) -> list[tuple[str, str]]:
    tokens, _ = _tokenize_checked(predicate)
    return list(tokens)


@lru_cache(maxsize=4096)
def _tokenize_checked(predicate: str) -> tuple[tuple[tuple[str, str], ...], bool]:
    """Like tokenize(), but reports whether any character was unclassifiable
    (mirrors the C++ tokenizer's had_unknown_char_ flag)."""
    toks: list[tuple[str, str]] = []
    i, n = 0, len(predicate)
    had_unknown = False
    while i < n:
        c = predicate[i]
        if c.isspace():
            i += 1
            continue
        if c == "`":  # enum literal `Type@Value ; Value = "quoted" or bareword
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
                    j += 1  # closing quote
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
        had_unknown = True
        i += 1  # unknown char — skip
    return tuple(toks), had_unknown


class ConditionError(Exception):
    """Raised when a condition's encoding fails (message from the spec)."""

    def __init__(self, error_type: str, message: str, predicate: str = ""):
        self.error_type = error_type
        self.message = message
        self.predicate = predicate
        super().__init__(f"{error_type}: {message}")


class ConditionEvaluator:
    def __init__(self, db: dict, slot_map: dict[str, Any]):
        self.db = db
        self.slot_map = slot_map

    def _value(self, predicate, *, strict=False):
        # Only bare table-call syntax depends on which tables exist. The
        # compiled expression reads all slot and database values at evaluation.
        possible = _table_calls(predicate)
        tables = tuple(t for t in possible if t in self.db.get("tables", {})) if possible else ()
        evaluate, complete = _compile(predicate, tables)
        if strict and not complete:
            return None
        return evaluate(self)

    def evaluate(self, predicate: str) -> bool:
        """A parse or resolution failure does not reject an encoding."""
        try:
            return bool(self._value(predicate))
        except Exception:
            return True

    def evaluate_tristate(self, predicate: str) -> Optional[bool]:
        """Unknown characters, trailing tokens and evaluation errors yield None."""
        try:
            value = self._value(predicate, strict=True)
            return None if value is None else bool(value)
        except Exception:
            return None

    def check_variant(self, variant: dict) -> list[tuple[str, str]]:
        """Return [(error_type, message), ...] for every FALSE condition."""
        failures: list[tuple[str, str]] = []
        for c in variant.get("conditions", []):
            if not self.evaluate(c["predicate"]):
                failures.append((c["error"], c.get("message", "")))
        return failures

    def eval_int(self, predicate: str) -> Optional[int]:
        """Evaluate a pure-arithmetic expression (size predicates) to an int.

        Returns None on any parse/resolve failure (caller treats as "no
        constraint").  Used for validating explicit register-group width
        against the matched variant's IDEST_SIZE/ISRC_*_SIZE."""
        try:
            return self._value(predicate)
        except Exception:
            return None

    def _table(self, name, arguments, defined):
        args = [str(arg(self)) for arg in arguments]
        table = self.db.get("tables", {}).get(name)
        if table:
            for row in table.get("rows", []):
                if list(row.get("in", [])) == args:
                    if defined:
                        return 1
                    try:
                        return int(row["out"], 0)
                    except (ValueError, TypeError):
                        return 0
        return 0

    def _slot(self, name: str) -> int:
        val = self.slot_map.get(name)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return int(val)
        return 0

    def _slot_attr(self, slot: str, attr: str) -> int:
        # Predicate attr names map to slot_map flag suffixes (same as
        # SassEncoder._resolve_slot_attr).
        suffix = {"not": "not", "invert": "invert",
                  "negate": "negated", "absolute": "abs"}.get(attr, attr)
        val = self.slot_map.get(f"{slot}_{suffix}")
        return 1 if val else 0

    def _param(self, name: str) -> int:
        val = self.db.get("parameters", {}).get(name)
        if isinstance(val, bool):
            return 1 if val else 0
        if isinstance(val, (int, float)):
            return int(val)
        return 0

    def _const(self, name: str) -> int:
        val = self.db.get("constants", {}).get(name)
        if isinstance(val, bool):
            return 1 if val else 0
        if isinstance(val, (int, float)):
            return int(val)
        return 0

    def _enum(self, literal: str) -> int:
        """Resolve `Type@Value via db['enums'] (value may be quoted)."""
        if "@" not in literal:
            return 0
        etype, _, value = literal.partition("@")
        value = value.strip('"')
        enum_vals = self.db.get("enums", {}).get(etype, {})
        if value in enum_vals:
            return int(enum_vals[value])
        # AInteger-style aliases: '_64' vs '64'
        if value.startswith("_") and value[1:] in enum_vals:
            return int(enum_vals[value[1:]])
        if not value.startswith("_") and "_" + value in enum_vals:
            return int(enum_vals["_" + value])
        try:
            return int(value, 0)
        except ValueError:
            return 0


@lru_cache(maxsize=4096)
def _table_calls(predicate):
    tokens, _ = _tokenize_checked(predicate)
    return tuple(v for (kind, v), following in zip(tokens, tokens[1:])
                 if kind == "IDENT" and following == ("OP", "("))


@lru_cache(maxsize=4096)
def _compile(predicate, tables):
    tokens, unknown = _tokenize_checked(predicate)
    parser = _ExpressionParser(tokens, tables)
    expression = parser.impl()
    return expression, not unknown and parser.pos == len(tokens)


_OR = {"||": lambda a, b: int(bool(a or b))}
_AND = {"&&": lambda a, b: int(bool(a and b))}
_BITAND = {"&": operator.and_}
_COMPARE = {"==": operator.eq, "!=": operator.ne, "<=": operator.le,
            ">=": operator.ge, "<": operator.lt, ">": operator.gt}
_SHIFT = {"<<": operator.lshift, ">>": operator.rshift}
_ADD = {"+": operator.add, "-": operator.sub}
_MUL = {"*": operator.mul, "%": lambda a, b: a % b if b else 0,
        "/": lambda a, b: a // b if b else 0}


class _ExpressionParser:
    """Parse once into callables that take a ConditionEvaluator as their environment."""

    def __init__(self, tokens, tables):
        self.tokens = tokens
        self.tables = tables
        self.pos = 0

    def peek(self):
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def eat(self, op):
        if self.peek() == ("OP", op):
            self.pos += 1
            return True
        return False

    def impl(self):
        left = self.chain(self.and_expr, _OR)
        if self.eat("?"):
            yes = self.impl()
            if not self.eat(":"):
                raise ValueError("missing ':' in ternary predicate")
            no = self.impl()
            # The condition language evaluates both alternatives.
            def select(env):
                cond, a, b = left(env), yes(env), no(env)
                return a if cond else b
            return select
        if self.eat("->"):
            right = self.chain(self.and_expr, _OR)
            def implies(env):
                a, b = left(env), right(env)
                return int(not a or bool(b))
            return implies
        return left

    def chain(self, operand, operators):
        left = operand()
        tail = []
        while (token := self.peek()) and token[0] == "OP" and token[1] in operators:
            self.pos += 1
            tail.append((operators[token[1]], operand()))
        if not tail:
            return left
        if len(tail) == 1:
            fn, right = tail[0]
            return lambda env: fn(left(env), right(env))

        def fold(env):
            value = left(env)
            for fn, right in tail:
                value = fn(value, right(env))
            return value
        return fold

    def and_expr(self):
        return self.chain(self.bitand, _AND)

    def bitand(self):
        return self.chain(self.compare, _BITAND)

    def compare(self):
        left = self.shift()
        token = self.peek()
        if token and token[0] == "OP" and token[1] in _COMPARE:
            self.pos += 1
            op = _COMPARE[token[1]]
            right = self.shift()
            return lambda env: int(op(left(env), right(env)))
        return left

    def shift(self):
        return self.chain(self.add, _SHIFT)

    def add(self):
        return self.chain(self.mul, _ADD)

    def mul(self):
        return self.chain(self.unary, _MUL)

    def unary(self):
        if self.eat("!"):
            expr = self.unary()
            return lambda env: int(not expr(env))
        if self.eat("-"):
            expr = self.unary()
            return lambda env: -expr(env)
        if self.eat("("):
            expr = self.impl()
            self.eat(")")
            return expr
        return self.atom()

    def atom(self, argument=False):
        token = self.peek()
        if not token:
            return lambda env: 0
        self.pos += 1
        kind, name = token
        if kind == "IDENT":
            if not argument and name == "DEFINED":
                table = self.peek()
                self.pos += 1
                if not table or table[0] != "IDENT":
                    return lambda env: 0
                return self.table(table[1], True)
            if self.eat("@"):
                attr = self.peek()
                self.pos += 1
                suffix = attr[1] if attr else ""
                return lambda env: env._slot_attr(name, suffix)
            if not argument and name in self.tables and self.peek() == ("OP", "("):
                return self.table(name, False)
            return lambda env: env._slot(name)
        if kind == "PARAM":
            return lambda env: env._param(name)
        if kind == "CONST":
            return lambda env: env._const(name)
        if kind == "ENUM":
            return lambda env: env._enum(name)
        if kind == "NUM":
            try:
                number = int(name, 0)
            except ValueError:
                if argument:
                    raise
                number = 0
            return lambda env: number
        return lambda env: 0

    def table(self, name, defined):
        self.eat("(")
        args = [self.atom(argument=True)]
        while self.eat(","):
            args.append(self.atom(argument=True))
        self.eat(")")
        return lambda env: env._table(name, args, defined)
