#!/usr/bin/env python3
"""Bound the normalized binary64 candidates before midpoint correction.

This is a CPU-only check with rational arithmetic. The only empirical
premise is the seed bound checked separately by check_seeds.py.
"""
from fractions import Fraction
from math import ceil


U = Fraction(1, 1 << 53)  # binary64 unit roundoff
SEED = Fraction(1, 1 << 18)
H = 2*U  # spacing on [1,2)


def rounded(error):
    """Relative error bound after rounding an approximate normal number."""
    return error + U*(1 + error)


def quotient():
    # Write y*r = 1+d. Before rounding the reciprocal correction,
    # y*(r + r*(-d)) = 1-d^2. The residual -d is itself rounded.
    inv = rounded(SEED**2 + (1 + SEED)*U*SEED)
    q0 = rounded(inv)
    # A quotient estimate with relative error p has exact residual
    # -p*x. The final DFMA introduces only one further rounding.
    before = q0*inv + (1 + inv)*q0*U
    return Fraction(1, 2) + 2*before/H


def root_step(p, h):
    # For s = sqrt(x), q/s=1+p and 2*s*half=1+h,
    # (q + half*(x-q*q))/s - 1 = -p*h - (1+h)*p*p/2.
    # Include relative error U in the fused residual x-q*q.
    return p*h + (1+h)*(p*p/2 + U*(p+p*p/2))


def square_root():
    # r is positive, so |s*r-1| <= |x*r*r-1|. Let d = s*r-1.
    # q0/s = (1+d)*(1+e) for |e| <= U. Forming half of r is exact.
    d = SEED
    q0 = rounded(d)
    # The relative error of the half-reciprocal correction without e
    # or rounding is -3*d*d/2 - d**3/2. Bound both error terms of
    # the DFMA 1/2-q0*(r/2) before rounding the second DFMA.
    product_error = (1+d)**2 * U
    residual_error = U*(2*d + d*d + product_error)
    half = rounded((3*d*d + d**3 + (1+d)*(product_error + residual_error))/2)
    q1 = rounded(root_step(q0, d))
    before = root_step(q1, half)
    return Fraction(1, 2) + 2*before/H


def check_coarse_grid():
    # Work in full-precision steps. Every possible coarse midpoint is
    # m = (2*j+1)*2^(k-1). Other than exact ties, a faithful candidate
    # can only need a correction if it coincides with m. Moving any
    # candidate of that parity by one step cannot reach another midpoint.
    for k in range(1, 54):
        half = 1 << (k - 1)
        exp = 1-k
        for m in (half, 3*half, 5*half):
            for offset in range(-3, 4):
                q = m + offset
                enable = (q ^ (exp >> 31)) & 1
                if enable != (q % 2 == m % 2):
                    raise AssertionError((k, q, "wrong parity"))
                # A candidate is strictly less than one full step from
                # the true answer. Its residual tells which side.
                for sign in (-1, 0, 1):
                    adjusted = q + enable*sign
                    expected = sign if q == m else (1 if q > m else -1)
                    if (adjusted > m) - (adjusted < m) != expected:
                        raise AssertionError((k, q, sign))


if __name__ == "__main__":
    for name, bound in (("fdiv", quotient()), ("sqrt", square_root())):
        if bound >= Fraction(501, 1000):
            raise AssertionError(f"{name} candidate outside required bound")
        print(f"{name} error bound <= {ceil(bound * 10**9)/10**9:.9f} * 2^-52")
    check_coarse_grid()
    print("Subnormal midpoint parity checked at all 53 spacings.")
