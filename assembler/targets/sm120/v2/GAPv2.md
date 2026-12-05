# sm_120 instruction description v2 gap closure

This report closes the semantic gaps recorded in [GAPv1.md](GAPv1.md) against
the regenerated catalog.  The source changes are in
[`tools/variant_catalog_v2.py`](../../../../tools/variant_catalog_v2.py), the
independent checker is
[`tools/check_variant_catalog_v2.py`](../../../../tools/check_variant_catalog_v2.py),
and the directed regressions are in
[`test_variant_catalog_v2.py`](../../../../tests/asm_construct/test_variant_catalog_v2.py).

## Second-round snapshot

| Gap | Status | Resolution and regression |
|---|---|---|
| G1 dynamic predicate mask | Closed | R2P/UR2UP register-mask forms now write the complete possible P0-P6/UP0-P6 set and retain the mask GPR/UGPR read. Immediate masks remain exact (`0x5` writes P0/P2). Regression covers both R2P and UR2UP runtime/immediate pairs. |
| G2 indirect CFG | Closed at bound-record level | Guarded indirect forms carry both `indirect` and possible `next` edges. `@P0 BRXU` binds two edges; unconditional BRXU binds only `indirect`. CFG obligation propagation remains a solver consumer concern. |
| G3a memory width | Closed | Memory byte width is derived from the bound size modifier, not destination width. LDG.U8/U16/default report 1/2/4 bytes while retaining a 32-bit destination write. |
| G3b memory order/scope | Closed | `order` reads the bound `sem` (or `order`) slot; `scope` reads `sco`. STRONG.GPU binds `(order=2, scope=4)`, WEAK binds `(1,0)`. |
| G3c local memory | Closed | LDL/STL classes are classified as local load/store, with bound address effects and size-derived byte width. |
| G4 issue spacing | Closed | `timing.issue_min` is now the integer `max(1, MIN_WAIT_NEEDED)` for every class. Schedule coverage is 1414/1414 known; observed values are 1, 2, 4, 5, 6, 8 and 11. Cross-instruction RAW/WAR/WAW remains in the connector latency tables. |
| Control/encoding negative tests | Closed | A claim edit that disagrees with the raw fixed/programmable field is rejected. A false v2 encoding condition rejects binding. Existing missing/extra control tuple regressions remain. |
| Independent v2 consumption | Partially closed | FFMA RIR is selected and bound from v2 ordered syntax patterns without choosing by opcode/class. Float-immediate conversion and encoding conditions are evaluated by v2/profile rules. Composite descriptor/address forms still use matcher-assisted binding and are explicitly reported as such. |
| Effects and implicit resources | Closed for directed samples | Unpredicated FFMA now binds a full write; predicated FFMA binds partial. RPC half, CGABARRIER and CONTROL resources have independent expected-resource assertions. |
| ELF direct comparison | Partially closed | All native functions are checked against direct ELF `EIATTR_REGCOUNT`; v2 GPR footprint must stay within the recorded budget. EXIT/warp-wide/mbarrier are still compared to the existing metadata collector, not yet directly parsed from every EIATTR payload. |

## Second-round regression

The final temporary corpus was compiled from repository CUDA probes with
`sm_120`, then checked instruction by instruction:

```text
181 cubins
577 functions
27,496 instructions
27,496 exact 128-bit encodings
27,496 effect comparisons
577 metadata-collector comparisons
577 REGCOUNT checks reported in round two (corrected below)
270 distinct classes
0 failures
```

The directed suite also checks:

- deterministic byte-for-byte regeneration;
- JSON Schema and all profile references;
- exhaustive legal control tuples and representative illegal tuples;
- seven pilot native words;
- R2P/UR2UP dynamic and immediate masks;
- conditional/unconditional indirect successors;
- U8/U16/32 memory widths;
- STRONG/GPU and WEAK/global ordering;
- LDL/STL local memory;
- full/partial FFMA writes;
- RPC and CGABARRIER physical resources;
- false encoding conditions;
- v2 syntax-only FFMA RIR selection;
- direct ELF register-budget comparison.

## Follow-up verification

* **Operand selection.** Descriptor/address groups and scalar groups now use
  the ordered v2 patterns. The regression disables legacy class dispatch while
  binding a descriptor load. Raw class predicates, enum definitions and the
  typed operand primitives are still shared.
* **ELF.** The old REGCOUNT comparison accepted an absent count. The reader
  now consumes inline and sized EIATTR records separately and resolves
  module-level REGCOUNT through the symbol index. Each function must have a
  budget covering the used GPRs. The checker compares EXIT offsets and the
  named-barrier count directly. A register-selected named barrier requires 16.
* **Warp-wide annotations.** Native VOTE word
  `000fe200038e0100:0000000000007806` occurs both with and without
  EIATTR_WARP_WIDE_INSTR_OFFSETS membership. The checker validates every
  annotated PC against its bound class and reports how often the default
  reproduces the complete list. Source-aware callers can supply
  `warp_wide_site`.
* **Mbarriers.** Native records are compared by PC, GPR, displacement and
  kind/UR flags. The checker counts source-dependent cases separately:
  state/parity PHASECHK, the guarded recheck following TRYWAIT/NANOSLEEP,
  and pending-count attached to NOP. A bare NOP does not encode its source
  operation or its address UR.
* **Caller inputs.** All 5 indexed-RF forms accept checked base ranges.
  The 20 tensor forms accept tensor-map identity, alias and transfer size.
  The 4 UBLKCP forms copy contiguous bytes and only need alias and size.
  Examples and range semantics are in [README.md](README.md#binding-caller-inputs).
* **Zero-width field.** `hadd2_F32i_.Sb` is represented and checked in
  `encoding.zero_width_slots`.

The follow-up corpus contains 181 sm120 cubins, 577 functions, 27,496
instructions and 270 distinct classes. All instruction words and effect
comparisons passed. All 577 functions passed the collector, native GPR
budget and direct ELF checks. The default warp-wide list matched exactly in
542 functions. The validator identified 9 source-dependent mbarrier cases.
The v1 catalog and bound-program regressions also passed.
