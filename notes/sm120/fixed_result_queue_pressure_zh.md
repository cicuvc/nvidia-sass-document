# 用 RF 写竞争探测 GB202 的 fixed result queue

RTX 5090，驱动 615.71.10。把多条 LDG 的返回与密集 FFMA/IMAD 放在同一 RF bank，可以让 fixed 突发之后的无等待时钟采样稳定推迟 4 拍。将写压力在两个 FU 间重新分配，尚未找到可归因于某个 FU 队列耗尽的容量拐点。五组实验共 43,200 次有效 launch，每次一个完整 warp，独立地址回读、核对所有 32 个 lane 的时间戳与目标寄存器最终值。[探针](../../tests/asm_construct/probe_fixed_result_queue_pressure.py)

## 可重复的写压力

在同一个 warp 内执行以下序列。每条 LDG 从该 warp 所有 lane 共用的地址读取一个不同的 32-bit 字，目标寄存器互异且 parity 相同。先读一次相同地址以预热。正式的 K 条 LDG 共用 SB4。FFMA/IMAD 都只读已稳定的 R24、R25、R26，编码 W1、三源 reuse，无 RAW 依赖。各时钟取 SR_CLOCKLO。

```text
T0 = CS2R
K × LDG.32 → 同一 bank 的 K 个不同 GPR，均置 wr=SB4
24 × NOP W1
24 条独立标量指令，全部写 LDG 所在 bank，或全部写对侧 bank
Tfixed = CS2R                 无 req
Twait  = CS2R                 req={4}，K=0 时无 req
延迟读回 LDG 和标量结果
```

下表是 96 次复测的中位数，单位为 SM 时钟，从同一个 T0 算起。把 LDG bank 从 even 镜像到 odd，表中各格完全复现。对于全 FFMA、交替和全 IMAD 三种主体，另逐字核对了计时窗口的编码：同/异 bank 两份代码的 PC 相同，仅 24 条标量指令的 Rd 最低位不同。初扫让标量目的寄存器以 16 条为周期轮换，后面的交接实验另用全部互异的寄存器。

| K | 24 条标量指令 | 同 bank，Tfixed / Twait | 异 bank，Tfixed / Twait |
|---:|---|---:|---:|
| 0 | FFMA 或 FFMA/IMAD 交替 | 49 / 50 | 49 / 50 |
| 6 | FFMA 或 FFMA/IMAD 交替 | 66 / 75 | 62 / 63 |
| 12 | 全 FFMA | 90 / 99 | 86 / 87 |
| 12 | 12 FFMA + 12 IMAD，逐条交替 | 90 / 99 | 86 / 87 |
| 12 | 23 FFMA + 末条 IMAD | 90 / 99 | 86 / 87 |
| 12 | 全 IMAD | 109 / 110 | 109 / 110 |

K=12 的交替组中，四个 bank 组合的主峰各占 93/96。复测前的 12 次小样本扫描也给出相同中位数。只等待 MIO 的端点会混入 LDG 自身被延迟写回的影响；这里即使在无 req 的 Tfixed 也看到了差异。Tfixed 包含 CS2R 本身的调度与此前指令的反压，不能据此定位哪条标量指令被挡住。纯 IMAD 的较低发射速率给写回留出了空隙。K=1 的广扫有明显的长延迟和多峰，未用它估计槽数或返回对齐。[广扫的联合直方图](data/result_queue_ldg_5090.json.gz) · [96 次复测](data/result_queue_ldg_focus_5090.json.gz)

## 交换哪个 FU 承担受压 bank 的写入

固定 FFMA、IMAD 交替的发射顺序，前缀和后缀都使用互异的目标寄存器。前缀按 8/16/24 条扫描，每四条中三条写 LDG 所在 bank，一条写对侧。布局 A 让两条 FFMA 和一条 IMAD 写受压 bank，布局 B 让一条 FFMA 和两条 IMAD 写它。两种布局对该 bank 的写入总数相等；同时交换首条 FU、镜像 bank，以检查“对侧写”前后错一拍的影响。后缀为 0/1/2/4/8 条 FFMA 或 IMAD，均写受压 bank。K=0 作对照。每种配置测 32 次。另做所有前缀写同侧、所有写对侧、按 1:1 分流的扫描。[3:1 布局](data/result_queue_handoff_hot3_5090.json.gz) · [全同侧与 1:1 布局](data/result_queue_handoff_5090.json.gz)

