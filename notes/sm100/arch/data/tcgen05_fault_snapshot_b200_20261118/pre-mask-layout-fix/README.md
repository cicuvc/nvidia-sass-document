# Invalidated pre-mask/layout boundary control

These records were captured on 2026-11-18 before the fault-snapshot generator
was aligned with the previously validated M128N8 mask probe.

- The B operand base was `0x2400` instead of the validated layout's `0x1800`.
- `UTCHMMA` received `URZ` as its disable-output-lane register instead of an
  explicit zero `UR28`--`UR31` vector.
- The intended `valid` numeric control produced `0x41000000` (FP32 `8.0`) in
  rows 0--31 and left rows 32--127 at the `0x40000000` (`2.0`) sentinel.
- All 27 boundary-mode samples completed without a CUDA error and produced one
  identical 128x16 snapshot, but the failed numerical baseline makes those
  observations unsuitable for conclusions about shared-memory fault behavior.

The records are retained for provenance. The corrected control uses B base
`0x1800` and explicit `UR28`--`UR31` zero masks, and must establish `16.0` in
all 128 output rows before boundary results are accepted.
