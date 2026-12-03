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