以 K=12、12 个 padding、16 条前缀为例，换布局、换首条 FU、镜像 bank 共 8 个无后缀配置，Tfixed / Twait 均为 **67 / 81**。第一支时钟采样后仍能观察到 14 拍差值，此配置允许在 LDG 等待尚未结束时探测后缀。以 even bank、FFMA 起头为例：

| 前缀中写受压 bank 的 FFMA / IMAD 数 | 无后缀 Tfixed | 4 FFMA 后 | 4 IMAD 后 | 8 FFMA 后 | 8 IMAD 后 |
|---|---:|---:|---:|---:|---:|
| 8 / 4 | 67 | 72 | 75 | 75 | 83 |
| 4 / 8 | 67 | 71 | 76 | 76 | 83 |

为了扣除 IMAD 后缀本来就较慢的影响，比较 `(Tfixed[A, 尾F] − Tfixed[B, 尾F]) − (Tfixed[A, 尾I] − Tfixed[B, 尾I])`。若是哪个 FU 多向热 bank 写、哪个 FU 自己的尾部就持续受阻，会期望这个量同号。K=12 的 48 个组合（3 种前缀长度 × 4 种非零后缀长度 × 两种起头 × 两种 bank）里，35 个为 0，12 个为 ±1，仅 1 个为 +2。K=0 的同量范围也是 −1 到 +2。1:1 分流的部分窗口中，前缀结束时 LDG 已排空，故补做了上述 3:1 和较早开始的扫描。

## 多字 fixed 写者的对照

每块一条零源 `IMMA.16816.U8.U8` 加 16 条标量指令，重复 1/2/4/8/16/32 块。IMMA 在写四个真实 GPR 与写 RZ 之间切换；RZ 对照执行同一条 tensor 指令。真实目的检验为 0，RZ 对照检验原寄存器中的哨兵值。32 块时，全 FFMA 的 Tfixed 为 611 / 589（GPR / RZ）；标量改为 FFMA/IMAD 交替也为 611 / 589。标量目的改成全 even、全 odd 或两种相位的交替 E/O，以上数字都相同。纯 IMAD 为 1025 / 1025。tensor 结果落入 GPR 有可见成本，但按 bank 分摊标量写入没有消除它，因此这 22 拍不能计作标量队列填满的证据。[tensor 原始直方图](data/result_queue_tensor_5090.json.gz)

## 对物理实现的约束

同 bank 的 MIO 返回可以影响 fixed 窗口，这是一个有正对照的写竞争用例。相同满速下，把一半 FFMA 换成 IMAD 没有消除这部分代价。当前数据允许共享结果槽，也允许每 FU 独立暂存、再争用共同的 bank 仲裁或写回 credit。实验没有直接观测 fixed 结果的 ready、获准写 RF 或占用槽位的瞬间；已发出 12 条 LDG 不等于有 12 个 fixed 结果正在排队。前缀的压力可能已被推迟 MIO 返回或发射端的预留机制吸收，因而无法给出 fixed queue 深度。

## 满速 FMA Lite / ALU Lite 的同 bank 突发

使用 FFMA 和寄存器型 IADD（ALU Lite）。每条 producer 从一个偶 GPR 和一个奇 GPR 读数，两路输入已稳定；每个 lane、每个目的字都有可校验的结果。同一突发的所有目的寄存器互异，计时前分别放入旧值。一个完整 warp，固定初始化 32 组寄存器，使改变突发长度不会移动起始时钟的 PC。计时窗口依次执行起始 CS2R、12 条预热过的 LDG.32（同一 SB4）、若干 stall-1 NOP、N 条 stall-1 producer、可选的四个跨管线消费者、无等待 CS2R、等 SB4 的 CS2R。无负载对照用 12 个同 PC 的 NOP 代替 LDG。所有 LDG 及 producer 最终值在窗口外逐 lane 校验。两种时钟均相对于起始 CS2R，前一个时钟不能直接标定 RF commit。[探针](../../tests/asm_construct/probe_lite_result_backlog.py)

