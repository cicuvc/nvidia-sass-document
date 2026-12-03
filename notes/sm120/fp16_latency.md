# GB202 packed-FP16 / coupled-FMA latency

<!-- notes-status -->
**Status:** active  
**Evidence:** sm120-silicon  
**Tier confidence:** high  
**Last verified:** 2026-09-16  
**Probe:** RTX 5090 (GB202, sm_120), 2026-09-16. Reproducer:  
**Open items:** none  
**Audit:** `tools/notes_audit.py` · basis: explicit `Silicon:` header line

## Conclusion

Silicon: RTX 5090 (GB202, sm_120), 2026-09-16.  Reproducer:
[`probe_fp16_latency.py`](../../tests/asm_construct/probe_fp16_latency.py).

```bash
python3 tests/asm_construct/probe_fp16_latency.py --reps 3
python3 tests/asm_construct/probe_fp16_latency.py \
    --producer HADD2 --producer HFMA2 --producer HMUL2_32I \
    --producer HFMA2_32I --producer HADD2.F32 \
    --consumer aluheavy --isolated --gaps 1,2,3,4 --reps 2
```

Ordinary packed operations occupy FMA Heavy and FMA Lite together.  The
measured set is `HADD2`, `HMUL2`, `HFMA2`, their `_32I` forms, and
`HFMA2.MMA`.  `HADD2.F32` is also included because it selects FMA Heavy alone.

## Ordinary register forms

`HADD2`, `HMUL2`, `HFMA2`, and `HFMA2.MMA` have one uniform matrix:

| consumer leaf | final packed result ready |
|---|---:|
| ALU Lite | **2** |
| ALU Heavy | **3 fine / 4 coarse** |
| FMA Lite | **2** |
| FMA Heavy | **2** |

The original packed add-zero and multiply-by-one inputs could reproduce Ra while the consumer was reading early. Varying both operands in the same cubin moves the final ALU-Heavy boundary to fine 3 / coarse 4 for all four register forms. The other scalar consumers still show gap 2. The packed 32I add, multiply and FMA forms give the same split with nonzero FP16 immediates. [GB202 operand-vector and recurrence recheck](scalar_gpr_raw_recheck_zh.md)

## Widening `HADD2.F32`

`HADD2.F32` selects only FMA Heavy dynamically and produces a scalar FP32
result.  Its matrix is:

| consumer leaf | boundary |
|---|---:|
| ALU Lite | **2** |
| ALU Heavy | 3 fine / **4 coarse** |
| FMA Lite | **2** |
| FMA Heavy | **2** |

At gap 2 the early sample can also vary with previous operand values. The final-value boundary reproduced in the changed-input sweep. On sustained HADD2 → IADD3 chains the tested Ra edge requires encoded gap 5, versus gap 4 on HADD2 → HADD2. [GB202 operand-vector and recurrence recheck](scalar_gpr_raw_recheck_zh.md)
