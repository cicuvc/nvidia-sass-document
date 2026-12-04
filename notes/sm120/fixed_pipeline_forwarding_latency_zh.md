# GB202 固定执行管线转发延迟总表

<!-- notes-status -->
**Status:** active  
**Evidence:** sm120-silicon  
**Tier confidence:** medium  
**Last verified:** unknown  
**Probe:** not recorded in this note  
**Open items:** none  
**Audit:** `tools/notes_audit.py` · basis: hardware named in the note (sm120)

## Conclusion

本文汇总 RTX 5090（GB202，sm_120）上固定延迟执行域的实测转发信息，
供 cycle-accurate simulator 直接使用。覆盖范围包括：

- ALU Lite；
- ALU Heavy；
- FMA Lite；
- FMA Heavy；
- coupled packed-FP16；
- UDP/URF 固定算术路径；
- 固定结果到 MIO late collector、CBU late-read 和 `R2UR` 的入口；
- GPR、predicate 和最终 RF commit 之间的区别。

详细的逐类实验记录仍保留在：

- [`alulite_latency.md`](alulite_latency.md)
- [`aluheavy_latency.md`](aluheavy_latency.md)
- [`fmalite_latency.md`](fmalite_latency.md)
- [`fmaheavy_latency.md`](fmaheavy_latency.md)
- [`fp16_latency.md`](fp16_latency.md)
- [`udp_urf_topology.md`](udp_urf_topology.md)
- [`../sm90/arch/pipe_forwarding.md`](../sm90/arch/pipe_forwarding.md)
- [`../sm90/arch/pipe_forward_survey.md`](../sm90/arch/pipe_forward_survey.md)

## 1. 术语和计时口径

本文的 `t+N` 或 gap `N` 表示 producer 与 consumer 的**名义发射距离**。
producer 使用 `stall=1`，其余距离由 NOP 填充；consumer 不等待
scoreboard，因此 stale/fresh 边界直接暴露旁路网络何时能够提供值。

使用了两种等名义距离的填充布局：

- `fine`：多个 stall-1 NOP；
- `coarse`：较少的 NOP，每条携带较大的 stall。

若两者不同，表中同时给出：

- `fine`：密集布局中测到的最早永久 fresh 边界；
- `safe`：对指令打包和 issue-group 相位更稳健的 coarse 边界。

因此 `3 fine / 4 safe` 的 simulator 建议值是 **4**。孤立出现一次 fresh、
随后又变 stale 的窗口不算 ready event。

这些数字是 **consumer-visible forwarding ready time**，不是：

- 指令 initiation interval；
- execution pipe occupancy；
- result queue 深度；
- 最终 RF/PRED file 写回时间；
- `sm_90_latencies.txt` 中的保守调度表值。

早期短 unrolled probe 受 CS2R/前后端固定开销影响，曾给出约 2.5--3
clocks/op；新的 block-loop 外推把 steady single-warp issue floor 校准为
约 **2.06 clocks/op**。因此 `t+1/t+2` 仍应理解为 SASS 调度距离和相对
pipeline event，而不是未经校准的精确物理周期。

后续持续依赖链证明：isolated t+2 是 phase-specific early bypass，而不是
所有 PC/issue phase 都安全的 issue-to-use latency。普通 ALU/FMA/packed
scalar 链需要约 **4.04 clocks** 才能持续正确；`IMAD.WIDE -> IMAD.WIDE`
low dependency 约为 **7.01 clocks**。详见
[`fixed_pipeline_issue_to_use_zh.md`](fixed_pipeline_issue_to_use_zh.md)。
同一轮 non-identity recurrence 还把 WIDE low/high 拆开：low 到
Lite/FMA/packed leaf 不超过约 2.06 clocks，但 final low 到 ALU Heavy
约 3.05 clocks；high 到 Lite/FMA/packed leaf 约 4.04 clocks，到 ALU Heavy
约 5.03 clocks。

## 2. 固定 GPR 结果总览

四种 consumer leaf 的探测指令为：

| consumer leaf | 探测指令 | 作用 |
|---|---|---|
| ALU Lite | `MOV` | bit-preserving copy |
| ALU Heavy | `IADD3 ..., RZ, RZ` | bit-preserving add-zero |
| FMA Lite | `FADD ..., RZ` | 对选定 normal-FP32 payload 保持位值 |
| FMA Heavy | `IMAD ..., 1, RZ` | bit-preserving integer multiply-by-one |

2026-12-01 在 5090 上更换可区分的输入后，普通 GPR 到各 consumer 的孤立窗口如下。3/4 分别为 fine/coarse。持续链另有 4/5 的边界。[运行时向量与持续链复核](scalar_gpr_raw_recheck_zh.md)

| producer 类别 | ALU Lite | ALU Heavy | FMA Lite | FMA Heavy |
|---|---:|---:|---:|---:|
| 普通 FMA Lite FP32 | 2 | 3/4 | 2 | 2 |
| `FSWZADD` | 2 | 3/4 | 2 | 2 |
| 普通 FMA Heavy LO | 2 | 3 fine / **4 safe** | 2 | 2 |
| 普通 packed `HADD2/HMUL2/HFMA2` | 2 | 3/4 | 2 | 2 |
| `HADD2.F32` | 2 | 3 fine / **4 safe** | 2 | 2 |
| scalar `FHADD/FHFMA` | 2 | 3 fine / **4 safe** | 2 | 2 |

