# Binary64 division and square root on sm_120

[The lowering pass](../../llvm-sass/Double.cpp) uses a high-word
estimate and full-precision fused operations. The argument is normalized
first. This keeps all intermediate residuals in the normal binary64
range and makes it possible to test the entire seed domain on a device.
Finite subnormal operands are multiplied by an exact power of two,
`2^54`. Signs, zeros, infinities and NaNs are handled separately.

## Seed check

```sh
python3 experiments/sm120_math/check_seeds.py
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

Let `h = 2^-52`. Both normalized answers lie in `[1,2)`. If the
quotient is subnormal after rescaling, its spacing in normalized units
is `s = h * 2^k`, where `k` is the number of lost bits, clamped at 54.
Otherwise `k = 0`.

For division, refine the reciprocal with the residual `1 - y*r` and
use the new reciprocal to correct the quotient with `x - y*q`. Each
residual is a single DFMA. The reciprocal's relative error is bounded
by the squared seed bound plus rounding. The final correction multiplies
the quotient's error by that same reciprocal error before rounding.
The residual errors from the two DFMAs remain below one unit roundoff
times their own small magnitudes. The resulting candidate is within
0.501 intervals of length `h` of the exact normalized quotient.

For `k > 0`, add and subtract `2^k` to put the candidate on the
coarser grid. The subtraction is exact. Recompute `r = x - y*z` at
that grid point and adjust by one interval if `|r| > s*y/2`. For
`k <= 52`, both terms of the subtraction are multiples of `s*h`.
The residual near the threshold is exactly representable. At `k = 53`
the possible grid points are 0 and 2, with the exact midpoint at 1.
At `k >= 54` the output is zero. A normal binary quotient cannot be a
midpoint at full precision, since its reduced denominator cannot contain
a factor of `2^53`. Midpoints on a coarser grid are exactly representable
at full precision, so the offset addition has already resolved a true tie
to even. Final scaling of the selected grid point is exact unless it
overflows to infinity.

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
finite, strictly positive and expressed by an exact exponent edit. For
positive residuals a signed comparison against this bit pattern detects
an upward step. For negative residuals an unsigned comparison against
the sign-flipped threshold detects a downward step, with equality
included only for square root. Neither comparison accepts a signed zero.
An adjacent positive square root differs by exactly one encoding unit.
A quotient on a coarser grid needs a signed power-of-two increment.

The host comparison sweeps exponent pairs, low exponents, powers of
two and random bit patterns. It accepts any quiet NaN when the host
expects NaN. The [midpoint tests](../../tests/sassllvm/test_double_rounding.py)
use integer division and integer square root as independent oracles.
The host comparison is sampled, while the high-word seed check is exhaustive.