### 写压力何时影响无等待的端点

两种 producer、两种目的 parity、同 bank / 异 bank / 无 LDG、12 / 24 个 padding、N 从 4 到 32 逐条扫描，每格 24 次。比较同/异 bank 时只移动 LDG 的目的寄存器。以下是 24 个 padding、不插消费者时的中位 clocks。表中两种 producer 和镜像 bank 的无等待时间完全重合。

| N | 异 bank，无等待 | 同 bank，无等待 | 差值 | 异 bank，等 SB4 | 同 bank，等 SB4 |
|---:|---:|---:|---:|---:|---:|
| 8 | 72 | 72 | 0 | 81 | 85 |
| 20 | 84 | 84 | 0 | 85 | 97 |
| 21 | 85 | 85 | 0 | 86 | 98 |
| 22 | 86 | 90 | +4 | 89 | 99 |
| 24 | 90 | 94 | +4 | 91 | 99 |
| 32 | 98 | 102 | +4 | 99 | 103 |

表中等待时钟取 FFMA 写 even 的配置。以无 LDG 的 24-padding 对照校准，N=8 至 24 的无等待时间从 49 增至 65，符合该区间每条 1 clock 的边际吞吐。两条 Lite 管线在长度扫描全部 348 对配置中的无等待中位数相同。相同 bank 的 +4 在 24-padding 下从第 22 条起持续到第 32 条；12-padding 时直到第 32 条才出现。较短突发中 LDG 的等待端点已经移动。两个拐点随返回相位移动，不能当作某个 FU 的固有槽数。[16,704 次 launch 的长度扫描](data/lite_backlog_length_5090.json.gz)

### 从新到旧读取同一 FU 的四个结果

N 为 8/16/24/32，padding 24。紧接着突发用另一条管线消费末四个不同 Rd，按产生顺序或逆序读取。FFMA 结果进入 IADD，IADD 结果进入 FADD。只改变最后一条 producer 的 stall（1–5）。参考组从同 parity、相同位模式、已稳定的四个参考寄存器取数。联合直方图记录两个时钟与错误位置，掩码 bit 0 永远表示最新结果。顺读与倒读时每个值的年龄不同，应在同一种读序内比较 bank。

160 组真依赖排布逐一比较，LDG 同 bank 和异 bank 的出错位置及次数完全相同。倒读 gap 5 时，三种负载各 384/384 次都拿到四个正确结果；gap 3 时，每种负载各 384/384 次都只有最新结果出错。gap 4 存在一个可复现区别：IADD 突发 N=8/16、两种目的 parity 时，没有 LDG 就全部正确，打开 LDG 则最新结果每次都错（同、异 bank 各 96/96 次）；对应的 FFMA 或更长 IADD 突发全部正确。以 N=8 的 lane 0 为例，FADD 读回 `0x40000000`，正确结果为 `0x40001000`。说明 LDG 流量能影响这条边的可见性，但在这些排布下没有观察到 bank 竞争专属的额外错误。gap 4/5 的所有 192 对真依赖/稳定参考对照，无等待中位时钟一致。[23,040 次 launch 的 RAW 扫描](data/lite_backlog_raw_5090.json.gz)

### 保持满速，分别切换末端的 FU 和目的 bank

从 20/21/22/24/28/32 条中单独切换最后 4 条的源 FU（FFMA 换 IADD 或反过来），或者单独切换最后 4 条的目的 parity，也测两者同时切换。保持每条 producer 两个 GPR 源的寄存器号、stall、输出个数和 PC；换 FU 时调整预置的运算数据以便校验。两个起始 PC、两种前缀 parity、三种 LDG 条件，每格 40 次。交叉固定其他因素只换 FU 的 288 对配置，两个时钟的中位数均相同。比如前缀和 LDG 写 even，N=22、原 PC，整串同一个 FU 时为 90 / 99，尾四条改由另一 Lite FU 仍为 90 / 99；只改尾四条写 odd 则为 88 / 94。同时换 FU 和 bank 也是 88 / 94。N=24 时对应为 94 / 99 和 94 / 96，这时只移动等待端点。[23,040 次 launch 的交叉对照](data/lite_backlog_tail_5090.json.gz)