ALU Heavy 的 22 个 GPR producer 在可区分的输入下呈相同分布：到自身为 2，到另外三个 scalar leaf 为 3/4。

## 3. ALU Lite producer

动态 ALU-Lite 集合主要包括：

```text
FMNMX FSEL FSET FSETP IADD IADD32I IMNMX ISETP MOV SEL
```

GPR 输出：

| producer | -> ALU Lite | -> ALU Heavy | -> FMA Lite |
|---|---:|---:|---:|
| `FMNMX/FSET/IMNMX` | 2 | 3/4 | 2 |
| `FSEL/SEL` | 2 | 选 Ra 为 2；兼顾选择 Rb 为 3/4 | 2 |
| `MOV/IADD/IADD32I` | 2 | 3 fine / **4 safe** | 2 |

8 条 GPR producer 到 `IMAD.LO` 的孤立边界均为 2。持续链另测了 `MOV/IADD/SEL`，三者到 `IMAD.LO` 三个源槽的边界均为 4。

`IADD/IADD32I -> IADD3` 在非法早读窗口看到的是 `Ra`，不是旧 `Rd`，
也不是最终 sum；`MOV -> IADD3` 还可能看到 launch/residue garbage。对正确
调度的 simulator，只需把 t+4 以前标为 not-ready；若希望重现 malformed
SASS，才需要描述这些 payload。

## 4. ALU Heavy producer

实测集合：

```text
BMSK F2FP F2IP I2FP I2I I2IP IABS IADD3 ISCADD ISCADD32I
LEA LOP LOP3 LOP32I P2R PLOP3 PRMT PSETP R2P SGXT SHF SHL SHR
HMNMX2 HSET2 HSETP2
```

所有 GPR-producing ALU-Heavy 指令到 ALU Heavy 自己都是 **t+2**。

到 ALU Lite、FMA Lite 和 FMA Heavy 的最终值边界均为 fine 3 / coarse 4。同一 cubin 改变输入后，此前按 producer 分出的多条 gap-2 特例消失。正数 IABS 与零位移 SHL 等原向量的早读值恰好能通过原检测器。[22 条指令复核](scalar_gpr_raw_recheck_zh.md)

<a id="alu-fma-raw"></a>

### ALU → IMAD.LO 与 ALU ↔ FMA 的持续 RAW 边界

RTX 5090（GB202，driver 615.71.10），每次 launch 一个活跃 lane。下表是编码 gap，每个值都要求从该 gap 到 8 的全部样本正确。一次持续链含 1024 个 producer/consumer 对，反向边固定 stall 8，只扫描正向边。每个 gap、源槽分别测 4 种循环起点、正反两次遍历、每次 12 个有效 launch，共 96 个依赖样本，另有 96 个同 parity 的独立对照。每次 launch 使用一个 active lane。循环时钟包含两条指令、反向 stall 和循环开销。

| producer | → IMAD.LO Ra | → IMAD.LO Rb | → IMAD.LO Rc |
|---|---:|---:|---:|
| ALU Lite `MOV / IADD / SEL` | 4 | 4 | 4 |
| ALU Heavy `IADD3 / LEA / LOP3` | 5 | 5 | 5 |
| `IABS`，每次输入均为负，绝对值与输入可区分 | 5 | 5 | 5 |
| `IABS`，输入始终为正 | 5 | 4 | 5 |

负数 `IABS` 链用两个负偏置交替构造下一步输入，每两步绝对值增加 3。正数链在 Rb 的提前成功仅适用于该输入和指令布局。上述各格在边界前一档均为 0/96，边界为 96/96。[IMAD 源槽直方图](data/alu_fma_raw_5090/chain.json.gz) · [负输入 IABS 对照](data/alu_fma_raw_5090/negative.json.gz)

| 另一组跨 FU 依赖（均送往 consumer Ra） | 首个持续正确 gap |
|---|---:|
| `IADD → FADD`，`FADD / FFMA → IADD` | 4 |
| `IADD3 → FADD`，`FADD / FFMA → IADD3` | 5 |
| `IMAD.LO → IADD` | 4 |
| `IMAD.LO → IADD3` | 5 |

跨整数/浮点的链在 1.0 附近使用相邻 FP32 位模式。整数加一和浮点加一个 ULP 都能精确推进状态。8 条边在各自边界前一档均为 0/96，边界为 96/96，独立对照在 gap 1–8 全部正确。[跨 FU 链结果与时钟](data/alu_fma_raw_5090/cross.json.gz)

#### 孤立窗口与输入位模式

