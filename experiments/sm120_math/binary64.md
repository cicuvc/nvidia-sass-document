# Binary64 division and square root on sm_120

[The lowering pass](../../llvm-sass/Double.cpp) uses a high-word
estimate and full-precision fused operations. The argument is normalized
first. This keeps all intermediate residuals in the normal binary64
range and makes it possible to test the entire seed domain on a device.
For a subnormal input the leading-zero count of its fraction determines
how far to shift it left. The unbiased exponent is adjusted by the same
amount. Signs, zeros, infinities and NaNs are handled separately.

## Seed check

```sh
python3 experiments/sm120_math/check_seeds.py
python3 experiments/sm120_math/check_bounds.py
python3 experiments/sm120_math/check_fp64.py --schedule default
python3 experiments/sm120_math/check_fp64.py --schedule tuned
PYTHONPATH=.:tests/sassllvm SASSLLVM_GPU=1 python3 -m unittest test_double_rounding test_refine
```

The seed instruction sees only the high word. For each possible high
word, the check uses integer products at both endpoints of the low-word
interval. On the RTX 5090, across 1,048,576 reciprocal intervals in
`[1,2)` the bound on `|1 - y*r|` was below 1.0e-6. Across 2,097,152
reciprocal square root intervals in `[1,4)`, the bound on
`|1 - x*r*r|` was below 1.86e-6. Both are smaller than `2^-18`.
These bounds are device measurements. Recheck them for other hardware.

## Grid and final rounding

Let `h = 2^-52`. Both normalized answers lie in `[1,2)`.
[The rational bound calculation](check_bounds.py) propagates the seed
error and each operation's rounding error. From these premises, the
maximum candidate error before the last correction is bounded by
0.500001908 units of `h` for division and 0.500006438 for square root.
Every nonzero intermediate used in this estimate stays normal.
The two corrected candidates are therefore always within one step
of the exact normalized value.

For division, refine the reciprocal with the residual `1 - y*r` and
use the new reciprocal to correct the quotient with `x - y*q`. Each
residual is a single DFMA. The reciprocal error is squared up to
rounding. The quotient correction multiplies the initial quotient error
by that small reciprocal error before rounding.

At full precision the normalized quotient cannot be a midpoint.
After reducing its ratio of significands, the denominator cannot
contain a factor of `2^53`. The new residual `x - y*q` is a multiple
of `h*h` and exactly representable near the threshold `h*y/2`. Move
one step toward the true quotient if the residual magnitude exceeds
that threshold.

When the final scaling loses `k` bits to underflow, the output grid
spacing in normalized units is `h * 2^k`. The grid midpoints are odd
multiples of `h * 2^(k-1)`. If `k = 1` they are all odd in units of
`h`. If `k > 1` they are all even. A candidate of the other parity
cannot be a midpoint. Since the candidate error is strictly less than
one step it is then on the correct side of every midpoint.

For a candidate with matching parity, take one step toward the exact
answer if the residual is nonzero. If the candidate is a midpoint this
puts it on the correct side. Otherwise it was at least two steps from
every midpoint and moving by one step cannot change the rounded result.
An exact tie stays put and the final multiplication rounds it to even.
The implementation uses zero and infinity as the comparison thresholds
to enable or disable the step. It scales the candidate down by `2^54`
via its exponent and compensates in the multiplier's exponent so that
the multiplier remains normal through the last nonzero output. Deeper
underflow safely clamps to zero.

For square root, refine the initial root and half-reciprocal together.
The first root update has relative error of order the squared seed
bound. With a similarly accurate half-reciprocal, the second update
again squares the error up to rounding. Recompute `r = x - q*q` using
DFMA. The two squared midpoints differ from `q*q` by
`+/-q*h + h*h/4`. Both `r` and `q*h` are multiples of `h*h` near
the threshold. Step upward for `r > q*h` and downward for
`r <= -q*h`. In particular, the last input below 4 correctly rounds
below 2. A nonzero finite square root is always normal, so restoring
its exponent requires only an integer addition to its high word.

The comparison itself can use integer instructions. The threshold is
nonnegative with a clear sign bit, including the cases of zero and
positive infinity. For
positive residuals a signed comparison against this bit pattern detects
an upward step. For negative residuals an unsigned comparison against
the sign-flipped threshold detects a downward step, with equality
included only for square root. Neither comparison accepts a signed zero.
In both algorithms an adjacent positive candidate differs by exactly
one encoding unit.

The host comparison sweeps exponent pairs, low exponents, powers of
two and random bit patterns. It accepts any quiet NaN when the host
expects NaN. The [midpoint tests](../../tests/sassllvm/test_double_rounding.py)
use integer division and integer square root as independent oracles.
The host comparison is sampled, while the high-word seed check is exhaustive.
