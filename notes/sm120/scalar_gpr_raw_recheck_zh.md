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

## VIADD 的 GPR 转发域

寄存器形式的 `VIADD.U32` 与 `IADD` 的双向 RAW 边界逐格一致。下面是 RTX 5090 上单个完整 warp 的持续链，数值为 producer 上首个持续正确的编码 stall。每次执行 256 对指令，反向回边固定 stall 8，两个方向的 yield 位均置 1。

| 另一端的指令 | VIADD → 另一端 Ra | 另一端 → VIADD.Ra | 另一端 → VIADD.Rb |
|---|---:|---:|---:|
| VIADD.U32 | 4 | 4 | 4 |
| IADD（ALU Lite） | 4 | 4 | 4 |
| FADD、FFMA（FMA Lite） | 4 | 4 | 4 |
| IMAD.LO（FMA Heavy） | 4 | 4 | 4 |
| HADD2（packed FP） | 4 | 4 | 4 |
| IADD3（ALU Heavy） | 5 | 5 | 5 |

用 `IADD` 替换被测边上的 `VIADD`，并保持源槽、PC 和寄存器号一致，各阈值均复现。每条边、每个槽位、每个 gap 合计测两种寄存器奇偶布局 × 四个 PC 偏移 × 8 次。边界处均为 64/64 次全 warp 正确，前一档为 0/64；切断被测 RAW 后改读同奇偶性的独立 GPR，gap 1–8 全对。两个自依赖 `VIADD → VIADD`、`IADD3 → IADD3` 的门槛均为 4，两个交叉方向均为 5。因此多出的一个 gap 与两个端点的组合有关。ALU Lite、FMA Lite 和 FMA Heavy 之间在此尺度上没有可分辨的亲疏，物理 bypass 或 result queue 的共享方式仍有多种解释。[探针](../../tests/asm_construct/probe_viadd_raw_domain.py) · [持续链原始数据，41,984 次 launch](data/viadd_raw_chain_5090.json.gz)

