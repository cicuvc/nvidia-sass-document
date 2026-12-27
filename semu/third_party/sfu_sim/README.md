# MUFU coefficients and validation

The coefficient data and the arithmetic used in
[the integer evaluator](../../src/fp/mufu.cpp) are adapted under the
[MIT license](LICENSE) from [SFU-Sim 0.1.0, SFU-Sim contributors](https://github.com/hzX40000000/SFU-Sim/tree/42926e7c95e210e21b2a5a624368d60b24cbabfa).
See also Haozhi Xie and Tao Su, [SFU-Sim, arXiv 2611.13879](https://arxiv.org/abs/2611.13879).
The upstream library models bare MUFU instructions. Its separate PTX
wrappers include extra instructions which semu executes from the cubin.

Normal builds need only [coefficients.hpp](coefficients.hpp). The portable
C++ implementation handles range reduction, the partially truncated
multiplier, piecewise quadratic evaluation, normalization, special cases
and narrow outputs. Each segment stores its constant, linear and quadratic
coefficients together. No prebuilt library runs at build time or at runtime.

## Reproducing the reference comparison

For the optional Linux x86-64 comparison, set `SFU` to a local checkout of
the linked revision. Run from the root of this repository. The importer
checks the published archive digest, then uses GNU ar and objcopy to read
the coefficient section. Omit `--check` only to regenerate the header.
The standalone test links the upstream archive and runs on the CPU.

```sh
python3 semu/tools/import_sfu_tables.py --check "$SFU/lib/libmufu_model.a"
c++ -std=c++20 -O3 -ffp-contract=off -frounding-math -pthread \
  -Isemu/include -I"$SFU/include" semu/tests/sfu_differential.cpp \
  semu/src/fp/mufu.cpp semu/src/fp/fp.cpp "$SFU/lib/libmufu_model.a" \
  -o /tmp/semu-sfu-differential
/tmp/semu-sfu-differential
/tmp/semu-sfu-differential --full 4
```

The short run samples 2²⁰ words per 32-bit function and checks every
encoding of the four supported 16-bit functions. The full run above gave
zero differences across 42,949,935,104 comparisons. This verifies software
equivalence for the reference interface.

| Format | Functions | Encodings per function |
|---|---|---:|
| F32 | COS, SIN, EX2, LG2, RCP, RSQ, SQRT, TANH | 2³² |
| F64 high word | RCP64H, RSQ64H | 2³² |
| F16 and BF16 | EX2 and TANH in each format | 2¹⁶ |

## Native evidence

[The probe](../../tests/probe_sfu.py) used one 320-thread CTA each on
RTX 5090 and H100. Both produced the same [8,320 raw outputs](../../tests/data/mufu_gb202.txt).
They cover the ten 32-bit word operations and eight operations in each
narrow format. The six additional narrow operations per format use the
same wide evaluator followed by truncation and exponent handling. They
have sample coverage only. SM100 shares this model and has offline checks.

The default `sfu` test runs those samples on all three decoders. Reproduce
the complete offline cubin path with the following commands.

```sh
for arch in 90 100 120; do
  python3 semu/tests/probe_sfu.py --arch "$arch" --cli semu/build-rel/cli/semu \
    | diff -u semu/tests/data/mufu_gb202.txt -
done
```

Optional native capture on a local SM120 uses `python3 semu/tests/probe_sfu.py --measure`.
The short H100 check is opt-in and requires access to Modal. It sends the
assembled test cubin and a guarded buffer to one H100 and replays the
returned image locally in all three modes.

```sh
python3 -m modal run semu/tests/h100_smoke.py::main --sfu \
  --out /tmp/new-semu-h100-sfu --cli semu/build-rel/cli/semu
```
