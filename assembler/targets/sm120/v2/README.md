# sm120 SASS variant catalog v2

The sm120 assembler uses `generated/catalog.json` and `generated/profile.json`
for binding, encoding, physical effects, latency lookup and per-instruction ELF facts.
The generator and differential tests retain the original ISA and v1 descriptions as
reference inputs. Other architectures use their existing backends.

The first acceptance gaps and their second-round disposition are recorded in
[`GAPv1.md`](GAPv1.md) and [`GAPv2.md`](GAPv2.md).

## Layout

- `author/profile.json` is the maintained target vocabulary: physical files,
  expression operations, guards, event signatures, ELF fact kinds and caller
  inputs.
- `author/profile-fragments/*.json` add domain vocabulary without editing the
  common profile.  Each fragment is
  `{"schema_version":1,"target":"sm120","components":{...}}`.  Components are
  merged by definition key; equal definitions are idempotent and conflicting
  definitions fail generation.
- `author/pilot-overrides.json` contains the seven accepted pilot forms and
  their native/control-flow evidence.
- `author/families/*.json` contains disjoint family reviews.  They are merged
  in filename order.  A family or specific variant may use three patch forms:

  - `patch` recursively merges object fields;
  - `upsert`, `append` and `remove` address `effects`, `memory`, `events` and
    `metadata` elements by their stable `id`;
  - a bare object remains the legacy recursive object patch.

  There is no positional array merge.  Unknown array components, duplicate IDs
  and conflicting profile additions fail generation.
- `author/vectors/*.json` contains native regression vectors.  The file is
  `{"schema_version":1,"target":"sm120","vectors":[...]}`.  Each vector has a
  unique `id`, one scheduled `sass` line, exact `lo64`/`hi64`, optional
  expected `class`, optional `flow_kinds`/`event_kinds`, and `evidence` IDs.
  The checker re-assembles the source, binds it through v2, compares all 128
  bits, and validates the declared flow/event observations.
- `generated/profile.json` is the expanded profile, including all dump types,
  symbols, syntax patterns, class evidence and latency operations.
- `generated/catalog.json` is the expanded `schema_version: 2` catalog.
- `generated/scope.json` is the class/capability reconciliation report and the
  complete list of `unknown`/`requires_input` gaps.
- `generated/coverage.md` is the compact human-readable counterpart.

The raw `../isa.json.gz`, reviewed pilot rules, scheduling policy and sm120
dependency graph are mechanical inputs.  Facts that cannot be recovered from
the dump live in the author files.

## Reproduce

```sh
python3 tools/variant_catalog_v2.py
python3 tools/check_variant_catalog_v2.py
python3 tools/check_variant_catalog_v2.py --corpus
python3 tools/compile_variant_corpus.py --jobs 8 --output /tmp/sm120-v2-corpus
python3 tools/check_variant_catalog_v2.py --corpus /tmp/sm120-v2-corpus/*.cubin
python3 tests/asm_construct/test_variant_catalog_v2.py
python3 tools/variant_catalog_v2.py --show ffma__RIR_RIR
python3 tools/check_variant_catalog_v2.py \
  --bind 'LDG.E R0,desc[{UR4,UR5}][{R2,R3}+0x8];[2:7:{1}:4:0]'
```

Generation is deterministic: JSON keys are sorted and no timestamps are
embedded.  Running the generator twice produces byte-identical files.

## Validation

The checker independently:

- validates the catalog against
  `assembler/schema/variant-catalog-v2.schema.json`;
- resolves every slot, type, symbol, operation, guard, connector, event,
  metadata kind, input and evidence ID;
- verifies field slices, ordering, overlap and exact agreement with the raw
  dump fields;
- enumerates every legal `opex` tuple and rejects both missing legal tuples and
  extra illegal tuples;
- re-encodes the seven pilot native words through the v2 expressions and
  compares all 128 bits;
- validates author vectors and compares v2 physical reads/writes, partial
  writes, connector roles and ELF facts on every corpus instruction/function;
- optionally lifts native sm120 cubins, binds each instruction once, and
  compares every complete 128-bit word.

The malformed-record regressions in
`tests/asm_construct/test_variant_catalog_v2.py` prove the checker rejects an
invalid ID, an unresolved guard, a missing legal control tuple and an
incorrect field slice.

## Binding caller inputs

`--bind` selects the ordered operand groups from the catalog, including
descriptor and address groups. The binder shares the assembler's typed operand
primitives and raw class conditions. The corpus check also runs the original
assembler as an independent class/encoding reference.

```bash
python3 tools/check_variant_catalog_v2.py \
  --bind 'MOV R[UR5],R16;[7:7:{}:5:1]' \
  --inputs '{"dynamic_register_range":{"URd":[4,7]}}'
python3 tools/check_variant_catalog_v2.py \
  --bind 'UTMALDG.2D [UR8],[UR16];[7:3:{}:12:1]' \
  --inputs '{"tma_object":"map0","memory_alias":"A","memory_bytes":128}'
```

An indexed range gives the inclusive interval of possible GPR **base**
indices for each selector operand. The binder expands each interval by the
form's data width and checks the final word against R254. The caller must
establish that the runtime selector falls in the interval. Indexed writes
produce possible writes to the union. The selector itself is a UGPR read.
Omitted inputs appear in `missing_effect_inputs`.

Tensor operations accept a tensor-map identity, an alias group and the
transfer byte count. Non-tensor bulk copies accept the alias group and byte
count. The caller supplies object/alias facts from the kernel context.
`warp_wide_site` is an optional boolean for SHFL, VOTE, VOTEU and REDUX.
An omitted annotation leaves a symbolic guard and a missing metadata input.
For PHASECHK, `mbarrier_source` accepts `"state"`, `"parity"` or `"none"`
(the secondary recheck of a source operation). For a NOP it accepts `"none"`
or `{"pending_count_ur":7}`. The latter emits a pending-count metadata fact
whose PC is supplied at final layout.

`encoding.zero_width_slots` preserves dump slots with no encoded bits.
For `hadd2_F32i_` it contains `Sb`. Every entry in `encoding.fields` still
writes at least one bit.
