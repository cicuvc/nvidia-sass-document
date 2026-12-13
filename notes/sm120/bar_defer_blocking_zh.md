# sm120 上 BAR.SYNC 与 DEFER_BLOCKING 在哪个 PC 等待

<!-- notes-status -->
**Status:** active
**Evidence:** sm120-silicon
**Tier confidence:** medium
**Last verified:** 2026-12-13
**Probe:** [双 warp 指令分类探针](../../tests/asm_construct/probe_sm120_bar_classes.py)，RTX 5090，Nsight Compute 2025.4.1
**Open items:** 具体在哪一级检查阻塞，其他指令形式和控制字是否遵守相同分组

## 结论

在 BAR stall 为 10、另一 warp 尚未到达时，普通 SYNC 的 barrier 等待集中在
紧随 BAR 的第一条指令。DEFER_BLOCKING 允许部分后继继续发射，直到遇到
会等待的指令。**`MEM_SCBD=NONE` 不能保证放行。** 91 个 NONE 样例有
26 个会等，包括所有受测 UMOV、ULEPC、VOTEU 和 NOP 形式。

本轮最好的经验判据来自 NCU。相对 NOP 对照，给 `alu`、`fma`、`uniform`
或 `tensor` 管线计数器增加一次执行的样例都能提前推进。其余样例都在自身
PC 等待。这是对本轮数据的归纳。计数器的计费方式不能直接证明硬件如何
布线，调度器也不能只凭 dump 中的 pipe 或 INSTRUCTION_TYPE 套用这个判据。

## 在同一个窗口里定位等待

每个 CTA 两个 warp。先用 BAR 0 对齐，warp 0 跳到测试段，warp 1 额外执行
96 条 W10 NOP。NCU 版本使用 512 个 CTA，每 CTA 循环 512 次。每个样例
只替换 X 和 DEFER_BLOCKING 位。X 的时序固定为 W8，按指令形式使用必要的
rd 或 wr，无 req。第一条等待 SB2 的指令在末尾 NOP 之后。

| 内核内偏移 | 指令 | 作用 |
|---|---|---|
| 0x6c0 | BAR.SYNC[.DEFER_BLOCKING] 1，W10 | 测试屏障 |
| 0x6d0 | CS2R R10, SR_CLOCKLO，W8 | X 之前 |
| 0x6e0 | X，W8 | 待测指令 |
| 0x6f0 | CS2R R16, SR_CLOCKLO，W8 | X 之后 |
| 0x700 | NOP，W8 | 若之前都能通过，在这里仍能观察到等待 |

[NCU 逐样例数据](data/bar_defer_5090/classes.csv)共 97 个样例，76 个助记符。
每个样例分别采两种 BAR 模式。只统计上述五个 PC 的
`smsp__pcsamp_warps_issue_stalled_barrier`，排除循环头的对齐屏障。
表中数字是出现等待样本的**配置数**，同一行的各位置互斥。

| 模式 | BAR | 第一条 CS2R | X | 第二条 CS2R | 末尾 NOP |
|---|---:|---:|---:|---:|---:|
| SYNC | 0 | 97 | 0 | 0 | 0 |
| SYNC.DEFER_BLOCKING | 0 | 0 | 32 | 0 | 65 |

另做[单 CTA 时钟对照](data/bar_defer_5090/clocks.csv)。测试 BAR 前加一条
CS2R W5 作为时间原点，保存 X 前后的两个读数。每个配置运行 64 次，
warp 1 的起始时钟相对 warp 0 的中位数为 956。独立复跑一次分组和中位数
完全一致。这里的时钟用于观察执行推进，不直接测量 X 的完成时间。

| 对应的 NCU 等待位置 | 配置数 | X 前时钟中位数 | X 后时钟中位数 |
|---|---:|---:|---:|
| 第一条 CS2R | 97 | 975 | 991 |
| X | 32 | 15 | 983 |
| 末尾 NOP | 65 | 15 | 31 |

## UMOV 与 UIADD3 的等价复制对照

UR8 预置为 42，以下两条指令分别放在 X 位置，都将 42 送到 UR12。
它们都是 `udp_pipe`、`INST_TYPE_COUPLED_MATH`、`NONE / BARRIER_INST`，
`MIN_WAIT_NEEDED=0`，控制字均为 `[7:7:{}:8:0]`。

