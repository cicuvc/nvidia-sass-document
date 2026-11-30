## Semantics

**Predicate three-input logic — the `LOP3` of the predicate file.**  An 8-bit LUT produces
`Pu`; the 2-out classes add a second 8-bit LUT (`vimm8`) for `Pv`.  The three inputs are
predicates (`Pp`, `Pq`, `Pr`, each invertible with `!`) or, in the `1reg`/`2reg`/`3reg`
classes, register **sign bits** (`/sign_a`, `/sign_b`, `/sign_c` take bit 31).  The named-op
alternates use the `PLOP_OP_NOREG` table instead — `AND`=32768, `XOR`=38400, `SEL`=51712,
`OR`=65024 — in the 16-bit `lop` field at [76:72]+[66:64]+[23:16]; `1out`/`lut_*` have no `Pv`.

The dumped sm120 form has 18 CLASS over `0x81c` (0-register, 1 or 2 out), `0x21d`/`0x21e`/
`0x21f` (1/2/3 register sources) and `0x1c1d`/`0x1c1e`/`0x1c1f` (uniform-register source).
The sm_90 const-bank shapes are gone — the dropped encodings include `0xa1d`, `0xa1e`, `0xa1f`
and the `0x1a1f` RCxR form (see *sm_90 ↔ sm_120*).

## Measured behaviour

- **RTX 5090 (GB202, sm_120)** — the NCU leaf scan puts `PLOP3` on ALU Heavy
  ([`scalar_math_pipe_catalog.md`](../scalar_math_pipe_catalog.md) § ALU Heavy).
- **RTX 5090** — predicate-output timings: gap 2 into the ALU-Heavy `P2R` predicate-file
  read, 3 fine / 4 coarse into an ALU-Lite selector (`SEL ..., P0`), 7 fine / 12 coarse into
  an instruction guard or a CBU branch
  ([`aluheavy_latency.md`](../aluheavy_latency.md) § Predicate result matrix).
- **RTX 5090** — sustained dependency: a `PLOP3` → `PLOP3` recurrence (bit-exact `P0 <- !P0`)
  is silently wrong at nominal gap 1–3 and correct from gap 4 on, extrapolating to
  **4.03 clocks** at B=63/127 — the same as the ordinary fixed GPR recurrence.  The isolated
  `PLOP3 -> P2R` t+2 is an earlier phase-specific loopback, not this number
  ([`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) § Predicate
  持续 issue-to-use).
- **RTX 5090** — as a guard producer it splits by consumer: `PLOP3 -> @P0 IADD` (ALU Lite),
  `@P0 IADD3` (ALU Heavy), `@P0 FADD` (FMA Lite) and `@P0 HADD2` are first correct at nominal
  gap 5, while `@P0 IMAD` (FMA Heavy) and the source-less `@P0 MOV32I` need gap 12 — so
  "instruction guard = 12" holds only for the source-less / FMA-Heavy consumers
  ([`fixed_pipeline_issue_to_use_zh.md`](../fixed_pipeline_issue_to_use_zh.md) § Predicate
  持续 issue-to-use).
- **sm_90 (CUDA 13.1, `plop3_test.cu`)** — the 0-register 2-output LUT shape is what real code
  uses: `PLOP3.LUT P1, PT, P1, P2, PT, 0xa8, 0x0` encodes as `0x000000000000781c` /
  `0x000fda0000f25570` ([`sm90/instr/plop3.md`](../../sm90/instr/plop3.md) § Verified
  encodings).
- **Not measured**: the 1/2/3-register sign-bit classes and the `uniform` alternates — only
  the `0xa8` form was seen ([`sm90/instr/plop3.md`](../../sm90/instr/plop3.md) § Semantics).