沿用旧 ALU 探针的 8 条 Lite、22 条 Heavy GPR producer 和 fine/coarse 填充。每个 gap 单独构建 cubin，延后读回 producer 的最终值。下表由原实验向量在两次相反遍历顺序中共同满足的边界生成。Ra/RZ 为 `IMAD Rd, x, one, RZ`，其余三列用三个 GPR 把被测结果加 7。表内 `3/4` 表示 fine 为 3、coarse 为 4。**这里的正确指 detector 的数值与预期相等。原向量中部分运算恰好返回某个输入，不能单凭数值相等定位最终结果旁路。**

| 原向量 producer | Ra/RZ | Ra | Rb | Rc |
|---|---:|---:|---:|---:|
| `FMNMX` / `FSEL` / `FSET` / `IADD` / `IADD32I` / `IMNMX` / `MOV` / `SEL` | 2 | 2 | 2 | 2 |
| `IADD3` / `LOP` / `LOP3` | 2 | 2 | 3 | 3/4 |
| `ISCADD` / `ISCADD32I` / `LEA` / `LOP32I` | 3/4 | 3/4 | 3 | 3 |
| `PRMT` / `SHL` | 2 | 2 | 3/4 | 3 |
| `SHF` | 3/4 | 3/4 | 3 | 2 |
| `SHR` | 3 | 3 | 3 | 2 |
| `SGXT` / `HMNMX2` / `HSET2` | 2 | 2 | 3 | 3 |
| `IABS` | 3/4 | 3 | 2 | 3 |
| `BMSK` | 3/4 | 3/4 | 3/4 | 3 |
| `F2FP` | 3/4 | 3/4 | 3 | 3/4 |
| `F2IP` / `P2R` | 3/4 | 3 | 3/4 | 3 |
| `I2FP` | 3 | 3/4 | 3/4 | 3/4 |
| `I2I` | 3 | 3/4 | 2 | 3 |
| `I2IP` | 3 | 3 | 2 | 3/4 |

对 7 条指令又做了同一 cubin 的交替输入对照。在同一份代码上从运行时参数装入两种 Ra，对 `IADD3/LOP3/LEA/IABS` 选取与最终结果不同的输入。四种 IMAD 读法的结果一致：

| 交替输入 producer | fine | coarse |
|---|---:|---:|
| `IADD / MOV / SEL` | 2 | 2 |
| `IADD3 / LOP3 / LEA / IABS` | 3 | 4 |

例如 `IADD3` 的 Ra 为 `0xff010205` 时，正确的和是 `0xff01050b`。coarse gap 2 的 IMAD Ra/RZ 在 24/24 次返回 `0xff010205`。换为 `0xfe234567` 时也在 24/24 次返回该输入，coarse gap 4 才稳定读到两个输入各自的和。对当前电路模型，可以把这个早期窗口标作“Ra 可见”，给最终和另标可见边界。后续复核已补全其余 23 条的运行时向量；下述链接保留第一轮原始记录。[运行时向量与持续链复核](scalar_gpr_raw_recheck_zh.md)[原向量逐配置结果](data/alu_fma_raw_5090/isolated.json.gz) · [交替输入及原始返回值](data/alu_fma_raw_5090/tags.json.gz) · [复现探针](../../tests/asm_construct/probe_alu_to_imad_raw.py)

复现时选定本机 5090，例如：

```bash
export CUDA_VISIBLE_DEVICES=GPU-1649e0c9-dd89-4096-0096-67fa384dfb83
for mode in isolated tags chain negative cross; do
  python3 tests/asm_construct/probe_alu_to_imad_raw.py "$mode" --output "/tmp/alu_fma_$mode.json.gz"
done
```

## 5. FMA Lite producer

### 5.1 普通 FP32

```text
FADD FADD32I FFMA FFMA32I FMUL FMUL32I
```

以上指令到 ALU Lite、FMA Lite、FMA Heavy 为 **t+2**，到 ALU Heavy 的最终值为 **3 fine / 4 coarse**。
add、multiply、fused multiply-add 和 immediate form 没有测出差异。

### 5.2 scalar `FHADD/FHFMA`

这些指令读取 F16/BF16 scalar source，但 architectural result 是 FP32：

| consumer | 最终 FP32 ready |
|---|---:|
| ALU Lite | 2 |
| FMA Lite | 2 |
| FMA Heavy | 2 |
| ALU Heavy | 3 fine / **4 safe** |

ALU Heavy 的早期 payload 等于完整的 32-bit Ra。给 F16 的高半字打标后，t+2 读到 `0x35553a00` 或 `0x42103a00`。固定 Ra、单独改变算术结果，早读仍跟随 Ra。原实验的高半字为零，且低半字恰为最终结果的窄表示。[四种 F16/BF16 形式的位模式对照](scalar_gpr_raw_recheck_zh.md)

## 6. FMA Heavy producer

### 6.1 普通 32-bit result

```text
FSWZADD IDP.2A IDP.4A IMAD.LO IMUL IMUL32I.LO
```

`FSWZADD` 和其余普通 FMA-Heavy LO 在新的输入向量下具有相同边界：

| consumer | 最终结果 ready |
|---|---:|
| ALU Lite | 2 |
| FMA Lite | 2 |
| FMA Heavy | 2 |
| ALU Heavy | 3 fine / **4 safe** |

