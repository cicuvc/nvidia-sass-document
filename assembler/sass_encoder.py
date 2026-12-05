from __future__ import annotations
from typing import Any

from .sass_matcher import MatchResult
from .sass_isa import RULES, compile_field, target_name

MASK64 = (1 << 64) - 1


class EncodeError(Exception):
    pass


from .operand import Sched

class SassEncoder:
    def __init__(self, db: dict):
        self.db = db
        self.tables = {name: {tuple(row['in']): row['out'] for row in t['rows']}
                       for name, t in db.get('tables', {}).items()}
        self.constant_unit = RULES['constant_offset_units'].get(target_name(db),
                                                               RULES['default_constant_offset_unit'])

    # ------------------------------------------------------------------
    @staticmethod
    def _apply_sched(sm: dict, sched: Sched) -> None:
        sm["usched_info"] = sched.usched_info
        # The 6th bracket element is a 3-bit field overloaded as
        # batch_t (classes without reusable sources) OR the reuse bitfield
        # {reuse_a=bit0, reuse_b=bit1, reuse_c=bit2} (classes with reusable
        # register sources).  In the reuse context batch_t is conceptually 0.
        has_reuse = any(k in sm for k in
                        ("reuse_src_a", "reuse_src_b", "reuse_src_c", "reuse_src_d"))
        if has_reuse:
            sm["batch_t"] = 0
            if "reuse_src_a" in sm:
                sm["reuse_src_a"] = (sched.batch_t >> 0) & 1
            if "reuse_src_b" in sm:
                sm["reuse_src_b"] = (sched.batch_t >> 1) & 1
            if "reuse_src_c" in sm:
                sm["reuse_src_c"] = (sched.batch_t >> 2) & 1
        else:
            sm["batch_t"] = sched.batch_t
        mask = 0
        for b in sched.req_bits:
            mask |= 1 << b
        sm["req_bit_set"] = mask
        sm["src_rel_sb"] = sched.rd_sb
        sm["dst_wr_sb"] = sched.wr_sb

    # ------------------------------------------------------------------
    def encode(self, result: MatchResult, sched: Sched | None = None) -> tuple[int, int]:
        if "record" in result.variant:
            from .catalog_v2 import CatalogEncoder
            return CatalogEncoder(self.db["profile"], self.db).encode(result, sched)
        lo = 0
        hi = 0
        variant = result.variant
        sm = dict(result.slot_map)  # copy

        # Override scheduling slots from the Sched object
        self._apply_sched(sm, sched or Sched.default())

        # Authoritative condition check with the real scheduling word applied.
        # The matcher deferred TABLES_opex legality to here.
        failures = self._check_conditions(variant, sm)
        if failures:
            err, msg = failures[0]
            raise EncodeError(
                f"{err}: {msg}" if msg else f"{err}"
            )

        for field in variant.get("encoding", []):
            try:
                value = self._resolve(field, sm, variant)
            except (KeyError, ValueError, TypeError) as exc:
                raise EncodeError(f"{variant['class']}.{field['name']}: {field['rhs']}: {exc}") from exc
            if value is None:
                raise EncodeError(
                    f"{variant['class']}: cannot resolve field {field['name']} "
                    f"(rhs={field['rhs']}, kind={field['rhs_kind']})"
                )
            lo, hi = self._set_bits(lo, hi, field["targets"], field["width"], value)

        return lo & MASK64, hi & MASK64

    # ------------------------------------------------------------------
    def _check_conditions(self, variant: dict, sm: dict) -> list[tuple[str, str]]:
        """Return [(error_type, message), ...] for every FALSE condition
        (all error types, including TABLES_opex legality)."""
        from .sass_cond import ConditionEvaluator
        return ConditionEvaluator(self.db, sm).check_variant(variant)

    # ------------------------------------------------------------------
    # Field resolution
    # ------------------------------------------------------------------
    def _resolve(self, field: dict, sm: dict, variant: dict) -> int | None:
        operation = field.get('operation')
        if operation is None:
            operation = compile_field(field, variant['opcode'], self.constant_unit)
        kind, *args = operation
        if kind == 'literal':
            return args[0]
        if kind == 'slot':
            return sm[args[0]] // args[1]
        if kind == 'default_slot':
            return sm.get(args[0], 0)
        if kind == 'scaled_product':
            slot, multiplier, divisor = args
            return sm[slot] * multiplier // divisor
        if kind == 'scaled_slot':
            slot, scale, mask = args
            return (sm[slot] // scale) & mask
        if kind == 'float':
            return self._eval_convert_float(*args, sm, field)
        if kind == 'table':
            table, *inputs = args
            values = []
            for arg in inputs:
                if '@' in arg:
                    slot, attr = arg.split('@')
                    values.append(str(sm.get(slot + '_' + RULES['attributes'][attr], 0)))
                else:
                    values.append(str(sm.get(arg, arg)))
            return int(self.tables[table][tuple(values)], 0)
        if kind == 'VarLatOperandEnc':
            return min(int(sm[args[0]]), 7)
        if kind == 'IDENTICAL':
            values = {sm[a] for a in args}
            if len(values) != 1:
                raise ValueError('operands must be identical')
            return values.pop()
        raise ValueError(f'unresolved encoding operation {operation}')

    def _eval_convert_float(self, slot_name: str, args: str,
                            sm: dict, field: dict | None = None) -> int:
        """Evaluate convertFloatType(modifier_check, fmt_true, fmt_false).

        Args: 'modifier_name == `ENUM_TYPE@VALUE, fmt_true, fmt_false'
        Returns 16-bit FP16 or BF16 value.
        """
        import struct

        # Packed f16x2/bf16x2 immediate pair (HFMA2/HADD2/... imm forms): the
        # matcher bound a raw 0fXXXXXXXX pattern to both half-slots — split
        # by field target (upper half at [63:48], lower at [47:32]) with no
        # float conversion.
        raw32 = sm.get(f"{slot_name}_raw32")
        if raw32 is not None and field is not None:
            hi_half = field["targets"][0][0] >= 48
            return ((raw32 >> 16) & 0xFFFF) if hi_half else (raw32 & 0xFFFF)

        val = sm[slot_name]
        if isinstance(val, float):
            f32 = val
        else:
            # Already a 32-bit integer representing the float bits
            f32 = struct.unpack(">f", struct.pack(">I", val & 0xFFFFFFFF))[0]

        from .sass_cond import ConditionEvaluator
        choices = [part.strip() for part in args.split(',')]
        evaluator = ConditionEvaluator(self.db, sm)
        fmt = choices[-1]
        for condition, candidate in zip(choices[:-1:2], choices[1:-1:2], strict=True):
            take = evaluator.eval_int(condition)
            if take is None:
                raise ValueError(f'cannot evaluate float format condition {condition}')
            if take:
                fmt = candidate
                break
        if fmt == 'F16Imm':
            return self._float_to_fp16(f32)
        if fmt == 'E8M7Imm':
            return self._float_to_bf16(f32)
        if fmt == 'F32Imm':
            return struct.unpack('>I', struct.pack('>f', f32))[0]
        if fmt == 'F64Imm' and field['width'] == 32:
            return struct.unpack('>II', struct.pack('>d', f32))[0]
        raise ValueError(f'unsupported numeric immediate format {fmt}')

    @staticmethod
    def _float_to_fp16(f: float) -> int:
        import struct
        try:
            return struct.unpack(">H", struct.pack(">e", f))[0]
        except struct.error:
            # Manual conversion if >e not available
            bits = struct.unpack(">I", struct.pack(">f", f))[0]
            sign = (bits >> 31) & 1
            exp = (bits >> 23) & 0xFF
            mant = bits & 0x7FFFFF
            if exp == 0xFF:
                return (sign << 15) | 0x7C00 | (1 if mant else 0)
            if exp == 0:
                return sign << 15
            new_exp = exp - 127 + 15
            if new_exp >= 31:
                return (sign << 15) | 0x7C00
            if new_exp <= 0:
                return sign << 15
            return (sign << 15) | (new_exp << 10) | (mant >> 13)

    @staticmethod
    def _float_to_bf16(f: float) -> int:
        import struct
        bits = struct.unpack(">I", struct.pack(">f", f))[0]
        return bits >> 16

    # ------------------------------------------------------------------
    # Bit setting
    # ------------------------------------------------------------------
    def _set_bits(self, lo: int, hi: int, targets: list[list[int]],
                  width: int, value: int) -> tuple[int, int]:
        """Set bits in lo/hi for the given target ranges.

        targets = [[hi1, lo1], [hi2, lo2], ...]
        The value is split across ranges MSB-first.
        """
        bits_remaining = width
        for hi_bit, lo_bit in targets:
            range_width = hi_bit - lo_bit + 1
            bits_remaining -= range_width
            if bits_remaining < 0:
                range_width += bits_remaining  # truncate
                bits_remaining = 0

            sub_val = (value >> bits_remaining) & ((1 << range_width) - 1)
            lo, hi = self._set_range(lo, hi, hi_bit, lo_bit, sub_val)

        return lo, hi

    def _set_range(self, lo: int, hi: int, hi_bit: int,
                   lo_bit: int, value: int) -> tuple[int, int]:
        width = hi_bit - lo_bit + 1
        masked = value & ((1 << width) - 1)

        # bits [63:0] = lo64, bits [127:64] = hi64
        if hi_bit < 64:
            lo = self._set_bits_64(lo, lo_bit, hi_bit, masked)
        elif lo_bit >= 64:
            hi = self._set_bits_64(hi, lo_bit - 64, hi_bit - 64, masked)
        else:
            lo_width = 64 - lo_bit
            lo_mask = masked & ((1 << lo_width) - 1)
            hi_mask = (masked >> lo_width) & ((1 << (hi_bit - 63)) - 1)
            lo = self._set_bits_64(lo, lo_bit, 63, lo_mask)
            hi = self._set_bits_64(hi, 0, hi_bit - 64, hi_mask)

        return lo, hi

    @staticmethod
    def _set_bits_64(word: int, lo: int, hi: int, value: int) -> int:
        width = hi - lo + 1
        mask = ((1 << width) - 1) << lo
        word = (word & ~mask) | ((value << lo) & mask)
        return word
