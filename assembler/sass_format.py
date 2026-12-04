"""Compile the dump FORMAT grammar to ordered operand groups at import time."""
import re

SCHED_TYPES = {"REQ", "BITSET", "WR", "RD", "USCHED_INFO", "BATCH_T", "PM_PRED", "REUSE", "PREDICATE"}
# Scheduling slots whose type is too generic (UImm) to filter by type alone
SCHED_SLOT_NAMES = {"src_rel_sb", "dst_wr_sb", "req_bit_set", "req", "wr", "rd",
                    "pm_pred", "batch_t", "usched_info",
                    "reuse_src_a", "reuse_src_b", "reuse_src_c", "reuse_src_d"}
COMPOSITE_TYPES = {"C", "CX", "DESC", "GMMA", "TMA", "UMMAA", "UMMAB",
                   "UMMA", "RF", "TMEMA", "TMEMB", "TMEMC", "TMEME"}


class FormatCompiler:
    @staticmethod
    def _strip_scheduling(raw: str) -> str:
        result = []
        depth = 0
        i = 0
        while i < len(raw):
            if raw[i] == "$" and i + 1 < len(raw) and raw[i + 1] == "(":
                depth += 1
                i += 2
                continue
            if raw[i] == ")" and i + 1 < len(raw) and raw[i + 1] == "$":
                if depth > 0:
                    depth -= 1
                    i += 2
                    continue
                i += 1
                continue
            if depth == 0:
                result.append(raw[i])
            i += 1
        return "".join(result)

    @staticmethod
    def _find_top_level_commas(s: str) -> list[int]:
        positions = []
        depth_bracket = 0
        depth_paren = 0
        depth_brace = 0
        for i, ch in enumerate(s):
            if ch == "[":
                depth_bracket += 1
            elif ch == "]":
                depth_bracket -= 1
            elif ch == "(":
                depth_paren += 1
            elif ch == ")":
                depth_paren -= 1
            elif ch == "{":
                depth_brace += 1
            elif ch == "}":
                depth_brace -= 1
            elif ch == "," and depth_bracket == 0 and depth_paren == 0 and depth_brace == 0:
                positions.append(i)
        return positions

    def _make_operand_groups(self, slots: list[dict], raw_fmt: str = "") -> list[list[dict]]:
        """Group operand slots by top-level comma boundaries in the FORMAT.

        Slots that belong to a DESC/C composite bracket are merged.
        A trailing `FORMAT_ALIAS x = FN(...)` section (e.g. IMAD's
        GetPseudoOpRIR) is disassembler metadata, not an operand — it must
        not contribute a group.
        """
        if "FORMAT_ALIAS" in raw_fmt:
            raw_fmt = raw_fmt.split("FORMAT_ALIAS", 1)[0]
        def is_pg(s):
            return (s["name"] == "Pg" and s["type"] == "Predicate") or \
                   (s["name"] == "UPg" and s["type"] == "UniformPredicate")

        # Collect all non-Pg, non-scheduling slots
        all_candidates = [
            s for s in slots
            if not is_pg(s)
            and (s["type"] not in SCHED_TYPES
                 or (s["type"] == "BITSET" and s["name"] not in SCHED_SLOT_NAMES))
            and s["name"] not in SCHED_SLOT_NAMES
        ]
        if not all_candidates:
            return []

        # Find the first non-modifier slot — everything before it is
        # instruction-level modifiers (skip). Everything from it onward
        # is operand slots (including sub-operand modifiers like ONLY64).
        # If ALL candidates are modifiers, treat them all as instruction-level.
        first_op = None
        for idx, s in enumerate(all_candidates):
            if not s["modifier"] or s["type"] in COMPOSITE_TYPES:
                first_op = idx
                break
        if first_op is None:
            return []  # all modifiers → no operand groups
        # Include everything from first_op onward, but filter out modifier slots
        # unless they belong to a composite group (C, DESC).
        raw_candidates = all_candidates[first_op:]
        operand_slots = []
        in_composite = False
        for s in raw_candidates:
            if s["type"] in COMPOSITE_TYPES:
                in_composite = True
                operand_slots.append(s)
            elif in_composite:
                operand_slots.append(s)  # everything inside composite group
            elif not s["modifier"]:
                operand_slots.append(s)
            elif s["type"] in ("ONLY64", "U32ONLY"):
                # address-width pin inside a plain address bracket — keep it
                # with the operand group so matching can reject width
                # mismatches (ATOMG [R2.64] must not take the U32ONLY class)
                operand_slots.append(s)
            # else: modifier outside composite → skip

        cleaned = ""
        if raw_fmt:
            cleaned = self._strip_scheduling(raw_fmt)
            comma_positions = self._find_top_level_commas(cleaned)
        else:
            comma_positions = []

        if not comma_positions:
            depths = self._slot_bracket_depths(raw_fmt)
            groups: list[list[dict]] = []
            for s in operand_slots:
                if s["type"] in COMPOSITE_TYPES:
                    groups.append([s])
                elif groups and (groups[-1][0]["type"] in COMPOSITE_TYPES
                                 or (depths.get(groups[-1][0]["name"], 0) > 0
                                     and depths.get(groups[-1][0]["name"], 0)
                                     == depths.get(s["name"], 0))):
                    groups[-1].append(s)
                else:
                    groups.append([s])
            return groups

        segments = self._split_into_segments(cleaned, comma_positions)
        group_slot_names = self._assign_slots_to_segments(segments, slots)
        depths = self._slot_bracket_depths(raw_fmt)

        groups = []
        for names in group_slot_names:
            grp = [s for s in operand_slots if s["name"] in names]
            merged = []
            for s in grp:
                if s["type"] in COMPOSITE_TYPES:
                    merged.append([s])
                elif merged and (merged[-1][0]["type"] in COMPOSITE_TYPES
                                 or (depths.get(merged[-1][0]["name"], 0) > 0
                                     and depths.get(merged[-1][0]["name"], 0)
                                     == depths.get(s["name"], 0))):
                    merged[-1].append(s)
                else:
                    merged.append([s])
            groups.extend(merged)

        return groups

    def _slot_bracket_depths(self, raw_fmt: str) -> dict[str, int]:
        """Slot name -> bracket nesting depth in the FORMAT (0 = not inside
        any [...]; >=1 = inside a bracket).  Used to merge LDS/STS address
        slots [Ra + Ra_offset] into one operand group."""
        depths: dict[str, int] = {}
        depth = 0
        for m in re.finditer(r":([A-Za-z_][A-Za-z0-9_]*)", raw_fmt or ""):
            d = 0
            for ch in raw_fmt[:m.start()]:
                if ch == "[":
                    d += 1
                elif ch == "]":
                    d -= 1
            depths[m.group(1)] = max(d, 0)
        return depths

    def _split_into_segments(self, cleaned: str, commas: list[int]) -> list[str]:
        """Split cleaned format string at comma positions into segments."""
        segments = []
        start = 0
        for cp in commas:
            segments.append(cleaned[start:cp])
            start = cp + 1
        segments.append(cleaned[start:])
        return segments

    def _assign_slots_to_segments(self, segments: list[str], slots: list[dict]) -> list[list[str]]:
        """Assign each slot name to the segment containing it."""
        # Find slot name positions in segments
        result: list[list[str]] = [[] for _ in segments]
        for s in slots:
            name = s["name"]
            for idx, seg in enumerate(segments):
                if ":" + name in seg or "(" + name + ")" in seg:
                    result[idx].append(name)
                    break
            else:
                # fallback: find colon+name anywhere in full string
                full = "".join(segments)
                pos = full.find(":" + name)
                if pos >= 0:
                    # Count commas before position
                    c = sum(1 for cp in self._find_top_level_commas(full) if cp < pos)
                    if c < len(result):
                        result[c].append(name)
        return result
