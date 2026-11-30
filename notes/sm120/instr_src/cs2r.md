## Semantics

**Special-register read on the integer pipe:** `CS2R[.32] Rd, SRa` → `Rd = SRa`, the
fixed-latency counterpart of the decoupled `mio_pipe` `S2R`.  The instruction is
`INST_TYPE_COUPLED_MATH` with `VIRTUAL_QUEUE = None` and its write scoreboard pinned (`*7`), so
it neither claims nor needs one.

- **64-bit is the default**: `Rd:Rd+1 = SRa:SRa+1` (both even-aligned).  `.32` reads a single
  32-bit special register.
- `SRa` is an 8-bit index at [79:72]; `SRZ` = 255 is the zero constant, so `CS2R Rd, SRZ`
  materialises a zeroed 64-bit pair in one instruction.
- Idioms: `clock64()` → `CS2R Rd, SR_CLOCKLO`, `clock()` → `CS2R.32 Rd, SR_CLOCKLO`,
  `%globaltimer` → `CS2R Rd, SR_GLOBALTIMERLO`
  ([`sm90/instr/cs2r.md`](../../sm90/instr/cs2r.md) § Semantics (verified)).

The dumped sm_120 encoding is the same single CLASS `0x805` as sm_90, with a 1-bit `sz`/`ftz`
field at [80] (64 = 1 default, 32 = 0) and `IDEST_SIZE = 32 + ((sz==64)*32)` (this note's
*Properties* table).

## Measured behaviour

- **No CS2R latency or throughput measurement exists** on either host — its fixed-latency claim is
  spec-grounded, and the instruction's only evidence is the encoding, a decoder round-trip and a
  PTX-compile test ([`sm90/instr/cs2r.md`](../../sm90/instr/cs2r.md) § Latency).
- **H100 (GH100, sm_90)** — the fact that does apply: `CS2R` is assigned to `int_pipe`, so a
  `CS2R; burst; CS2R` window cannot measure ALU admission — it observes service drain, which is
  why the corrected depth probes timestamp a counted `BAR.SYNC` from another subcore instead
  ([`sm90/arch/h100_fixed_admission_depth.md`](../../sm90/arch/h100_fixed_admission_depth.md) § Corrected counted-barrier construction).
- **RTX 5090 (GB202, sm_120)** — on the GB202 part `CS2R SR_CLOCKLO` windows are the timing
  primitive for the fixed-pipe probes: the FP64 burst probe brackets predicated-off `@P6` bursts
  with `CS2R` reads ([`fp64_redirect_latency.md`](../fp64_redirect_latency.md) § Cross-check: LSU and XU admission on GB202 (same burst method)).
- **RTX 5090** — that use has a known limit: NCU replay perturbs the in-kernel `CS2R` spans, so
  all credit depths are taken from unprofiled runs and NCU is used only for counter classification
  ([`fixed_admission_depth.md`](../fixed_admission_depth.md) § NCU cross-check).
- **Not measured** on any host: the `CS2R Rd, SRZ` zeroing idiom (a synthetic round-trip only) and
  whether `.32` costs the same as the 64-bit form
  ([`sm90/instr/cs2r.md`](../../sm90/instr/cs2r.md) § Verified encodings (sm_90, CUDA 13.1)).