后者在 ALU-Heavy t+2 窗口读到的始终是原始 `Ra`：

- IDP 不是 dot-product 中间结果；
- IMAD 不是 multiplier product；
- IMUL 不是最终 product；
- immediate form 也返回 register source `Ra`。

这说明 Shared-FMA-Heavy macro 内部存在一个可被 ALU-Heavy input path
误接入的 early operand/pass-through node。

### 6.2 `HI/WIDE`

| 输出 | ALU Lite | ALU Heavy | FMA Lite | FMA Heavy |
|---|---:|---:|---:|---:|
| `IMAD.WIDE` low | **1** | 最终值 2；t+1 为 `Ra` | **1** | **1** |
| `IMUL32I.WIDE` low | **1** | 最终值 2；t+1 为 `Ra` | **1** | **1** |
| `IMAD.WIDE` high | 2 | 3 fine / **4 safe** | 2 | 2 |
| `IMUL32I.WIDE` high | 2 | 3 fine / **4 safe** | 2 | 2 |
| `IMAD.HI` result | 2 | 3 fine / **4 safe**；t+2 为 `Ra` | 2 | 2 |

WIDE low 的 t+1 只表示 low-result bypass 很早，并不表示 HI/WIDE 的
execution occupancy 很短。已有吞吐结果仍为：

- LO 约 0.5 inst/cycle；
- HI/WIDE 约 0.25 inst/cycle。

## 7. Coupled packed-FP16

普通 register forms：

```text
HADD2 HMUL2 HFMA2 HFMA2.MMA
```

它们同时占用 FMA Heavy 和 FMA Lite。最终 packed result 向 ALU Lite/FMA Lite/FMA Heavy 在 t+2 可见，到 ALU Heavy 为 3 fine / 4 coarse。

特殊形式：

| producer | ALU Lite/FMA Lite/FMA Heavy | ALU Heavy |
|---|---:|---:|
| `HADD2_32I` | 2 | 3 fine / 4 coarse（非零立即数） |
| `HMUL2_32I` | 2 | 3 fine / **4 safe**；t+2 为 `Ra` |
| `HFMA2_32I` | 2 | 3 fine / **4 safe**；t+2 为 `Ra` |
| `HADD2.F32` | 2 | 3 fine / **4 safe**；t+2 可读到其他值 |

## 8. Predicate 转发

predicate 至少有三个可观察目的地：

1. ALU-Lite selector，如 `SEL ..., P0`；
2. ALU-Heavy predicate-file read，如 `P2R`；
3. effective guard/CBU distribution，如 `@P0 instruction` 和 `@P0 BRA`。

后续持续链进一步发现，`@P0 instruction` 本身还要按 consumer 分类：
`PLOP3 -> @P0 IADD/IADD3/FADD/HADD2` 在 nominal gap 5 持续正确，而
`@P0 IMAD` 和无源 `@P0 MOV32I` 仍需要 gap 12。以下旧表中的
“instruction guard=12”特指原始 `@P0 MOV32I` 探针，不能推广到所有 fixed
consumer。完整修正见
[`fixed_pipeline_issue_to_use_zh.md`](fixed_pipeline_issue_to_use_zh.md)。

### 8.1 ALU-Lite predicate producer

`FSETP/ISETP/IADD.Pu/IADD32I.Pu`：

| consumer | fine | safe coarse |
|---|---:|---:|
| selector | 3 | **4** |
| `P2R` | 3 | **4** |
| effective instruction guard | 7 | **12** |
| CBU branch | 7 | **12** |

### 8.2 ALU-Heavy predicate producer

| producer | selector | `P2R` | guard/CBU |
|---|---:|---:|---:|
| `IADD3.Pu/PSETP/PLOP3/HSETP2` | 3 fine / **4 safe** | **2** | 7 fine / **12 safe** |
| `R2P` whole-file merge | 3 fine / **4 safe** | 3 fine / **4 safe** | 7 fine / **12 safe** |

算术 predicate 可以通过 ALU-Heavy local loopback 在 t+2 被 `P2R` 读取；
`R2P` 是 predicate-file merge/update，不走这个入口。

### 8.3 FMA-Heavy `Pu`

`IMAD.WIDE/IMAD.HI/IMUL32I.WIDE` 的 `Pu`：

| consumer | fine | safe coarse |
|---|---:|---:|
| selector | 3 | **4** |
| `P2R` | 3 | **4** |
| effective guard | 7 | **12** |
| CBU branch | 7 | **12** |

因此 simulator 不能只有一个 predicate-ready bit。至少要区分：

```text
local predicate forwarding/read ready
effective predication ready
CBU-visible predicate ready
```

## 9. 固定结果到非 scalar consumer

下列数字是 producer 与 consumer 的最小 SASS issue gap。late-read consumer
会在自身管线后段才真正采样寄存器，所以 `minG=1` 不代表 producer 在 t+1
已经完成。