进一步固定 N=22 或 24、padding 24、原 PC，只移动从尾部开始连续写到另一 bank 的条数。取无等待端点的同/异 LDG bank 中位差，LDG bank 的同/异相对于前缀定义，所有 producer 仍各写一个真实 GPR。

| 写到另一 bank 的尾部条数 | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 8 | 10 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| N=22，同/异差（clocks） | 4 | 4 | 4 | 3 | 2 | 1 | 0 | 0 | 0 |
| N=24，同/异差（clocks） | 4 | 4 | 4 | 4 | 4 | 3 | 2 | 0 | 0 |

在这个返回相位和这两个总长度下，以仍写原 bank 的前缀长度 h 对齐，两行都满足 `min(4, max(0, h−16))`。镜像 bank、交换起始 FU、末八条换或不换 FU，共 192 对同/异 bank 配置全部符合；单独切换 FU 的 192 对配置两个计时中位数均相同。该经验式仅描述此扫描的时序，单独缩短突发到 20 或 21 条时不成立。它说明哪些写入仍在争用窗口内，比把 4 或 16 解释成队列容量更直接。[9,216 次 launch 的尾部长度扫描](data/lite_backlog_tail_length_5090.json.gz)

据此，目标 bank 足以解释两个满速 FU 共同出现的时间阶跃，换到另一个 FU 没有产生可见的独立出口余量。每个 FU 可以保留短暂的本地结果级；共享写回 credit、按 bank 暂存以及仲裁引起的发射反压，也都容许这些观测。倒序读到四个不同值时，探针没有独立标记其中哪些尚未写入 RF，无法给出单个 FU 出口的槽数下界。

## 复现

在仓库根目录运行，默认使用 CUDA 13.4 的 ptxas 生成原生 sm_120 外壳。每配置丢弃首发，剩余样本按两个时间差的联合直方图保存。抽样顺序用固定种子打散。

```bash
export CUDA_VISIBLE_DEVICES=GPU-1649e0c9-dd89-4096-0096-67fa384dfb83
p=tests/asm_construct/probe_fixed_result_queue_pressure.py
python3 "$p" ldg --reps 12 --output /tmp/ldg.json.gz
python3 "$p" ldg --reps 96 --loads 0 6 12 --pads 24 --counts 24 --output /tmp/focus.json.gz
python3 "$p" handoff --reps 32 --loads 0 12 --pads 24 --output /tmp/handoff.json.gz
python3 "$p" handoff --reps 32 --counts 8 16 24 --loads 0 12 --pads 12 --handoff-layouts hot3_F hot3_I --output /tmp/hot3.json.gz
python3 "$p" tensor --reps 24 --counts 16 --output /tmp/tensor.json.gz
```

本轮 Lite 对照的复现命令：

```bash
p=tests/asm_construct/probe_lite_result_backlog.py
python3 "$p" --orders none --counts {4..32} --pads 12 24 --reps 24 --output /tmp/lite-length.json.gz
python3 "$p" --counts 8 16 24 32 --pads 24 --orders forward reverse --gaps 1 2 3 4 5 --reps 24 --output /tmp/lite-raw.json.gz
python3 "$p" --orders none --counts 20 21 22 24 28 32 --pads 24 --switch-tail 0 4 --opposite-tail 0 4 --pc-pad 0 1 --reps 40 --output /tmp/lite-tail.json.gz
python3 "$p" --orders none --counts 22 24 --pads 24 --pressure other same --switch-tail 0 8 --opposite-tail 0 1 2 3 4 5 6 8 10 12 14 16 --reps 24 --output /tmp/lite-bank-length.json.gz
```
