## Semantics

**Uniform integer multiply-add** — `IMAD`'s uniform twin, with signed (`S32`) sources:
`UIMAD.LO` (`0x12a4`) gives `(a*b + c) & 0xFFFFFFFF`; `UIMAD.HI` (`0x12a6`) puts the addend in
the high word, `high32(signed64(a)*signed64(b)) + c`; `UIMAD.WIDE` (`0x12a5`) writes the UR
pair `{URd,URd+1} = signed64(a)*signed64(b) + signed64(c)`.  The sm120 dump carries 14
CLASSes: the three widths, their immediate-source variants (middle source or addend), and
`.X` overlays that consume carry predicates (`UPp`) and invert the addend instead of negating
it.  Fields: `fmt` [73] (S32), addend negate [75].

The bare `UIMAD` spelling is the LO variant (`0x12a4`): the assembler encodes bare and
`.LO` to the same word, and cuobjdump/nvdisasm print `0x12a4` without a suffix while
`0x12a6` always prints `.HI` — verified with the sm_120 toolchain
([`sm90/instr/uimad.md`](../../sm90/instr/uimad.md) § Semantics, § History,
[`uimad_spelling_probe.py`](../../../tools/probes/uimad_spelling_probe.py)).  The sm_120
dump's FORMAT defaults suggest the opposite (a `("LO")` default on the LO class, none on
HI), so a decoder must follow the disassembler, not that annotation.

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — LO/HI/WIDE signed behaviour verified: `0xFFFFFFFF * 2` gives
  LO `0xFFFFFFFE` and HI `0xFFFFFFFF`; HI adds to the high word; WIDE computes
  `0x12345678 * 0x9ABCDEF0` as `0xF8CC93D6242D2080`; the immediate forms work
  ([`sm90/instr/uimad.md`](../../sm90/instr/uimad.md) § Semantics,
  [`test_uimad.py`](../../../tests/asm_construct/test_uimad.py)).
- **RTX 5090 (GB202)** — `UIMAD.LO` and `UIMAD.WIDE` each sustain 0.975 inst/clock, and
  `UIMAD.WIDE` keeps that slope although its result is a two-word pair
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Fixed scalar UDP throughput).
- **RTX 5090 (GB202)** — `UIMAD.WIDE` is the four-source row control: `UR8`-`UR11` are
  collected at one instruction per clock, whereas `UR8, UR13, UR18, UR19` occupy three rows
  and take approximately three clocks per instruction
  ([`udp_urf_topology.md`](../udp_urf_topology.md) § Uniform RF is organized as 20 rows of
  four 32-bit words).