| producer -> consumer | minG | 解释 |
|---|---:|---|
| `IADD3 -> LDG` address/AGU | **1** | MIO late collection 吸收 producer latency |
| `FFMA` address producers -> `LDG` | **1** | 同上 |
| `HADD2 -> MUFU` source | **2** | fixed bypass 可达 MIO late collector |
| `IADD3 -> NANOSLEEP R` | **1** | CBU late-read |
| `HADD2 -> NANOSLEEP R` | **1** | CBU late-read |
| `IADD3 -> R2UR` GPR input | **2** | R2UR 的 early GPR collector |
| `FADD/HADD2 -> R2UR` GPR input | **3** | 多一个入口/跨域阶段 |

`R2UR` 捕获 GPR 后，产生 UR result 还需要约 13--15 cycles；这是另一段
cross-lane datapath，不能和输入收集延迟混为一谈。

固定 INT/FMA result staging、XU result staging 和 MIO2RF completion staging
都能在最终 RF commit 之前向 MIO late collector 提供值。这个 collector
没有为 malformed、未等待 scoreboard 的代码自动补全所有 RAW hazard；
正确代码仍须遵守相应固定调度距离或 variable-latency scoreboard。

## 10. UDP/URF 固定路径

| producer -> consumer | 实测 minG |
|---|---:|
| `UIADD3 -> UIADD3` | **2** |
| `UIADD3 -> MOV R,UR` | **3** |
| `UIADD3 -> IADD3.RUR` | **3** |
| `UIADD3 -> FFMA.RRU` | **3** |
| `UMOV -> MOV R,UR` | **1** |
| `UMOV -> DEPBAR.LE` UR count | **2** |
| `UIADD3 -> LDG [R+UR+imm]` | **4** |

UR address-offset path比 GPR base/address late collector 更慢。`LDCU` 是
scoreboarded constant load，`R2UR` 是 cross-lane operation；两者不能套用
普通 UDP ALU 的 2/3-cycle forwarding 规则。

## 11. Bypass 带宽与 RF commit

