# UIMAD — Uniform Integer Multiply-Add

<!-- notes-status -->
**Status:** active  
**Evidence:** sm120-silicon  
**Tier confidence:** medium  
**Last verified:** 2026-08  
**Probe:** not recorded in this note  
**Open items:** none  
**Audit:** `tools/notes_audit.py` · basis: 'silicon-verified' attestation

## Conclusion

**Opcode mnemonic:** UIMAD  |  **Pipe:** `udp_pipe`  |  **INSTRUCTION_TYPE:** `INST_TYPE_COUPLED_MATH`

## Semantics

Uniform integer multiply-add (IMAD's uniform twin), **SIGNED (S32) by
default** on sm_120 (silicon-verified, `tests/asm_construct/test_uimad.py`):

```
UIMAD.LO   URd = (signed(URa) * signed(URb) + URc) & 0xFFFFFFFF     (0x12a4)
UIMAD.HI   URd = high32(signed64(URa) * signed64(URb)) + URc        (0x12a6)
             -- the addend is added to the HIGH word!
UIMAD.WIDE {URd,URd+1} = signed64(URa) * signed64(URb) + signed64(URc)  (0x12a5)
```

**Plain `UIMAD` (no modifier) is the LO variant** (`0x12a4`), the same convention as IMAD;
the HI form always prints with an explicit `.HI`.  Verified in both directions on 2026-10
([`tools/probes/uimad_spelling_probe.py`](../../../tools/probes/uimad_spelling_probe.py)):
the repo assembler encodes bare `UIMAD` and `UIMAD.LO` to the same word `0x…72a4`, and
cuobjdump/nvdisasm (CUDA 13.4, sm_120) print that word as bare `UIMAD` while `0x…72a6`
prints as `UIMAD.HI`.  The sm_120 ISA dump's FORMAT instead annotates the LO class with a
`("LO")` default modifier and the HI class with none, which reads as the opposite; the
disassembler's output is what a decoder must match.  Imm forms: `URb` imm (0x18a4/0x18a6)
and `URc` imm (0x14a4) verified.

Verified: LO/plain and HI over signed products (e.g. `0xFFFFFFFF * 2` → LO
`0xFFFFFFFE`, HI `0xFFFFFFFF`), HI addend-to-high-word, WIDE signed 64-bit
products (`0x12345678 * 0x9ABCDEF0` → `0xF8CC93D6242D2080`), imm forms.

## History / retracted hypotheses

> Claims below were **superseded, refuted, or never settled** by later work; they are kept
> for provenance. Do not cite them as current.

- **Corrected (2026-10): "plain `UIMAD` matches the HI variant".**  The claim came from the
  sm_120 dump's FORMAT defaults (the LO class carries a `("LO")` default string, HI carries
  none), not from a disassembly.  Both directions of the real toolchain contradict it: the
  assembler maps bare `UIMAD` → `0x12a4`, and cuobjdump/nvdisasm print `0x12a4` as bare
  `UIMAD` and `0x12a6` as `UIMAD.HI`.  `tests/asm_construct/test_uimad.py` already recorded
  the LO reading in its header, so the note was the odd one out.  Reproducer:
  [`tools/probes/uimad_spelling_probe.py`](../../../tools/probes/uimad_spelling_probe.py).


