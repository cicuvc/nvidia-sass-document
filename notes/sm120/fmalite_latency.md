# GB202 FMA-Lite pipeline latency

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
[`probe_fmalite_latency.py`](../../tests/asm_construct/probe_fmalite_latency.py).

```bash
python3 tests/asm_construct/probe_fmalite_latency.py --reps 3
python3 tests/asm_construct/probe_fmalite_latency.py --isolated \
    --gaps 1,2,3,4,5,6 --reps 3
```

## Scope

The dynamically measured FMA-Lite set is:

```text
FADD FADD32I FFMA FFMA32I FMUL FMUL32I FHADD FHFMA
```

Both `.F16` and `.BF16` modes of `FHADD/FHFMA` were tested.  Consumers select
four execution leaves:

| consumer | selected leaf | detector operation |
|---|---|---|
| `MOV` | ALU Lite | bit-preserving copy |
| `IADD3` | ALU Heavy | bit-preserving add-zero |
| `FADD` | FMA Lite | FP32 add-zero |
| `IMAD` | FMA Heavy | integer multiply-by-one |

Every producer writes `0x3f800000` as its architecturally completed result;
the settled poison is `0x40000000`.  Scalar `FHADD/FHFMA` read FP16/BF16
source halves but expand their scalar result to FP32, which makes the same
detector valid for all four consumers.

## FP32 FMA-Lite operations

`FADD`, `FADD32I`, `FFMA`, `FFMA32I`, `FMUL`, and `FMUL32I` have exactly the
same matrix:

| producer -> consumer leaf | fine | coarse | isolated result |
|---|---:|---:|---:|
| FMA Lite -> ALU Lite | 2 | 2 | **2** |
| FMA Lite -> ALU Heavy | 3 | 4 | **3/4** |
| FMA Lite -> FMA Lite | 2 | 2 | **2** |
| FMA Lite -> FMA Heavy | 2 | 2 | **2** |

The December recheck reproduced a 3/4 boundary for FADD/FFMA → IADD3 even with the original instruction bodies. In the changed-input tests all six ordinary FP32 forms had the same boundary. In the sustained FADD/FFMA → IADD3 Ra chains the first correct encoded gap was 5. [GB202 operand-vector and recurrence recheck](scalar_gpr_raw_recheck_zh.md)

## Scalar FP16/BF16 early operand

For FHADD and FHFMA in both modes, MOV/FADD/IMAD see the final FP32 at isolated gap 2. IADD3 sees the final value from fine gap 3 or coarse gap 4. The original 1.0 vectors returned `0x00003c00` (F16) or `0x00003f80` (BF16) on this early edge. Those words also equal the producer's Ra.

The follow-up varied the upper 16 bits of Ra independently of the arithmetic result. At coarse gap 2 and 3, IADD3 copied all 32 bits including the upper tag. Holding Ra fixed while changing the other arithmetic input changed the settled result and preserved the early word. For example, F16 Ra=`0x35553a00` was visible to IADD3 for both final values `0x3fa00000` and `0x3f800000`. A consumer-specific path exposing Ra fits the samples. The physical tap remains unknown. [GB202 operand-vector and recurrence recheck](scalar_gpr_raw_recheck_zh.md)