按两个标量转发域建模时，可以把 ALU Heavy 的结果收进 RQ.H，把 ALU Lite、FMA Lite、FMA Heavy 和普通 packed FP 的结果收进 RQ.S。图中从 FU 向右可追踪结果入队，沿绿色回路向左可追踪同域结果到源槽末级 mux。紫色 FWD 端口接到上方共享 collector，允许跨域结果在 RF 写入之前被采样。右上角的 t−1 和 t 是同一消费者的两个候选采样沿。实测持续链在跨域边多需一个编码 gap；这一个 gap 在电路中的具体位置仍是推测。[跨域时序对照](scalar_gpr_raw_recheck_zh.md#可分离的跨-fu-代价)

![GB202 双转发域候选电路、collector 采样点与按 bank 写回](gb202_fixed_two_domain_datapath.svg)

压力实验尚未区分域内共享存储槽与各 FU 暂存后共用输出总线。双域图中 tensor 末级可保持一组结果，并按尚待写入的字申请 bank 写口；积压多组结果的能力仍待测量。下面保留按 FU 分设暂存的候选布线图，便于对照。[结果队列压力与 tensor 写回对照](fixed_result_queue_pressure_zh.md)

![GB202 单个 subcore 的 fixed 侧操作数收集、转发与写回候选拓扑](gb202_fixed_operand_datapath.svg)

图中上下两组蓝框画的是同一对 RF bank 的读端和写端。每个 bank 每拍可提供一行独立寻址的 warp 操作数。一个 scalar GPR 行有 32 个 lane，每 lane 32 bit。在这个候选实现中，源选择信号由各 lane 共用，宽数据在各 lane 内送到对应的 FU 输入。绿色回路表示 E/O 两组待写结果的转发服务，同一结果可供多个源槽使用。图只规定逻辑连接和有效带宽，物理分片宽度仍待确定。

紫色短线给出一个可观测原始 Ra 的候选连线。FHADD/FHFMA 的高半字标记和独立算术结果确认，gap 2 的 ALU Heavy 得到完整 Ra；当前数据只能确定 payload，取值点的物理位置仍未知。图中把已完成的 scalar 结果暂存在各 FU 出口，这些结果可在 RF 写仲裁之前送入 fixed collector 或 MIO late collector。tensor 使用单独的组装和结果暂存，经按行拆分后申请 E/O 写口。写回仲裁的优先级、各队列的物理位置，以及 admission 与收集的精确边界仍是开放问题。[早读 Ra 的高位标记对照](scalar_gpr_raw_recheck_zh.md) · [IMAD admission 对照](fixed_admission_depth.md#testing-register-name-matches-at-the-heavy-queue) · [tensor 写回对照](gb202_compute_pipelines.md#forwarding-and-writeback)

固定结果旁路不仅有 latency，还有可见的 parity-phased collection 带宽：

| pending result tags | parity 分布 | 额外开销 |
|---|---|---:|
| 1 个 distinct tag | 任意 | 0 |
| 2 个 distinct tags | E+O | 0 |
| 2 个 distinct tags | E+E 或 O+O | 约 2 clocks |
| 3 个 distinct tags | 2+1 split | 0 |
| 3 个 distinct tags | 全同 parity | 约 2 clocks |
| 同一个 tag 重复用于多个 operand slot | 任意 | 0 |

最小一致模型是：每个 parity 每约两拍收集一个 warp-wide 32-bit pending
result tag；一次 lookup 可以广播给多个 operand slot。等效带宽约为：

```text
64 B/clock/parity
128 B/clock/subcore aggregate
```

这是行为等效模型，不等价于证明物理上存在一条特定宽度的 wire。

旁路 ready 后，结果仍可能滞留在 result queue。FFMA/IADD3 的 scoreboard 声明字段固定为 7，
旧算术链的 5.4--5.8 clocks 无法给出 RF commit 时刻。局部 forwarding
约为 2--4。最终 fixed result 与 MIO2RF/XU/tensor completion 会在每个
subcore 的 even/odd RF bank commit arbiter 汇合；每个 bank 的实测写服务
为 1W。

## 12. 与静态 latency table 的关系

静态表大体上是保守调度元数据：

- fixed GPR 的若干表项为 4--6。早期孤立探针在名义 gap 2 就能读到新值，持续依赖链的边界见下文；
- UDP cross-domain table 值可到 12，实际普通 UDP ALU forwarding 为 2--4；
- predicate -> branch 的 table 值约 13，coarse 实测 12--13，反而接近精确；
- variable MIO/CBU producer 的 catch-all table 可能过于乐观，必须等待
  scoreboard。

### GPR RAW、WAW、WAR 静态延迟矩阵

行对应先发指令，列对应后发指令。每张图左上角的方阵使用完全相同的行列类别顺序，棕框是同类对角格。三图共享对数色标，格内数字为文件给出的周期数。统计左上方阵内互换行列后表值相等的无序类别对，每对只算一次，略去对角线。

| 表 | 主表行 × 列 | 同类对齐方阵 | 正反方向相等的类别对 |
|---|---:|---:|---:|
| TRUE（先写后读） | 11 × 18 | 11 × 11 | 7 / 55 |
| OUTPUT（先写后写） | 9 × 11 | 9 × 9 | 12 / 36 |
| ANTI（先读后写） | 10 × 10 | 8 × 8 | 12 / 28 |

![sm_120 GPR RAW 表，11 类对齐，另列三个 tensor Rc 列与四个只读侧类别。](sm120_gpr_true_matrix.svg)

![sm_120 GPR WAW 表，9 类对齐，MIO_OPS 与 BRU_OPS 在最右侧。](sm120_gpr_output_matrix.svg)

![sm_120 GPR WAR 表，8 类对齐，仅在先发侧出现的 OP_R2UR_COUPLED 与 CCTL_OP 在最下方。](sm120_gpr_anti_matrix.svg)

RAW 方阵中 tensor 的对应列使用非 Rc 的源槽。三个独立的 Rc 列留在方阵右侧，图下注明原文件第二张 RAW 表的单格规则。复现时运行 `python3 tools/plot_sm120_gpr_latencies.py`，需要 Matplotlib。[绘图脚本](../../tools/plot_sm120_gpr_latencies.py) · [原表](../../sm120_latencies.txt#L108)

### TABLE_TRUE(GPR) 的指令集合

主表有 11 个 producer 行、18 个 consumer 列。下表展开并集和差集，合并同一助记符的裸名与 pipe 后缀（如 `IADDint_pipe`）。文件成员数保留继承的名字；按 sm120.json 中的 mnemonic 字段核对是否有同名变体。匹配 GPR 依赖还需要指令确实读写指定的寄存器，例如 NOP 在 FXU 集合里也不会产生 Rd。[集合定义](../../sm120_latencies.txt#L42) · [主表](../../sm120_latencies.txt#L108)

以下 11 类同时用作行和列：

| 集合 | 文件成员数 | 在 sm120.json 有同名变体 | 文件还列出、库中无同名变体 |
|---|---:|---|---|
| `FXU_WITHOUT_DUALALU` | 49 | BMSK, CSMTEST, DEPBAR, F2FP, F2IP, I2FP, I2I, I2IP, IABS, IADD3, IDE, ISCADD, ISCADD32I, LEA, LEPC, LOP, LOP3, LOP32I, NOP, P2R, PLOP3, PMTRIG, PRMT, PSETP, R2P, SGXT, SHF, SHL, SHR, VOTE_VTG | BFE, BFI, CSET, CSETP, FCMP, GETFPFLAGS, ICMP, ISET, PSET, SETFPFLAGS, STP, VADD, VMAD, VMNMX, VSET, VSETP, VSHL, VSHR, XMAD |
| `DUALALU_OPS` | 16 | CS2R, FMNMX, FSEL, FSET, FSETP, IADD, IADD32I, IMNMX, ISETP, MOV, MOV32I, MOV64IUR, RPCMOV, SEL, VIMNMX, VOTE | — |
| `FMAI_WITHOUT_VIADD` | 12 | FADD, FADD32I, FFMA, FFMA32I, FHADD, FHFMA, FMUL, FMUL32I, FSWZADD, IDP, IDP4A | RRO |
| `OP_VIADD` | 1 | VIADD | — |
| `IMAD_OP` | 4 | IMAD, IMUL, IMUL32I | IMAD32I |
| `FP16_OPS` | 9 | HADD2, HADD2_32I, HFMA2, HFMA2_32I, HMNMX2, HMUL2, HMUL2_32I, HSET2, HSETP2 | — |
| `FMALITE_OPS` | 4 | DADD, DFMA, DMUL, DSETP | — |
| `CLMAD_OP` | 1 | CLMAD | — |
| `HMMA_QMMA_OP` | 4 | HMMA, MXQMMA, OMMA, QMMA | — |
| `IMMA_OP` | 1 | IMMA | — |
| `DMMA_OP` | 1 | DMMA | — |

以下 4 类只在主表的 consumer 一侧出现：

| 集合 | 文件成员数 | 在 sm120.json 有同名变体 | 文件还列出、库中无同名变体 |
|---|---:|---|---|
| `MIO_FAST_OPS` | 56 | AL2P, ARRIVES, BREV, CCTLT, CGAERRBAR, ERRBAR, F2F, F2I, FCHK, FENCE, FLO, FOOTPRINT, FRND, GETLMEMBASE, I2F, LDC, LDGDEPBAR, LDGMC, LDTRAM, MATCH, MUFU, POPC, REDAS, SETCTAID, SETLMEMBASE, STAS, SUATOM, SULD, SUQUERY, SURED, SUST, SYNCS, TEX, TLD, TLD4, TMML, TTUCCTL, TTUCLOSE, TTUGO, TTULD, TTUMACROFUSE, TTUOPEN, TTUST, TXD, TXQ | F2F64, F2I64, FRND64, I2F64, IMADSP, SUCCTL, TEXS, TLD4S, TLDS, TXA, VILD |
| `MIO_SLOW_OPS` | 35 | ALD, AST, ATOM, ATOMG, ATOMS, B2R, BAR, CCTL, CCTLL, IPA, ISBERD, ISBEWR, LD, LDG, LDGSTS, LDL, LDS, LDSM, MEMBAR, MOVM, OUT, PIXLD, QSPC, R2B, REDG, REDS, S2R, SHFL, ST, STG, STL, STS, STSM | LDG_OLD, LD_OLD |
| `BRU_OPS` | 27 | ACQBULK, ACQSHMINIT, BMOV, BPT, BRA, BREAK, BRX, BRXU, BSSY, BSYNC, CALL, ELECT, ENDCOLLECTIVE, EXIT, JMP, JMX, JMXU, KILL, NANOSLEEP, NANOTRAP, PREEXIT, RET, RTT, WARPSYNC, YIELD | BSSY_OLD, KIL |
| `OP_R2UR` | 4 | CS2UR, R2UR, REDUX, S2UR | — |

`HMMA_QMMA_OP`、`IMMA_OP`、`DMMA_OP` 各占两个 consumer 列。一列匹配 Rc，另一列匹配 Ra/Rb/Re（HMMA_QMMA_OP 还含 Rh），因此 15 个不同的 consumer 集合对应 18 列。`OP_VIADD` 匹配 Ra/Rb，`OP_R2UR` 匹配 Ra。IMAD.LO/HI/WIDE 都按 IMAD 归类，主表没有按结果高低字另设集合。

第二张同名表只有一格。`MIO_CBU_OPS = MIO_FAST_OPS ∪ MIO_SLOW_OPS ∪ BRU_OPS`；`ALL_OPS` 等于上述 11 个 producer 类的并集再加 `MIO_CBU_OPS` 和 `UDP_OPS`（即文件定义的 `udp_pipe`）。该格对 Rd/Rd2 到 Ra/Rb/Rc/Re/Rh 给出 2。[UDP 成员](../../sm120_latencies.txt#L19) · [第二张表](../../sm120_latencies.txt#L190)

`FMALITE_OPS` 来自 `fma64lite_pipe − DMMA_OP − CLMAD_OP`；标量 FP32 的 FFMA/FADD/FMUL 则在 `FMAI_WITHOUT_VIADD`。同一 RAW 类可以包含多个实测执行管线，例如该 FMAI 类也包含 FMA Heavy 的 FSWZADD 和 IDP。[实测管线目录](scalar_math_pipe_catalog.md)

### GB202 上两个可以直接对齐的 fixed RAW 表项

sm_120 的 `TABLE_TRUE(GPR)` 按 producer 类和 consumer 类列出距离。普通
`IADD3 → IADD3` 落在 `FXU_WITHOUT_DUALALU` 对自身的表项（6），
`FFMA → FADD` 落在 `FMAI_WITHOUT_VIADD` 对自身的表项（4）。
两列都把 Ra/Rb/Rc 合在一起。[原表](../../sm120_latencies.txt)

在本地 RTX 5090（driver 615.71.10）上，先令目标寄存器保存 100，
再用 IADD3 写入 31，紧邻的 IADD3 将该操作数与 4、8 相加。
新值对应 43，旧值对应 112。对每个配置，在同一份 cubin 中用运行时
predicate 打开或关闭一条预热过的 LDG 和一串独立 FFMA，两者的目的寄存器
均与目标同 bank。两条 IADD3 的 PC、操作数和 stall 编码在这对测试中相同。

| producer 的编码 stall | 背景写关闭，读到新值 | 背景写开启，读到新值 |
|---:|---:|---:|
| 2 | 0/2400 | 0/2400 |
| 3 | 0/2400 | 0/2400 |
| 4 | 2400/2400 | 2400/2400 |
| 5 | 2400/2400 | 2400/2400 |
| 6 | 2400/2400 | 2400/2400 |

每格覆盖 4 个 FFMA 前缀长度、3 个依赖源槽、2 个目标 parity，以及另外
两个源同在目标 bank 或同在对侧 bank 的 2 种布局，每配置 50 次单 warp
launch。每次都校验了 32 个 lane 和延后读出的 producer 结果。gap 2、3
的每个样本都恰好得到旧值对应的 112。gap 4 的边界也与持续依赖链一致。
时钟包住整个前缀和两条 IADD3，单次结果不能定位到某一拍的旁路选择或
RF 写授权。[探针](../../tests/asm_construct/probe_iadd3_raw_pressure.py) ·
[逐配置直方图](data/iadd3_raw_pressure_5090.json.gz) ·
[持续依赖链](fixed_pipeline_issue_to_use_zh.md)

FFMA → FADD 的单 warp 写压力扫描在 gap 3 仅 6/10800 次读到新值，
gap 4 为 10800/10800。把最后一条 FFMA 的目的寄存器移到 LDG 所在
bank，可使等待 LDG scoreboard 的中位时刻推迟一拍，而 gap 4 的 FADD
仍全部正确。因此这条边的表值与实测边界吻合，IADD3 那条边则在表值
之前已有稳定窗口。现有观测可以用结果可用时刻与 consumer 采样时刻
解释，无法由这些数据判定同一内部相位下已经就绪的旁路会因写回仲裁
而失效。[FFMA 写竞争对照](rf_writeback_conflict.md#isolating-the-last-fixed-write)

建议 simulator 分别记录静态距离、各 consumer 的可见时刻及写回时刻：

```text
table_latency       # 编译器/静态调度约束元数据
forward_ready[event, consumer_class]
commit_ready[event, RF parity]
```

不要用其中任何一个字段替代另外两个。

## 13. FP64/CLMAD 不属于固定转发表

`DADD/DMUL/DFMA/DSETP/CLMAD` 虽然属于 scalar math 指令，但其后端是
redirectable、SM-wide shared service。isolated unsafe probes 中，dense
布局可在 nominal gap 16--20 看到结果，而 sparse/coarse 布局会延后到
48--56，CLMAD 还会出现非单调窗口。

因此它们必须建模为：

```text
subcore redirect/admission
    -> SM-wide FP64 service
    -> asynchronous completion
    -> scoreboard release
```

详情见 [`fp64_redirect_latency.md`](fp64_redirect_latency.md)。不得把 16 或
20 写入普通 fixed-forwarding latency table。

## 14. 推荐的初始 simulator 参数

在尚未实现所有 malformed-SASS payload 前，可采用以下 correctness-first
规则：

```text
普通 local fixed GPR isolated early bypass          2（phase-specific）
普通同指令 scalar 持续链（已测代表）                4
ALU ↔ FMA 混合持续链（已测代表）                    4 或 5，见 §4
普通 producer -> ALU Heavy 特殊 crossing           4
ALU-Heavy producer-class -> ALU Lite/FMA Lite       fine 3 / coarse 4
FMA-Heavy WIDE low -> Lite/FMA leaves               1
FMA-Heavy WIDE low -> ALU Heavy isolated final      2（持续链约 3 clocks）
FMA-Heavy WIDE low -> 下一条 IMAD.WIDE              7（真实 steady clocks）
FMA-Heavy WIDE high -> Lite/FMA/packed              4（真实 steady clocks）
FMA-Heavy WIDE high -> ALU Heavy                    5（真实 steady clocks）
IMAD.HI result -> 下一条 HI 的 Rc.high              4（真实 steady clocks）
IMAD.HI result -> 下一条 HI 的 Ra                   9（真实 steady clocks）
local predicate selector/read                       4
ALU-Heavy arithmetic predicate -> P2R               2
PLOP3 -> 普通带源 fixed consumer guard              5
PLOP3 -> FMA-Heavy / source-less MOV32I guard        12
CBU predicate                                       12（尚待同法复核）
fixed INT address -> MIO late collector issue gap   1
fixed FMA/HADD2 -> R2UR input issue gap              3（IADD3 为 2）
UDP ALU -> UDP                                       2
UDP ALU -> GPR scalar consumer                      3
UDP ALU -> MIO UR-offset                            4
fixed-result RF commit                              独立事件，绝对拍数未知
FP64/CLMAD                                           queue/service/scoreboard event
```

ALU → IMAD.LO 的 30 个原向量及代表性持续链见 §4，全部 30 个 producer 的运行时输入复核见[运行时向量与持续链复核](scalar_gpr_raw_recheck_zh.md)。其余 IMAD 模式、源值和布局仍需独立测量。

