## Semantics

**Per-vertex / barycentric attribute load:** `LDTRAM{mode} Rd, a[srcAttr][:URa + off]` reads one
triangle-vertex attribute out of triangle attribute storage (`ISRC_A_OPERAND_TYPE =
TRAM_ADDRESS`, 32-bit).  The single `mode` bit [72] picks the result width: `AB` writes a
64-bit even-aligned pair containing the **A and B** vertex values, `C` writes the 32-bit **C**
vertex value — the dump encodes this as `IDEST_SIZE = 32 + ((mode==AB))*32`, hence the
`MISALIGNED_REG_ERROR` condition on `Rd`.  The address is the immediate `a[...]` attribute
index plus an optional uniform base and a scaled 8-bit uniform index (`URa_offset SCALE 4` at
[71:64]); sm120 widens the base to an 8-bit `URa` at [31:24] where sm75 used a 6-bit
`cbu_state` field at [29:24].

Opcode `0x13ad`, `mio_pipe`, `$VQ_AGU`, `INST_TYPE_DECOUPLED_RD_WR_SCBD` (decoupled, so
consumers wait the write scoreboard).  `VALID_IN_SHADERS` is pixel-shader plus trap only and
the dump's condition is "Can only be used with PS".  This is *not* ordinary interpolation: each
vertex's attribute is delivered separately so the shader can combine them with explicit
barycentric weights ([`sm75/instr/ldtram.md`](../../sm75/instr/ldtram.md) § Graphics-observed
semantics).

## Measured behaviour

- **GB20x (sm_120)** — fragment shaders declaring `pervertexEXT in vec4 colors[3]` lower to
  interleaved `LDTRAM.AB R12, a[0x80]` / `LDTRAM.C R1, a[0x80]` pairs over the same attribute
  offsets: the `AB` form is the 64-bit pair holding the A and B vertex values and the `C` form
  the 32-bit C vertex value, matching triangle vertex storage rather than an interpolated
  result ([`sm75/instr/ldtram.md`](../../sm75/instr/ldtram.md) § Graphics-observed semantics).
- **Not measured** — no LDTRAM-specific latency, throughput or scoreboard-boundary number
  exists on any part; the graphics capture above is the only measured evidence, and no
  non-barycentric caller was found in the tested Vulkan paths
  ([`sm75/instr/ldtram.md`](../../sm75/instr/ldtram.md) § Open questions).
