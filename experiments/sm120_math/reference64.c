#include <inttypes.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

static uint64_t rng = 92783;
static uint64_t word(void) {
  rng ^= rng << 13;
  rng ^= rng >> 7;
  rng ^= rng << 17;
  return rng;
}

void fill(uint64_t *xs, uint64_t *ys, int count, int mode, unsigned offset) {
  const uint64_t frac = UINT64_C(0x000fffffffffffff);
  const uint64_t sign = UINT64_C(0x8000000000000000);
  for (int i = 0; i < count; ++i) {
    uint64_t x = word(), y = word(), j = offset + i;
    switch (mode) {
    case 1:
      // Subnormal and lowest normal significands divided by two,
      // including exact halfway cases for round-to-nearest-even.
      x &= sign | (frac << 1) | 1;
      y = UINT64_C(0x4000000000000000);
      break;
    case 2:
      // Keep operands close to exponent transitions on both sides.
      x = ((1 + j % 2046) << 52) + (x % 2049) - 1024;
      y = UINT64_C(0x3ff0000000000000) + (y % 2049) - 1024;
      break;
    case 3:
      x = (x & frac) | ((j >> 11) << 52);
      y = (y & (sign | frac)) | ((j & 2047) << 52);
      break;
    }
    xs[i] = x;
    ys[i] = y;
  }
}

int diff(uint64_t *xs, uint64_t *ys, uint64_t *got, int count,
         int square_root) {
  int misses = 0;
  for (int i = 0; i < count; ++i) {
    double a, b;
    memcpy(&a, xs + i, 8);
    memcpy(&b, ys + i, 8);
    double z = square_root ? sqrt(a) : a / b;
    uint64_t gold;
    memcpy(&gold, &z, 8);
    if (got[i] == gold)
      continue;
    const uint64_t qnan = UINT64_C(0x7ff8000000000000);
    if (isnan(z) && (got[i] & qnan) == qnan)
      continue;
    if (!misses)
      fprintf(stderr,
              "bad %" PRIx64 " %" PRIx64 " -> %" PRIx64 " / want %" PRIx64 "\n",
              xs[i], ys[i], got[i], gold);
    ++misses;
  }
  return misses;
}
