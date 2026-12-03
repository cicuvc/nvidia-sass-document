# GB202 标量 FU 间 GPR 转发复核

RTX 5090，sm_120，驱动 615.71.10。复核对象是 ALU Lite、ALU Heavy、FMA Lite、FMA Heavy、coupled packed FP 之间此前记录的固定 GPR RAW，以及 HI/WIDE 的高低字。孤立窗口以消费者实际读到的最终值计；持续链另测。全部原始返回字、长间隔对照和计数保存在文末链接中。

## 孤立指令对

表中给出两个运行时输入都能得到最终值、且直至 gap 8 持续正确的最小名义 gap。每条指令的 gap 12 另作参照。每项 6 个有效 launch，一个 active lane。fine 使用多个 stall-1 NOP，coarse 尽量合并 NOP。两种布局的边界不同时写作 fine/coarse。四个标量 consumer 的依赖输入均为 Ra，另测 packed consumer 和 ALU 到 IMAD 的其他源槽。

| producer 结果 | MOV | IADD3 | FADD | IMAD.LO | HADD2 |
|---|---:|---:|---:|---:|---:|
| ALU Heavy，22 种 GPR producer | 3/4 | 2 | 3/4 | 3/4 | 3/4 |
| ALU Lite，8 种 GPR producer | 2 | 3/4¹ | 2 | 2 | 2 |
| FMA Lite，10 种普通/窄精度形式 | 2 | 3/4 | 2 | 2 | 2 |
| FMA Heavy，6 种普通 32-bit 结果（含 FSWZADD） | 2 | 3/4 | 2 | 2 | 2 |
| packed FP，8 种形式² | 2 | 3/4 | 2 | 2 | 2 |
| IMAD.WIDE / IMUL32I.WIDE low | 1 | 2 | 1 | 1 | 1 |
| IMAD.WIDE / IMUL32I.WIDE high、IMAD.HI | 2 | 3/4 | 2 | 2 | 2 |

¹ 对 SEL/FSEL，旧 PT 形式固定选择 Ra，gap 2 已给出该值。固定两个不同 GPR，改由 P0 在同一 cubin 中选择时，gap 2 的 IADD3 在两种谓词状态均读到 Ra。把选择 Rb 的情况也计入，边界为 3/4。MOV 等复制型指令只能判定消费者的值是否正确。

² 三种 packed 32I 旧探针的两个半字立即数均为零。额外使用非零立即数（每半字 2.0）区分复制输入、常零和运算结果。其余指令沿用原操作形式。ALU → IMAD 另测将结果放入 Rb 或 Rc 的保位读法；8 条 ALU Lite 均为 2，22 条 ALU Heavy 均为 3/4。这补全了上一轮仅对 7 条指令使用变化输入的对照。

### 哪些旧值为什么要改

- **IADD3 → FADD** 的旧向量使用另外两个加数为零，原指令体在 gap 2 仍能复现正确位模式。只换输入后，Ra 为 `0x3e123415`、最终和为 `0x3e123720`，gap 2 的 FADD 得到前者。相同方法消除了旧表中按 mnemonic 区分的若干 ALU Heavy 快速边，包括正数 IABS → MOV、移位零位的 SHL → FADD。
- **FADD / FFMA → IADD3** 的旧表曾给出 2。这两条边本次用原指令体、旧输入就测得 3/4；在运行时换向量后同样是 3/4。原始二进制容器和驱动环境与早期记录不同，早期差异的具体来源尚未定位。
- **FSWZADD、普通 packed FP → IADD3** 的旧向量也可使 Ra 与最终值相等。packed HADD2 的一个新输入为 Ra=`0x3c003800`，最终结果为 `0x42004000`，coarse gap 2 读到 Ra，gap 4 得到最终结果。
- **FHADD/FHFMA → IADD3** 原先把早读值解释成格式化前的半精度结果。F16 模式给 Ra 的高半字加上标记后，coarse gap 2/3 实际读出完整的 `0x35553a00` 或 `0x42103a00`。固定 Ra，只改另一个输入，FHADD 的最终 FP32 又可在 `0x3fa00000` 与 `0x3f800000` 之间切换，早读值仍等于 Ra。两个高位标记 × 两个算术结果，每种 24/24，BF16 和 FHFMA 也保留完整 Ra。图中的局部 mux 因而只需要能接到原始 Ra；探针无法定位是哪一级导线。
- **WIDE.low** 的早期窗口可复现，它与普通 32-bit 结果有独立的时序。WIDE.high 和 HI 呈普通 FMA Heavy 的消费者分布。