`TABLE_TRUE(GPR)` 对 `VIADD → VIADD` 和 `VIADD → IADD` 填 5，对 `IADD → VIADD` 填 6，这三条边在上述负载均为 4。静态分类单列 `OP_VIADD`，当前实测的 GPR RAW 时序仍可用与 `IADD` 相同的一组边描述。[sm120 延迟表](../../sm120_latencies.txt#L108)

孤立指令对每次运行一个 active lane，同一次 launch 顺序写出早读结果、充分等待后的 producer 结果和重算的 consumer 结果。两个运行时输入各测 8 次，后两项逐次与软件参考值核对。

孤立窗口中，`VIADD.U32` 与 `IADD`、`FADD`、`FFMA`、`IMAD.LO`、`HADD2` 双向均从名义 gap 2 起正确。与 `IADD3` 双向都是 fine 布局从 3 起正确、coarse 布局从 4 起正确。让 VIADD 从 Ra 或 Rb 接收依赖得到相同边界。取负 Rb、`S16x2.ISAT`、`U8x4.ISAT` 另测了 `IADD`、`IADD3`、`IMAD.LO` 三组双向边，饱和输入实际触发钳位，三个变体均复现普通 U32 的分布。每个布局在边界处 16/16 正确，前一档 0/16。孤立窗口固定 producer stall 1，然后插入 NOP，其 gap 和持续链直接编码的 stall 分别统计。[孤立指令对原始读数](data/viadd_raw_isolated_5090.json.gz)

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

## 两个不同消费者能否在同一拍收到两个结果

在一个 SMSP 上只运行一个完整 warp。每组保留四条指令。F 是生成浮点结果的 FFMA，H 是生成另一整数结果的 IMAD.LO。x 是以 F 的结果为 Ra 或 Rc 的另一条 IMAD.LO，y 是以 H 的结果为 Ra 的寄存器型 IADD（ALU Lite）。H 和 x 是 FMA Heavy 上两条不同的指令。四种对照保持 FU、目标寄存器、stall 和指令次序相同，独立切换 x/y 是读取新产生的字，还是从同奇偶性的另一寄存器读取提前备好的相同位模式。每组使用不同目标，先把两个 producer 的目标写成不同的旧值。CS2R 包围整个展开块，块后检查两个 producer 及两个 consumer 的全部 32 个 lane。

第一轮扫描两种 producer 次序、两种 consumer 次序、六种中间 stall、两种 x 源槽与四种 producer 目标奇偶组合，共 192 组。104 组在两个单边对照中分别全对，双边打开后这 104 组也全对，其余 88 组双边均未全对。每种对照 24 次，每次连续 8 组四指令。在 104 组通过的排布中，四个对照的最短块时间全部一致，中位数在其中 102 组一致。[原始数据](data/dual_handoff_grid_5090.json.gz)

第二轮固定两条 producer→consumer 的编码间距分别为 4 或 5，保持每组总编码间距为 10，再把 H 和 y 一起相对 F 和 x 移动 ±1、±2、±3 个编码周期。排除两条指令需在同一 issue slot 发射的排布，得到 22 种时序。乘四种奇偶和两种源槽共 176 组。此轮对照也逐组轮换已稳定的参考源寄存器。下表选两个 producer 都写偶寄存器、x 从 Ra 读的例子，H 的相位相对于 F。四个计时按无依赖、只启用 F→x、只启用 H→y、两边均启用排列。

| F→x / H→y 编码 gap | H 相位 | 双边打开时顺序 | 双边均正确的 launches | 8 组的中位 clocks，四种对照 |
|---|---:|---|---:|---|
| 4 / 4 | −1 | H F y x | 20/20 | 90 / 90 / 90 / 90 |
| 4 / 4 | +1 | F H x y | 0/20 | 81 / 81 / 81 / 81 |
| 4 / 4 | +2 | F H x y | 20/20 | 81 / 81 / 81 / 81 |
| 5 / 5 | +1 | F H x y | 20/20 | 81 / 81 / 81 / 81 |

176 组中，160 组单边分别全对、双边也全对。剩余 16 组的 H→y 在单独启用时就会早读，双边打开时仍是这一条边出错。逐组比较，四个对照的最短块时间在全部 176 组中一致，中位时间在 152 组一致；原始直方图保留长尾。上表 4/4、相位 +1 的失败例子也有相同计时，说明只计时会漏掉取错值。[相位扫描](data/dual_handoff_phase_5090.json.gz)

复测 ±1 相位，改变展开长度（8/16）和首个时钟指令的 PC（插 0/1 个 NOP），限 x 从 Ra 读、EE/EO 布局。48 组的四个对照各跑 32 次；40 组单边分别全对、双边全对，其余 8 组仍是 H→y 单边即失败。各组的四个计时中位数一致。上表 5/5、相位 +1 的 EE 排布在原 PC 下，双边打开时 8 次展开全部为 81 clocks，16 次展开全部为 161 clocks，增量恰为每组 10 clocks。[展开长度及 PC 复测](data/dual_handoff_repeat_5090.json.gz)

本测量约束的是同一 warp 内两个不同 FU 消费者在相近发射位置的有效 RAW。两个消费者排在相邻的编码 issue slot 时都能取对，包括两个 producer 目的字同为偶数的情况。计时器不能定位 FU 输入锁存的采样沿，也没有标记数据来自 RF 或 bypass。即使两个 FU 在某拍同时使用两个不同的值，其中之一也可能早一拍进入操作数锁存。逐拍复用一条结果总线、按 parity 分路、两个局部旁路都仍与上述现象相容。此前测得的同 parity 多 tag 额外开销针对一条指令的多个源槽，不能换算成两个不同 FU 的同拍接收能力。[单消费者的多源带宽](gb202_compute_pipelines.md#effective-bandwidth-of-the-fixed-result-bypass)

复现此次双消费者探针，固定 CUDA 可见设备为 RTX 5090：

```bash
p=tests/asm_construct/probe_fixed_dual_handoff.py
python3 "$p" --orders FHxy HFxy FHyx HFyx --layouts EE EO OE OO --slots a c --middle 1 2 3 4 5 7 --reps 24 --output /tmp/grid.json.gz
python3 "$p" --phase-scan --unique --layouts EE EO OE OO --slots a c --reps 20 --output /tmp/phase.json.gz
python3 "$p" --phase-scan --unique --frames 8 16 --layouts EE EO --slots a --phases -1 1 --pad 0 1 --reps 32 --output /tmp/repeat.json.gz
```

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

## cuBLAS 重调度与 64 位加法对照

RTX 5090，驱动 615.71.10，CUDA 13.4，cuBLAS 13.7。固定指令顺序和物理寄存器，剥除原控制字后重新求解。以同一段 SASS 在默认配置下的解为基线。下表的 stall 差是从入口到最后一条 EXIT 的静态编码总和，没有按执行次数加权。

| 配置 | FP32 small-N GEMM | BF16 batched GEMM |
|---|---|---|
| 将域内 4、域间 5 外推至较宽的 mnemonic 名单 | −15，21/21 通过 | −74，第一个用例错 |
| 只选 IADD3、IADD、VIADD、FADD、FFMA、IMAD.LO | −2，21/21 通过 | −25，第一个用例错 |
| 上一行两端都再要求 IDEST_SIZE=32 | 未单测 | −9，同一错值 |
| 上一行的 IADD 再限于寄存器型 `iadd_noimm__RRR_RRR` | −2，21/21 通过 | −7，9/9 通过 |

在最后一组实验中，FP32 首条低于默认要求的路径是 IMAD.Rd → IMAD.Rc（6 → 4），BF16 是 IMAD.Rd → IMAD.Rc（6 → 5）。两者分别检查 107,160 和 34,221 个 FP32 输出。通过的输入包括不同形状和 alpha/beta，以及 host/device scalar；各 probe 同时运行原提取镜像、cuBLAS 和改写输出 store 的对照镜像。

BF16 的第一个失败输入是 11×11×11、batch 17、alpha=1、beta=0，输出字 110 从 7.25 变为 12.578125。在第二行的 30 个差异位置中，每次仅把一处控制字移植到默认解，只有第 83 条（PC 0x530，从 0 编号）复现该错。其 scoreboard 等待始终是 {0}。单点扫描中，stall=2 时 END_GROUP=0/1 都错；stall=3、4、5 时两种 END_GROUP 都通过该用例。

| 指令号 | 指令（略去默认操作数） | 默认 stall | 单点复现 stall |
|---:|---|---:|---:|
| 81 | IADD R12, R22, R13 | 1 | 1 |
| 82 | IMAD R22, R23, 0x20, R22 | 1 | 1 |
| 83 | ISETP，等待 SB0 | 4 | 2 |
| 84 | IADD R11, R12, 0x1 | 1 | 1 |
| 85 | IADD R7, R12, 0x2 | 1 | 1 |

改变 83 同时改变多条指令的相对发射距离。81 → 84 的编码 gap 从 6 变成 4，81 → 85 从 7 变成 5；这些加法的目的和相关源均为 32 位。单点结果定位到等待的位置，无法单独判定是哪个 consumer 或硬件阶段产生了错值。

另测寄存器型 IADD → IADD 和 IADD.64 → IADD.64 的持续链。每次执行 128 对，反向边 stall 8。64 位每步加 0x1ffffffff，低字在每一步都进位，高低字分别运行和校验。两种宽度在 gap 3 均为 0/16 次整 warp 正确，在 4、5、6、8 均为 16/16（4 个 PC 偏移 × 4 次）；64 位的高低字各自满足该结果。此结论限于这两种寄存器形式与布局。[对照探针](../../tests/asm_construct/probe_iadd_width_raw.py)

上表保留了早期按转发域整体缩短 gap 的实验结果。现用的[逐边规则库](../../assembler/latencies/sm120.raw-gap-rules.json)在同一组 FP32 和 BF16 用例上分别通过 21/21 和 9/9，两者到 EXIT 的静态 stall 总和相对默认表均相差 0。下面的命令复现逐边规则库的结果和独立的位宽探针。

```bash
profile=assembler/latencies/sm120.raw-gap-rules.json
python3 tests/asm_construct/probe_cublas_gemm_schedule.py --latency-profile "$profile"
python3 tests/asm_construct/probe_cublas_bf16_schedule.py --latency-profile "$profile"
python3 tests/asm_construct/probe_iadd_width_raw.py
```

## 同一转发域内插入一条独立指令

RTX 5090，驱动 615.71.10。ALU Lite、FMA Lite、FMA Heavy 分别取寄存器型 IADD、FFMA、IMAD.LO，测全部 9 个有向配对。单 warp 每次做 256 对计算，producer 写 R40，consumer 从 Ra 读 R40、写 R50，下一对从 R50 继续；两端各令同一个 32 位字精确加一。回边 stall 8。中间可留空、插 NOP，或插一条读独立源、写 R44 的算术指令。替换 NOP 和算术指令时，三个 PC、寄存器布局和控制字保持一致。切断 RAW 的对照将 consumer 改读同 parity 的 R42。

下表按总编码 gap 分组。分子为最终 32 个 lane 全对的 launch 数。每个设置计 4 次，不含第 1 次预热。扫描两个起始 PC、三种插入位置（首段 1、总 gap 整除 2 或总 gap−1，去重），短 stall 的 END_GROUP 取 0 和 1。背靠背的 producer 直接编码整个 gap。4212 个设置，16848 次计入统计的 launch；8424 次切断依赖的对照均正确。

| producer / consumer | 中间指令 | gap 3 | gap 4 | gap 5、6、8（每档） |
|---|---|---:|---:|---:|
| 同 FU | 紧邻 | 0/24 | 24/24 | 24/24 |
| 不同 FU，同域 | 紧邻 | 0/48 | 48/48 | 48/48 |
| 同 FU | 同 FU | 88/96 | 144/144 | 144/144 |
| 同 FU | 域内其他 FU | 184/192 | 288/288 | 288/288 |
| 不同 FU，同域 | producer 的 FU | 184/192 | 288/288 | 288/288 |
| 不同 FU，同域 | consumer 的 FU | 176/192 | 288/288 | 288/288 |

在 gap 3、两段 stall 都不置 END_GROUP 时，分配为 1+2 的所有算术插入均通过。改为 2+1 后得到下表，每格汇总三个 producer、两个 PC 和四次 launch。若两段均置 END_GROUP，则插 NOP 和算术指令都通过了 gap 3。所有 NOP 对照在 gap 4 及以上均通过。

| consumer | 插 NOP | 插 IADD | 插 FFMA | 插 IMAD.LO |
|---|---:|---:|---:|---:|
| IADD | 0/24 | 0/24 | 24/24 | 0/24 |
| FFMA | 0/24 | 24/24 | 24/24 | 24/24 |
| IMAD.LO | 0/24 | 24/24 | 24/24 | 24/24 |

例如 IMAD.LO → IADD 在 2+1 排布下，插入三种算术指令时各次循环总时钟在 pad 0 都是 3583，在 pad 1 都是 3568，但仅插 FFMA 能得到正确结果。计时覆盖整个循环，无法定位单个采样拍。测到的差异与中间指令、consumer 和编码相位相关。这些寄存器型 Ra 链未出现插入同 FU 写者就普遍多需 1–2 拍的现象，结果也不能定位物理转发来源。

复现：`python3 tests/asm_construct/probe_scalar_raw_interposer.py --output /tmp/interposer.json.gz`。[探针](../../tests/asm_construct/probe_scalar_raw_interposer.py) · [逐设置时钟、返回字和失败 lane 掩码](data/scalar_raw_interposer_5090.json.gz)

## 同域 RAW 中间插入两条独立指令

同一台 RTX 5090、相同的 9 个寄存器型 producer → consumer 配对和 Ra 依赖。两条中间指令分别从 NOP、IADD、FFMA、IMAD.LO 中选择，共 16 种有序组合。算术指令各写 R44 和 R46，彼此及与被测边均无数据依赖。在相同总编码 gap 下替换或交换中间的指令，固定三个 stall 字段与 PC。gap 3、4、5 穷举三段正整数分配，gap 6 测 2+2+2，gap 8 测 2+3+3。每组覆盖两个起始 PC 和两种短 stall 的 END_GROUP 设置；每次 256 个依赖对，逐 lane 校验。13,824 个设置，共 55,296 次计入统计的 launch；切断 RAW 的 27,648 次全部正确。

| 中间两条（按种类汇总） | gap 3 | gap 4 | gap 5 | gap 6 | gap 8 |
|---|---:|---:|---:|---:|---:|
| 两条算术 | 1296/1296 | 3888/3888 | 7776/7776 | 1296/1296 | 1296/1296 |
| 一条算术、一条 NOP | 816/864 | 2592/2592 | 5184/5184 | 864/864 | 864/864 |
| 两条 NOP | 72/144 | 432/432 | 864/864 | 144/144 | 144/144 |

gap 3 固定 1+1+1。前三条都置 END_GROUP 时所有组合全对。三条都不置时，两条 NOP 对所有端点均错；两条算术对所有端点均对。混合组的错值只出现在 consumer 为 IADD 且中间顺序为 NOP → IADD 或 NOP → IMAD.LO。反序各自 24/24 正确，原序各 0/24。NOP → FFMA 也为 24/24 正确（均汇总三个 producer）。gap 4 及以上各组合均通过；在本探针里，同 FU 后插两条同 FU 写者并不要求增加编码 gap。

时钟显示插入的工作量会拉长循环，也显示时钟总数相同的排布仍可能有不同结果。以 IMAD.LO → IADD、gap 3、短 stall 不置 END_GROUP、pad 1 为例：两条 NOP 用 3312 clocks，全部 lane 错；两条算术的九种组合均为 4080 clocks，全部 lane 对。NOP → IMAD.LO 和 IMAD.LO → NOP 都是 3568 clocks，前者四次均全部 lane 错，后者四次均全部 lane 对。由此可以比较相同编码下的结果可见性，但不能从循环时钟反推每条指令的实际发射拍或确定物理旁路来源。

复现：`python3 tests/asm_construct/probe_scalar_raw_interposer.py --two-fillers --output /tmp/two-fillers.json.gz`。[探针](../../tests/asm_construct/probe_scalar_raw_interposer.py) · [逐设置时钟、返回字和失败 lane 掩码](data/scalar_raw_two_interposers_5090.json.gz)

## 将中间的 NOP 替换成 ALU Heavy 或 MIO 指令

RTX 5090、驱动 615.71.10。对上述单槽和双槽实验重跑 NOP 对照，并用 ALU Heavy 的 `IADD3 Rd,R62,R64,RZ` 或 MIO 的 `BREV Rd,R62` 替换每条中间 NOP。端点仍是 IADD、FFMA、IMAD.LO 的全部九个有向配对，consumer 从 Ra 读数。双槽时，替换两条 NOP，或替换位于三种标量算术指令前后的一条 NOP。不同变体保持各 PC、源寄存器、stall、END_GROUP 及两个起始偏移一致。`BREV` 不访存，但有异步写回；各对照的填充指令都轮换偶数目的寄存器。每 16 个依赖对内不复用目的寄存器，BREV 均 claim SB3，最后一个 consumer 之后才 wait SB3。循环时钟包含这次等待。重跑 NOP 的正确次数与原单槽和双槽数据在重叠设置中逐项一致。

下表是总编码 gap 3，producer 和填充指令均不置 END_GROUP 时，最终 32 个 lane 全对的次数。S 是被替换的槽；X 是三种标量 FU 中任一独立指令，箭头仅表示顺序。

| 布局 | S = NOP | S = IADD3 | S = BREV |
|---|---:|---:|---:|
| 单槽 S，stall 分配 1+2 | 0/72 | 72/72 | 39/72 |
| 单槽 S，stall 分配 2+1 | 0/72 | 72/72 | 0/72 |
| 双槽 S → S，1+1+1 | 0/72 | 72/72 | 44/72 |
| 双槽 S → X，1+1+1 | 168/216 | 216/216 | 216/216 |
| 双槽 X → S，1+1+1 | 216/216 | 216/216 | 216/216 |

上述各行若短 stall 均置 END_GROUP，所有组合通过。总编码 gap 4（双槽三种拆分）、5、6、8 的全部受测设置也通过。首轮断开 Ra 依赖的对照共 27,216 次，全部正确。单槽和双槽的 gap 3 均出现了无 NOP 的失败，尤其是仅一条 BREV 的 2+1 在三个 consumer 上各为 0/24。

在此前的 IMAD.LO → IADD 反例中（1+1+1、短 stall 不置 END_GROUP、pad 1），中间为 NOP → IMAD.LO 和 IMAD.LO → NOP 时，4 次各是 0/4 和 4/4，循环都为 3568 clocks。用 IADD3 替换 NOP 后，两种顺序都是 4/4、4080 clocks；用 BREV 替换后均为 4/4，分别是 3920 和 3712 clocks。循环时钟不是被测边的物理发射间距；这些差异限制了从返回值推断 result queue 路径的能力。

双 BREV 另在每个设置重复 32 次。gap 3、短 stall 不置 END_GROUP 时，pad 0 为 261/288，pad 1 为 273/288；两个偏移都能出错。相同设置置 END_GROUP 则为 576/576。首轮四次采样的 pad 1 曾为 36/36，重复后即可观察到失败，所以不能把某个偏移视为稳定安全，也不能把短扫描的通过比例视作固定失效率。

复现以上两组与双 BREV 的 32 次重复复核：

```bash
probe=tests/asm_construct/probe_scalar_raw_interposer.py
python3 "$probe" --replace-nops --output /tmp/single.json.gz
python3 "$probe" --replace-nops --two-fillers --output /tmp/double.json.gz
python3 "$probe" --replace-nops --two-fillers --only-fillers BREV,BREV --reps 32 --output /tmp/brev.json.gz
```

[单槽原始数据](data/scalar_raw_replace_single_nop_5090.json.gz) · [双槽原始数据](data/scalar_raw_replace_nops_5090.json.gz) · [双 BREV 复核](data/scalar_raw_double_brev_5090.json.gz) · [探针](../../tests/asm_construct/probe_scalar_raw_interposer.py)
