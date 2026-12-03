# GB202 ALU-Heavy pipeline latency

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
[`probe_aluheavy_latency.py`](../../tests/asm_construct/probe_aluheavy_latency.py).

```bash
python3 tests/asm_construct/probe_aluheavy_latency.py --reps 3
python3 tests/asm_construct/probe_aluheavy_latency.py --isolated \
    --gaps 1,2,3,4,5,6,7,8 --reps 3
```

## Covered instruction set

The probe covers the complete measured ALU-Heavy catalog:

```text
BMSK F2FP F2IP I2FP I2I I2IP IABS IADD3 ISCADD ISCADD32I
LEA LOP LOP3 LOP32I P2R PLOP3 PRMT PSETP R2P SGXT SHF SHL SHR
HMNMX2 HSET2 HSETP2
```

The main sweep puts every gap in one kernel.  Representative members of every
result class were re-run with `--isolated`, one module per gap, to remove PC,
fetch-block, and preceding-instance phase effects.  As in the ALU-Lite probe,
fine means many stall-1 NOPs and coarse means a few NOPs carrying larger stall
counts.  Values below are nominal producer-to-consumer issue gaps.

## GPR result matrix

### ALU-Heavy consumer

Every tested GPR-producing ALU-Heavy instruction is visible to an `IADD3`
consumer at **gap 2**, in both fine and coarse layouts.  Gap 1 is stale or
undefined.  This is the uniform same-leaf bypass event:

```text
ALU Heavy execute -> ALU Heavy local bypass: ready = issue + 2
```

This includes conversions, `P2R`, packed-half compare/minmax, permute, funnel
shift, and scaled-address operations; their different arithmetic functions do
not change the same-leaf result-ready point.

### Cross-leaf consumers

All 22 GPR producers reached MOV, FADD, IMAD.LO and HADD2 at fine gap 3 / coarse gap 4 with two changed input vectors per form. The previously reported fast subclasses included positive absolute values, zero shifts, and bitwise results equal to Ra. An isolated early read can reproduce the old expected word on those inputs. The original results and the same-cubin vector comparison are archived separately. [GB202 operand-vector and recurrence recheck](scalar_gpr_raw_recheck_zh.md)

## Predicate result matrix

The tested predicate producers are:

- `IADD3.Pu` carry;
- `PSETP` and `PLOP3`;
- `R2P` whole-predicate-file update;
- packed-half `HSETP2`.

| consumer | arithmetic predicate producers (`IADD3.Pu/PSETP/PLOP3/HSETP2`) | `R2P` |
|---|---:|---:|
| ALU-Lite selector (`SEL ..., P0`) | 3 fine / **4 coarse** | 3 fine / **4 coarse** |
| `P2R` predicate-file read | **2** | 3 fine / **4 coarse** |
| instruction guard | 7 fine / **12 coarse** | 7 fine / **12 coarse** |
| CBU branch | 7 fine / **12 coarse** | 7 fine / **12 coarse** |

This adds an important distinction to the ALU-Lite result:

- a predicate computed by ALU Heavy can loop directly into the ALU-Heavy
  `P2R` path at gap 2;
- `R2P` is a file/merge update rather than an arithmetic predicate result and
  does not use that loopback;
- selector consumption still crosses to ALU Lite and needs the 3/4 path;
- effective predication and CBU distribution remain the same slow 7/12 path
  seen for ALU-Lite predicate producers.

Hence predicate-file read visibility and effective instruction predication
are separate microarchitectural events.

## Relationship to the static latency tables

The static `TABLE_TRUE(GPR)` row for `FXU_WITHOUT_DUALALU` gives 6 for the
ordinary FXU, DUALALU, FMAI, IMAD and FP16 consumer columns.  Silicon instead
shows stable consumer-specific boundaries of 2 or 3/4.

`HMNMX2/HSET2/HSETP2` are dynamically ALU Heavy but remain members of the
static `FP16_OPS` latency class; their table row is therefore a separate
conservative classification.  Their measured bypass events nevertheless
join the ALU-Heavy classes above.

For predicate results, the non-DUAL FXU row gives 5 to ordinary math
predicate readers and 13 to branch/non-math readers.  The measured local paths
are again earlier (2 or 3/4), while the coarse guard/branch boundary of 12 is
close to the conservative 13.

The table should therefore remain scheduling metadata, not the execution
pipeline itself.

## Initial simulator model

```text
issue / operand collection
        |
        +-- ALU-Heavy internal operation
        |       |
        |       +-- same-leaf GPR bypass ---------------- ready t+2
        |       +-- cross-leaf final GPR --------------- t+3 fine / t+4 coarse
        |       +-- arithmetic predicate -> P2R loopback  ready t+2
        |       `-- predicate -> ALU-Lite selector ------- ready t+4 safe
        |
        `-- effective predicate / CBU distribution ------- ready t+12 coarse
```

These are RAW consumer-visible events.  They do not yet locate final GPR
parity-bank commit, predicate-file physical write, or result-queue release.
Those must remain separate from bypass readiness in the cycle model.