## 持续依赖链

下表为首个持续正确的**编码 gap**。所有依赖进消费者 Ra，反向 consumer → 下一 producer 固定 stall 8。用 FP32 1.0 附近同时适于整数、FP32 和两个 FP16 半字的位模式，每条指令令 32-bit 字精确加一，256 对指令应累计 512。每种设置有同 parity 的独立源对照。每格、每个 gap 测四个 PC 偏移，各 8 次；分别运行一个 active lane 及整个 warp，后者在计时结束后分别写回并检查全部 32 个 lane。

![RTX 5090 持续 RAW 链的最小编码 gap，按执行管线排列。IADD3 与其余五条指令之间双向均为 5，其余为 4。](gb202_scalar_raw_matrix.svg)

| producer ↓ / consumer → | IADD | IADD3 | FADD | FFMA | IMAD.LO | HADD2 |
|---|---:|---:|---:|---:|---:|---:|
| IADD | 4 | 5 | 4 | 4 | 4 | 4 |
| IADD3 | 5 | 4 | 5 | 5 | 5 | 5 |
| FADD | 4 | 5 | 4 | 4 | 4 | 4 |
| FFMA | 4 | 5 | 4 | 4 | 4 | 4 |
| IMAD.LO | 4 | 5 | 4 | 4 | 4 | 4 |
| HADD2 | 4 | 5 | 4 | 4 | 4 | 4 |

两种 active mask 的 36 格完全一致，每轮各自在边界前一档 0/32、边界 32/32，独立对照全部正确。在这组实现中，“跨入或跨出 IADD3 多一个编码 gap”足以描述差异。表中没有单独的旁路传输时间测点。

另外重放了旧持续链的 SASS 主体，保留其原有的操作数和回边。64/128 指令块中位耗时外推得到普通 IADD/IADD3/FADD/FFMA/FMUL/IMAD.LO/HADD2 的持续正确间隔约 4.00 clocks/op。WIDE.low → 下一 WIDE.Ra 约 7.00，HI → 下一 HI.Rc.high 约 4.00，二者的正确编码 gap 从 2 起。HI → 下一 HI.Ra 从编码 gap 4 起正确，按 8/20 条块外推约 9.00 clocks/op。旧 WIDE 跨指令链的 low 到 IADD/FADD/IMAD.LO/HADD2 仍为 gap 1，到 IADD3/LEA 为 3；high 的对应 gap 为 4 和 5。跨指令链的时钟包含反向 stall，不用于估算单条导线的延迟。

## 可分离的跨 FU 代价

令 A 为 IADD3，B 为 FADD。持续链正确性门槛满足 AA=BB=4，AB=BA=5。若门槛仅是 producer 常数加 consumer 常数，交叉差 AB+BA−AA−BB 应为零；实测为 2 个编码 gap 单位。对称建模时可以把每个跨类方向相对同类基线记为 +1。该差值约束这两个端点的组合，无法在仲裁、转发数据传播和消费者采样相位之间分配，也不能从同类基线直接读出 FU 的算术级数。

