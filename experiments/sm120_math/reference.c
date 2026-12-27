#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
static uint32_t rnd = 56751;
static uint32_t word(void) {
  rnd ^= rnd << 13;
  rnd ^= rnd >> 17;
  rnd ^= rnd << 5;
  return rnd;
}
void fill(uint32_t *xs, uint32_t *ys, int count, int mode, unsigned offset) {
  if (mode == 5) {
    for (int i = 0; i < count; ++i)
      xs[i] = offset + i;
    return;
  }
  for (int i = 0; i < count; i++) {
    xs[i] = word();
    ys[i] = word();
    if (mode == 1) {
      xs[i] = 0x3f800000 + offset + i;
      ys[i] = 0x3f800000 + offset + count - i;
    }
    if (mode == 2) {
      xs[i] = offset + i;
      ys[i] = 0x40000000;
    }
    if (mode == 3) {
      xs[i] = 0x40000000 + offset + i;
      ys[i] = 0x3f800000 + offset + i;
    }
    if (mode == 4) {
      xs[i] = 0x00800000 + offset + i;
      ys[i] = 0x40000000;
    }
  }
}
int diff(uint32_t *xs, uint32_t *ys, uint32_t *got, int n, int op) {
  int misses = 0;
  for (int i = 0; i < n; i++) {
    float a, b;
    memcpy(&a, xs + i, 4);
    memcpy(&b, ys + i, 4);
    float z = op ? sqrtf(a) : a / b;
    uint32_t gold;
    memcpy(&gold, &z, 4);
    if (gold == got[i])
      continue;
    if (isnan(z) && (got[i] & 0x7fc00000) == 0x7fc00000)
      continue;
    if (!misses)
      fprintf(stderr, "bad %x %x -> %x / want %x\n", xs[i], ys[i], got[i],
              gold);
    misses++;
  }
  return misses;
}