| X | 普通 SYNC 的等待样本 | DEFER_BLOCKING 的等待样本 | uniform 执行数相对 NOP 的增量 |
|---|---|---|---:|
| `UIADD3 UR12, UR8, URZ, URZ` | 第一条 CS2R 165,705 | 末尾 NOP 160,281 | 524,288 |
| `UMOV UR12, UR8` | 第一条 CS2R 165,450 | UMOV 163,486 | 0 |

UMOV 共 8 个样例，覆盖全部 4 个 CLASS、不同寄存器、URZ、立即数和
`@!UPT`。打开 DEFER_BLOCKING 后，8 个样例都在 UMOV 等待。
`@!UPT UMOV` 自身有 163,491 个 barrier 样本，`@!UPT UIADD3` 自身为 0，
其后的 NOP 有 160,278 个。关闭谓词时无需写回结果，差异仍在。NOP 和
MUFU 的关闭谓词版本也在自身等待。现象与按指令形式选择是否检查等待相符。

[latency 表](../../sm120_latencies.txt#L214)把 UMOV、ULEPC、VOTEU 从
UDP_subset 单列出来。三者的本轮样例都等待，且都没有给 uniform 计数器
带来增量。R2UR 和 CS2UR 虽然也不在 UDP_subset，却分别增加 alu 和 uniform
计数，并能提前推进。因此单用 UDP_subset 仍不完整。

## 按执行计数器和元数据交叉统计

每条 X 在 NCU 内核中动态执行 512 × 512 × 2 = 524,288 次。对
DEFER_BLOCKING 版本逐个计算十个 `smsp__inst_executed_pipe_*.sum`
相对 X=NOP 的差。出现增量的样例只有一个计数器增加 524,288，其余不变。
零增量表示在这十个计数器上与 NOP 相同，不能据此推断该指令没有执行。

| 增量所在管线 | X 能提前推进 | X 自身等待 |
|---|---:|---:|
| uniform | 48 | 0 |
| alu | 13 | 0 |
| fma | 3 | 0 |
| tensor（本轮仅 HMMA） | 1 | 0 |
| lsu / adu / xu | 0 | 6 / 4 / 3 |
| fp64 / tma / cbu | 0 | 1 / 1 / 1 |
| 无增量 | 0 | 16 |

按 ISA 属性重分，79 个 NONE 且 coupled 的样例中有 14 个等待，涉及
`UMOV ULEPC VOTEU NOP DEPBAR`。另外 12 个 NONE 且 decoupled 的样例
全部等待，涉及 `DFMA FLO LDC LDCU MUFU S2R S2UR SHFL WARPSYNC`。
其余 6 个非 NONE 样例全部等待。完整 ISA 形式统计见
[MEM_SCBD 分类](mem_scbd_zh.md)。

## 对前端假设的限制

[边界测试](data/bar_defer_5090/boundary.csv)只换 BAR 的控制字，后面保留
两条 CS2R 和中间的等价复制指令。表格列出 barrier 样本主要所在的 PC。

| 模式 | W1 | W5 | W5EG | W6 / W10 |
|---|---|---|---|---|
| SYNC，两种复制 | X | 第一条 CS2R | X | 第一条 CS2R |
| SYNC.DEFER_BLOCKING，UIADD3 | 末尾 NOP | 末尾 NOP | 末尾 NOP | 末尾 NOP |
| SYNC.DEFER_BLOCKING，UMOV | X | X | X | X |

普通 SYNC 的 W5EG 有少量样本仍在第一条 CS2R（50 和 69 个），绝大多数在
X（165,456 和 165,249 个）。这里 BAR 和 X 中间有 W8 的 CS2R，
所以 W1 时 X 仍距 BAR 至少 9 个编码周期，不能与 BAR 紧接 X 的实验混用。

在这 20 个边界配置里，第一条 CS2R 到末尾 NOP 的
`smsp__pcsamp_warps_issue_stalled_no_instructions` 均为 0。NCU 将长等待
归因于 barrier。数据支持普通 SYNC 在等待状态可见后会拦住下一条指令的
发射，无法区分取指、译码、调度器检查的具体实现。延迟阻塞下，UMOV 的
等待位置与指令类别稳定相关，尚无证据认定它是硬件意外。

## UMOV 紧接 BAR 时的短间隔

移除 BAR 和第一条 UMOV 之间的 CS2R。用另一条独立 UMOV 检查第一条
提前推进后等待是否仍然存在。只改变 BAR 的 stall 和 EG。NCU 版的指令
从 0x6c0 起，单 CTA 计时版在 BAR 前另读一次时钟。

```sass
BAR.SYNC.DEFER_BLOCKING 1;   [7:7:{}:n:eg]
UMOV UR12, UR8;              [7:7:{}:8:0]
CS2R {R10,R11}, SR_CLOCKLO;  [7:7:{}:8:0]
UMOV UR14, UR9;              [7:7:{}:8:0]
CS2R {R16,R17}, SR_CLOCKLO;  [7:7:{}:8:0]
NOP;                         [7:7:{}:8:0]
```

[12 组计时和 PC 采样结果](data/bar_defer_5090/direct_umov.csv)。
每组单 CTA 运行 256 次，warp 1 到达前的时钟读数中位数为 956。
后两列是另一次 512 CTA 循环实验的 barrier 样本数，不能解读为启动次数或
阻塞概率。W1–W4 行按每种配置分别计，范围为八组的最小值至最大值。

| BAR 控制字 | 第一条 UMOV 后提前读时钟 | 第一条 UMOV 的样本 | 第二条 UMOV 的样本 |
|---|---:|---:|---:|
| W1–W4，含 EG | 各 256/256 | 0 | 162,670–163,886 |
| W5 | 0/256 | 165,387 | 0 |
| W5EG | 256/256 | 1,764 | 160,759 |
| W6 | 0/256 | 165,563 | 0 |
| W6EG | 0/256 | 165,257 | 0 |

第二次读时钟在所有配置中都晚于 warp 1 的到达前读数。第一条 UMOV 提前
推进时，等待仍能在第二条 UMOV 生效。W5 是这组实验里能在第一条停下的
最短非 EG 编码。W5EG 不能保证挡住第一条。对跨指令的调度约束仍保留
[trans4d 的 6 周期间隔](mem_scbd_zh.md#固定-bar-到-flush-的总间隔)。

## 复现

在仓库根目录用 Bash 执行。时钟对照无需 NCU。采样需要性能计数器权限。
使用空目录，保持 C 排序，NCU 表格按 cubin 文件名的启动顺序关联。
本次采集使用 CUDA Driver API 加载预生成的 cubin，脚本的 `--launch` 提供
同样的网格和线程块配置。

```bash
export LC_ALL=C CUDA_VISIBLE_DEVICES=0
p=tests/asm_construct/probe_sm120_bar_classes.py
d=$(mktemp -d)
python3 "$p" --clocks 64 > "$d/clocks.csv"
python3 "$p" --emit "$d"
bar=smsp__pcsamp_warps_issue_stalled_barrier
noinst=smsp__pcsamp_warps_issue_stalled_no_instructions
pc=(--warp-sampling-interval 0 --page source --print-source sass --csv)
ncu "${pc[@]}" --metrics "$bar" python3 "$p" --launch "$d"/*.cubin > "$d/samples.csv"
ncu "${pc[@]}" --metrics "$bar,$noinst" python3 "$p" --launch "$d"/boundary/*.cubin > "$d/boundary/samples.csv"
pipes=$(printf 'smsp__inst_executed_pipe_%s.sum,' uniform alu adu cbu lsu fma fp64 tensor xu tma)
ncu --page raw --csv --metrics "${pipes%,}" python3 "$p" --launch "$d"/*_1.cubin > "$d/counters.csv"
python3 "$p" --summarize "$d"
python3 "$p" --direct-umov "$d/direct"
ncu "${pc[@]}" --metrics "$bar" python3 "$p" --launch "$d"/direct/*.cubin > "$d/direct/samples.csv"
python3 "$p" --summarize-direct "$d/direct" > "$d/direct_umov.csv"
```