在 RTX 5090 上另以 A、B 等量的闭合依赖链验证等待的位置。重复执行连续 k 条 A、k 条 B 的块。所有依赖都在 Ra，计算保持精确的逐位 +1。普通边设 stall 4，跨类边设 5；对照把相同数量的 stall 5 整体后移一条指令。每个设置使用 32/64 条展开、4 个 PC 偏移、各 12 次有效 launch，完整 warp 逐 lane 校验。计时用两个展开长度的中位时钟差除以新增的动态指令数（16 轮 × 32 条）。

| 每组同类指令数 k | stall 5 放在跨类边：正确 / launches | clocks/op | 同样的 stall 5 后移一条：正确 / launches | clocks/op |
|---:|---:|---:|---:|---:|
| 1 | 96/96 | 5.000 | 与原排布相同 | 5.000 |
| 2 | 96/96 | 4.500 | 0/96 | 4.500 |
| 4 | 96/96 | 4.250 | 0/96 | 4.250 |
| 8 | 96/96 | 4.125 | 0/96 | 4.125 |

每种 k 下统一 stall 4 的依赖链均为 0/96，统一 stall 5 均为 96/96。同 parity 独立源对照全部正确。测得的时钟开销来自编入指令的 stall；正确性对照说明这段等待必须覆盖被测跨类边。尚无对 FU 输入锁存、结果 valid、消费者采样三个内部事件的独立时间戳。[探针](../../tests/asm_construct/probe_scalar_raw_crossings.py) · [2,880 次 launch 的结果与时钟](data/scalar_gpr_recheck_5090/crossings.json.gz)

## 复现和数据

直接运行原同指令链探针时，本机宿主进程发生段错误，触发位置未定位。复核使用 ptxas 生成的原生 sm_120 外壳装入同一 SASS 指令体，调整参数定位和末端 EXIT。原指令体、保留旧输入的读回对照、同一 cubin 内更换输入的结果分开保存。对新向量每次都回读已稳定的目标字，并以相同消费者在长延迟后的输出作为对照，包括可能改变位模式的 FP 运算。校准检查每个 gap 的两个延后读数与 gap 12 一致。寄存器号及源槽按探针固定；对未覆盖的指令形式、拥塞和 bank 布局没有作最坏情况推断。

| 探针模式 | 有效 launches | 原始数据 |
|---|---:|---|
| 原始指令体，旧输入 | 25,440 | [original.json.gz](data/scalar_gpr_recheck_5090/original.json.gz) |
| 59 个 producer 结果形式，包含高低字、旧/新向量与 32I 立即数对照 | 147,900 | [vector.json.gz](data/scalar_gpr_recheck_5090/vector.json.gz) |
| 切换选择谓词及跟踪 Ra 的高位标记 | 13,440 | [focus.json.gz](data/scalar_gpr_recheck_5090/focus.json.gz) |
| 旧同指令链、WIDE/HI 跨指令及源槽 | 5,568 | [chain.json.gz](data/scalar_gpr_recheck_5090/chain.json.gz) |
| 36 组持续链，一个 active lane / 全 warp | 18,432 / 18,432 | [mixed.json.gz](data/scalar_gpr_recheck_5090/mixed.json.gz) · [mixed_warp.json.gz](data/scalar_gpr_recheck_5090/mixed_warp.json.gz) |

```bash
export CUDA_VISIBLE_DEVICES=GPU-1649e0c9-dd89-4096-0096-67fa384dfb83
p=tests/asm_construct/probe_scalar_raw_vector_recheck.py
python3 "$p" --original --output /tmp/original.json.gz
python3 "$p" --output /tmp/vector.json.gz
python3 "$p" --focus --reps 24 --output /tmp/focus.json.gz
p=tests/asm_construct/probe_scalar_raw_chain_recheck.py
python3 "$p" --output /tmp/chain.json.gz
python3 "$p" --mixed --output /tmp/mixed.json.gz
python3 "$p" --mixed --full-warp --output /tmp/mixed_warp.json.gz
```
