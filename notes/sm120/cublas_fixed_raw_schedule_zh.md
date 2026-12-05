# sm_120 cuBLAS 成品 SASS 中的 fixed → fixed GPR RAW

在 CUDA 13.4 随附的 cuBLAS 13.7.0.27 中，有 **272,816 / 466,191（58.52%）** 条可直接比较的相邻 RAW，producer 的编码 stall 小于 `TABLE_TRUE(GPR)`。缩短量取决于指令和操作数。普通 `IADD3 → IADD3` 全填 4，表值 6。普通 `FFMA → FFMA` 全填 4，恰好等于表值。最短的 75 处都填 2，且全部把普通 `IMAD` 的结果用作下一条 `IMAD.WIDE` 的 64-bit 加数高字。[sm_120 延迟表](../../sm120_latencies.txt)

## 语料与计数

逐一扫描下列两个共享库中 `cuobjdump -lelf` 枚举的 sm_120 cubin。两库合计 1,801 个 cubin，其中 271 个没有 ELF `.text.*`。有代码的 1,530 个 cubin 包含 12,460 个代码节，与直接解析 ELF 节表的计数一致。每个（库、cubin、代码节、producer PC、consumer PC）计一次。模板实例和库中重复实现按各自的静态位置计数。这里没有按执行频率或单次 GEMM 实际选用的 kernel 加权。成品库也没有提供每个 kernel 的生成工具归属。

| 库 | sm_120 cubin（有代码） | 代码节 | nvdisasm 输出指令 | 入选 RAW | 相邻 RAW | 相邻且低于表 |
|---|---:|---:|---:|---:|---:|---:|
| libcublas | 193（179） | 4,259 | 3,026,769 | 319,080 | 99,295 | 63,171（63.62%） |
| libcublasLt | 1,608（1,351） | 8,201 | 9,447,884 | 1,801,951 | 366,896 | 209,645（57.14%） |

- 使用 `nvdisasm -c -lrm wide -hex` 的 GPR 读、写、读改写标记，对每次读找同一直线窗口内最近一次写。一次读改写先处理读，同一 producer 的多个字流入同一 consumer 只记一条边。谓词、UGPR、RZ 不构成所计的 RAW。寄存器组按实际的 32-bit 字处理。[NVIDIA 的寄存器标记说明](https://docs.nvidia.com/cuda/cuda-binary-utilities/index.html#register-life-range-information-plr)
- 用机器码 opcode、sm120.json 中的 `INST_TYPE_COUPLED_MATH` 和表中的操作集合确定端点。统计区间只穿过可识别的 coupled 指令，允许独立的 uniform 算术和 NOP。遇到谓词保护、标签、PC 不连续、控制流、MIO、DEPBAR 或无法分类的指令即切断。sm_120 的 scoreboarded FP64 指令也会切断。tensor 作为 consumer 时，已检查所统计各行的 A/B 组与 C 组表值相同。
- 从 [109:105] 取调度码。从 producer 到 consumer 前一条只累计显式的 Wn/WnEG，从 producer 的下一条到 consumer（含）要求 `req=0`。DRAIN 切断向后的边。producer 自身的 req 在其发射前生效。再要求 producer 也无 req，仍有 **213,431 / 349,925（60.99%）** 条相邻边低于表。判定使用 req 等待掩码；FFMA/IADD 等 fixed 指令的 `dst_wr_sb=src_rel_sb=7` 是预期编码。
- 记 producer 的 stall 为 S，记两条发射位置之间累计的编码 gap 为 G。相邻时 G=S。运行时的资源竞争、warp 调度和内部反压可以让实际间隔更长。以下数值只反映二进制中写入的调度约束。

| 窗口 | G < 表 | G = 表 | G > 表 | 合计 |
|---|---:|---:|---:|---:|
| 相邻 | 272,816 | 193,348 | 27 | 466,191 |
| 中间有其他指令 | 267,328 | 386,438 | 1,001,074 | 1,654,840 |
| 合计 | 540,144 | 579,786 | 1,001,101 | 2,121,031 |

在非相邻组，**1,342,742** 条边的 S 小于表值，但累计 G 达到或超过表值。非相邻 `FFMA → FFMA` 共有 273,277 条，低于 4 的有 0 条。其中 71,271 条 S=1、G=4。一个 cuBLASLt 实例来自 cubin 102 的 `syherk_kernel_ldgsts`，两个 FFMA 都更新 R84。中间填入三条独立于这条 R84 依赖的指令。

```text
1830  FFMA R84, R65, R58, R84        stall 1
1840  IADD R58, R38, R47             stall 1
1850  FFMA R72, R71, R62.reuse, R72  stall 1
1860  LEA R57, R57, UR17, 0x2        stall 1
1870  FFMA R84, R73, R62, R84        读取 R84，累计 gap 4
```

## 把 yield 计入发射间隔

原统计只累计 Wn 和 WnEG 的 n。此次重扫同一批 cubin，将每条 RAW 的 producer 是否为 WnEG、区间 [producer, consumer) 中的 WnEG 个数与 W1EG 个数写入直方图。三个新增列分别是 `producer_eg`、`eg_count_cap64`、`w1eg_count_cap64`。去掉新维度重新聚合，每一格的样本数均与原直方图一致。

在 RTX 5090 上启动一个 CTA、一个完整 warp。一个 kernel 内用三次 CS2R 测量相邻的两段同长指令流，两段只改变 yield 调度位，交换顺序再测，并用每段 32 与 64 条两种长度核对。循环预热，记录最后一轮；每种布局 24 次有效 launch。下表是 32 条 NOP 的窗口时钟，含相同的 5 拍测量开销。

| 编码 stall | Wn，yield=0 | WnEG，yield=1 | 翻转 yield 每条额外 clocks |
|---:|---:|---:|---:|
| 1 | 37 | 69 | +1 |
| 2 | 69 | 69 | 0 |
| 3 | 101 | 101 | 0 |
| 4 | 133 | 133 | 0 |
| 5 | 165 | 165 | 0 |
| 6 | 197 | 197 | 0 |

FADD 自依赖链测得同一组窗口时钟。IADD3 自依赖链在 stall 2～6 也相同；stall 1 的 32 条窗口为 68/69 拍，两种编码下这条链本来就接近每条两拍。NOP 只翻转奇数位置的 yield，偶数位置固定 W1 或 W5，仍然只有 W1→W1EG 增加一拍。另做数值校验，FADD 与 IADD3 各自的链在 stall 3 两种 yield 都是 0/24 次正确，stall 4 都是 24/24 次全 warp 正确。[探针](../../tests/asm_construct/probe_yield_gap_sm120.py) · [原始计时和结果](data/cublas_fixed_raw_sm120/yield_gap_5090.json.gz)

在所测单 warp 条件下，可用 `max(n,2)` 描述 WnEG 的调度间隔下限。对上述 2,121,031 条边做静态敏感性分析：

| 计入方式 | 相邻且低于表（共 466,191） | 非相邻且低于表（共 1,654,840） |
|---|---:|---:|
| 原始编码 G | 272,816 | 267,328 |
| G + 区间内 W1EG 个数，按单 warp 实测下限 | 272,816 | 267,328 |
| G + 区间内所有 WnEG 个数，假定每次都额外一拍 | 87,050 | 142,952 |

相邻样本没有 W1EG producer。非相邻样本只有两条区间含 W1EG，都是 VIADD → VIMNMX，G 从 8/9 变为 9/10，表值是 5。作为独立对照，2,958 条相邻边的 producer 根本没有 yield，其中 1,902 条低于表。75 处 stall 2 的 IMAD → IMAD.WIDE（Rc.high）有 74 处 W2、1 处 W2EG；1,007 处 IADD3 → IADD3 全为 W4EG。多 warp 争用时，其他 warp 占用的发射槽仍能拉长实际经过的时间。[同 subcore 的双 warp 实测](../sm90/arch/subcore_scheduler.md)

## 相邻指令实际填的 stall

下表合并两库。普通 `IMAD` 单列，WIDE、HI 和具名 IMAD pseudo 形式另计。每个数字以静态指令对为单位。

| producer → consumer | TABLE_TRUE | producer stall × 出现次数 |
|---|---:|---|
| IADD → IADD | 6 | 5 × 3,567 |
| IADD.64 → IADD.64 | 6 | 4 × 9,034，5 × 2 |
| IADD3 → IADD3 | 6 | 4 × 1,007 |
| LOP3 → LOP3 | 6 | 4 × 6,333 |
| LEA → LEA | 6 | 4 × 8,084 |
| IADD → IADD3 / IADD3 → IADD | 6 / 6 | 5 × 30 / 5 × 673 |
| IADD → FFMA / FFMA → IADD | 6 / 5 | 5 × 6,355 / 5 × 1,058 |
| IADD3 → FFMA | 6 | 5 × 4,264 |
| IADD3 → IMAD / IMAD → IADD3 | 6 / 5 | 5 × 84 / 5 × 53 |
| IMAD → IMAD | 6 | 4 × 8,039，5 × 8 |
| FFMA → FFMA | 4 | 4 × 23,790 |
| FADD → FADD / FADD → FFMA | 4 / 4 | 4 × 22,882 / 4 × 2,894 |
| FFMA → IMAD / IMAD → FFMA | 4 / 4 | 4 × 411 / 4 × 2,919 |
| HADD2 → HADD2 / HFMA2 → HFMA2 | 5 / 5 | 4 × 935 / 4 × 162 |
| MOV → IMMA | 8 | 7 × 237 |

例如 cuBLAS cubin 124 的 `tpmv_kernel`，PC 0x390 的 `IADD3 R7, PT, PT, R4, R25, R4` 具有 stall 4，PC 0x3a0 的 `IADD3 R7, PT, PT, R4, R7, R4` 立即读取 R7。两端均无 req。严格窗口内共 1,755 条边至少一端是 tensor；其中 tensor → tensor 只有 90 条 HMMA → HMMA，G 均 ≥64，表值为 29。相邻 tensor → tensor 的样本数为零，这套统计对 tensor 累加器的最短间隔没有分辨力。

## IMAD.WIDE 的两个方向

全部 **2,207** 条相邻 stall ≤3 的边都涉及 IMAD.WIDE。逐条回读原 cubin 的两个 128-bit 指令字，核对 stall、consumer req 和实际重合的寄存器。

| 数据来自 | 数据送到 | stall | 条数 | 两端 req 都为零 |
|---|---|---:|---:|---:|
| 普通 IMAD 的 Rd | IMAD.WIDE 的 Rc.high | 2 | 75 | 75 |
| SHF、MOV、LEA、IADD、HFMA2 或 LOP3 的 Rd | IMAD.WIDE 的 Rc.high | 3 | 1,449 | 1,397 |
| IMAD.WIDE 的 Rd.low | LEA、MOV、LOP3 或 IADD 的标量源 | 3 | 683 | 311 |

75 条 stall 2 分布在 18 个 cubin、57 个代码节。例如 cuBLAS cubin 133 的 `syhemvl_special_diag`：

```text
0120  IMAD          R3, R32, R5, R3     stall 2
0130  IMAD.WIDE.U32 R2, R4, UR4, R2
```

第二条的 Rc 是 {R2,R3}，所以第一条的 R3 只流入加数的高字，表中 IMAD → IMAD 为 6。这个方向支持单独测试 **consumer 晚取 Rc.high** 的模型。反方向 683 条边全部只读取 WIDE 结果的低字，与本机早先观察到的 **producer 的 Rd.low 提早可见** 相容。两种机制可以独立存在。成品 SASS 给出了精确的指令对和编码 gap，尚未给出内部采样时刻。

就标量而言，生产代码经常使用比表值小 1～2 的间隔，也有始终按表排的边。另一方面，5090 的 Ra 持续链里普通 IADD → IADD 在编码 gap 4 已通过，这版库中的 3,567 处相邻边却都填 5。这三种量应分别记录：延迟表的值、生产调度选择、指定操作数和负载下的实测边界。[5090 持续链与孤立指令对](scalar_gpr_raw_recheck_zh.md)

## 数据与复现

[统计脚本](../../tools/sm120_cublas_raw.py) · [覆盖计数](data/cublas_fixed_raw_sm120/counts.json) · [两库逐指令对直方图](data/cublas_fixed_raw_sm120/histogram.csv.gz) · [示例的完整符号名与 PC](data/cublas_fixed_raw_sm120/examples.jsonl.gz) · [全部 2～3 拍相邻边及机器码](data/cublas_fixed_raw_sm120/short_adjacent.csv.gz)。直方图分别保留相邻标志、producer stall 与累计 gap，最后一档 64 表示 ≥64。

在仓库根目录运行。此次 `nvdisasm` 版本为 13.4.49。两个输入共享库的 SHA-256 分别为 `c1f021ca3a67ee793b518bfe2e77b87ad4b4ed1a0e8362e5a11b4186ebe82ea3` 和 `39c97a2e9497a71076356efec398eb9f946e81bce843e6979c82dfac61e64157`。

```bash
set -euo pipefail
cuda=/usr/local/cuda-13.4
work=$(mktemp -d)
mkdir "$work/elf" "$work/live"
for lib in libcublas libcublasLt; do
    (cd "$work/elf" && "$cuda/bin/cuobjdump" -arch sm_120 -xelf all \
        "$cuda/targets/x86_64-linux/lib/$lib.so.13.7.0.27")
done
for cubin in "$work/elf/"*.cubin; do
    "$cuda/bin/nvdisasm" -c -lrm wide -hex "$cubin" | gzip -1 > "$work/live/${cubin##*/}.gz"
done
python3 tools/sm120_cublas_raw.py "$work/live" "$work/stats" -j 12
```

## 独立 PTX 发码对照与 crucible-notes 线索

为排除成品库中个别 kernel 来自专用生成器的可能，用同一份 PTX 分别经发布版 ptxas V13.0.88、V13.1.115、V13.4.59 以 `-arch=sm_120 -O3` 正常编译，只解码生成 cubin 的控制字。输入用逐线程的 global load，输出写回 global；本实验统计静态发码，没有运行 kernel。仅统计端点都没有 req、中间没有 wait 的链内 GPR RAW。下表为每个版本单独的计数，三个版本逐格一致。

| 被测边 | 表值 | 实际编码 gap × 次数 |
|---|---:|---|
| LOP3.LUT → LOP3.LUT | 6 | 4 × 10 |
| IMAD.LO → IMAD.LO | 6 | 4 × 10 |
| LOP3.LUT → IMAD.LO | 6 | 5 × 11 |
| IMAD.LO → LOP3.LUT | 5 | 5 × 11 |
| IMAD.LO.Rd → IMAD.WIDE.Rc.low | 6 | 4 × 11 |
| IMAD.LO.Rd → IMAD.WIDE.Rc.high | 6 | 2 × 11，4 × 1 |
| FFMA → FFMA，一条链 | 4 | 4 × 10 |
| FFMA → FFMA，两条独立链交错 | 4 | 4 × 21；producer 与中间一条指令的 stall 为 1+3 或 3+1 |

WIDE 探针用普通 IMAD 更新 64 位加数的一半，另一半作 WIDE 的乘数之一，WIDE 的输出再进入下一轮。高字版本的典型相邻片段为 `IMAD R9,R5,R7,R9; W2`、`IMAD.WIDE.U32 R8,R8,R6,R8; W4EG`；低字版本为 `IMAD R8,R5,R7,R8; W4EG`、`IMAD.WIDE.U32 R8,R9,R6,R8; W4EG`。因此只用 FU、mnemonic 或目的总位宽作键均会丢失差异。换高低字也改变物理寄存器和回边上的依赖，不能由这个实验唯一反推出晚采样拍、单个内部表项或某个旁路选择位。高字链另有一例 W4EG，也说明局部最短值与最终发码应分别记录。

crucible-notes 的 `ptxas/wiki/src/scheduling/latency-model.md`（“Stall Count Computation”）把分配描述为按依赖所需延迟减去已排距离，再取最大剩余等待。`ptxas/wiki/src/codegen/mercury.md`（“MercGenerateOpex”）另记最终控制字处理。两条交错 FFMA 链给出了这个模型的发码例证，而相邻的 WIDE 高低字要求模型额外区分被传递的字。`decoded/ptxas-sched-full/extract_blackwell_consumer.py` 说明其命名为 sm_120 的 dependency 数据取自与 sm_103 相同的表区；`decoded/sass-tools/coupled_stall_matrix.tsv` 则含从成品反推的条目及跨架构回退。这两份材料均不能独立给出上述 2/4 的选择条件。笔记中的 `UseGroupOpexesForResourceScheduling` 等配置名说明有相应研究线索，启用状态及其对这个例子的贡献尚未确定。

[发码探针](../../tests/asm_construct/probe_ptxas_fixed_gap.py)。复现时用 `python3 tests/asm_construct/probe_ptxas_fixed_gap.py --ptxas /usr/local/cuda-13.4/bin/ptxas --nvdisasm /usr/local/cuda-13.4/bin/nvdisasm`，替换 ptxas 路径即可比较版本。输出中的控制码 18 是 W2，17 是 W1，3 是 W3EG。

<a id="wide-one-shot"></a>

### 一次性 IMAD.WIDE 能否触发短 gap

在无循环、每个入口只含一次被测 WIDE 的 PTX 上交叉改变三个因素：producer 的操作、写入 WIDE 加数的低/高字、同一个新值是否还要充当 WIDE 的乘数 Ra。每格检查最终机器指令相邻、两端 req=0，且核对物理寄存器是否真的流入指定槽。ptxas 13.1.115、13.4.59 的 20 个入口产生相同的这组 gap。每格每版本一条静态边。

| producer 的 SASS | 仅 Rc.low | 仅 Rc.high | Rc.low 和 Ra | Rc.high 和 Ra |
|---|---:|---:|---:|---:|
| IMAD.LO | 4 | 2 | 4 | 4 |
| FFMA | 4 | 2 | 4 | 4 |
| LOP3.LUT | 5 | 3 | 5 | 5 |
| IADD | 5 | 3 | 5 | 5 |

将 IMAD producer 的 PTX 从一条 mad.lo 改写为 mul.lo 加 add，两种写法最终都选成 IMAD，四格均一致。该组输出与“仅供 Rc.high 使用可放宽两拍，有其他使用时同时满足各条边”相容。它可由 SASS 局部匹配或分源字的时序描述实现；从发码不能判定 ptxas 的内部表示。这里测的是编译器选择，不是硅上的最短延迟。复现用同一发码探针添加 `--one-shot`。

## 除 WIDE 外，哪些相邻 RAW 经常低于表值

按 `adjacent=1` 筛选两库直方图，对每行用 `edges` 加权。272,816 条低于表值的相邻边中，237,285 条（86.98%）两端均无 IMAD.WIDE，分布在 220 个（producer 形式、consumer 形式、表值）组合。下面列出了全部出现过的缩短幅度和编码 gap 组合。每个计数都是静态位置数，模板实例可以重复。[原始直方图](data/cublas_fixed_raw_sm120/histogram.csv.gz)

| TABLE_TRUE → 编码 gap | 全部短边 | 两端均无 IMAD.WIDE |
|---|---:|---:|
| 6 → 5 | 183,937 | 181,385 |
| 6 → 4 | 84,731 | 54,471 |
| 5 → 4 | 1,704 | 1,192 |
| 8 → 7 | 237 | 237 |
| 6 → 3 | 1,382 | 0 |
| 5 → 3 | 750 | 0 |
| 6 → 2 | 75 | 0 |

下面从同一批相邻边中取几个可逐项核对的端点集合，**包括等于或超过表值的边**。普通 IMAD 不含 HI、WIDE 或具名 pseudo 形式。集合只用于汇总已观测的指令对。

| producer → consumer | gap 4 | gap 5 | 其他 |
|---|---:|---:|---:|
| {IADD3, LOP3, LEA, SHF} → 同一集合 | 28,968 | 51 | 0 |
| {IADD3, LOP3, LEA, SHF} → {FFMA, IMAD} | 0 | 17,556 | 0 |
| {FFMA, IMAD} → {IADD3, LOP3, LEA, SHF} | 0 | 10,044 | 0 |
| {FFMA, IMAD} → {FFMA, IMAD} | 35,159 | 8 | 0 |
| IADD → {IADD, IADD3, LOP3, LEA, SHF, FFMA, IMAD} | 0 | 33,353 | 0 |
| {IADD3, LOP3, LEA, SHF, FFMA, IMAD} → IADD | 0 | 13,966 | 0 |

第一行的 51 条 W5 全在 LOP3 → LEA（12）、SHF → LEA（35）、SHF → LOP3（4）。第四行的 8 条 W5 全是 IMAD → IMAD。两组之间双向全取 5，但“低于表”是有方向的，例如 LOP3 → IMAD 的表值是 6，反向是 5。普通 IADD 自依赖全部取 5，IADD.64 自依赖却有 9,034/9,036 条取 4；硬件探针里两种寄存器形式的持续链都可以在 4 通过。单靠 FU、同指令名、或目的宽度均无法预测成品所填的 gap。[寄存器宽度对照](scalar_gpr_raw_recheck_zh.md)

其他常见的 6 → 5 包括 FMNMX → FMNMX（29,603/29,603）、IADD → ISETP（19,807/19,807，依赖是 ISETP 的 GPR 输入）、SHF → IADD.64（9,064/9,064）。8 → 7 全部是 MOV → IMMA。最短的 2/3 拍集中在 WIDE 的特定字上；4/5 拍则广泛见于普通整数和浮点运算。

**独立编译对照。** 用普通 PTX 连写 12 次 `fma.rn.f16x2`，ptxas 13.1.115 和 13.4.59 各自输出 10 条两端无 req 的相邻 HFMA2 → HFMA2，均为 4，表值为 5。连写 12 次 `add.rn.f16x2` 时，两版都交替选择 HADD2 和乘数为一的 HFMA2；两个方向各有 5 条合格 RAW，全填 4，表值也都是 5。成品库中三个方向分别为 162/162、41/41、38/38 条取 4，另有 HADD2 → HADD2 的 935/935 条取 4。结合上面三版编译器的 LOP3 和 IMAD 对照，普通 PTX 就能复现多类短 gap。成品中的其他指令对仍只作为发码观察。复现使用前述发码探针的默认模式，查看 `packed_fma` 和 `packed_add`。[发码探针](../../tests/asm_construct/probe_ptxas_fixed_gap.py)

## 只匹配一端能解释多少短 gap

使用上述 466,191 条相邻边，保留直方图里的指令形式区分（如 IADD 和 IADD.64），按静态位置加权。对“是否严格低于表值”，要求一端至少有两种观测到的对端，并检查其全部样本。

- 只看 producer，有 14 种形式的所有出边都缩短，合计 169,644 条：F2FP、FMNMX、FSEL、I2FP、IABS、IADD、IADD3、LEA、LOP3、P2R、PRMT、SEL、SHF.64、VIMNMX。普通 IADD 覆盖 24 种 consumer、64,553 条，其中 64,476 条填 5，另有 77 条填 3。SEL（14 种对端、3,582 条）和 VIMNMX（15 种对端、6,818 条）甚至全部是 6 → 5。P2R 只有 8 条。相反，FFMA 的 15 种 consumer、44,756 条在成品样本中全等于表值；一次性 PTX 对照已经给出 FFMA → IMAD.WIDE.Rc.high 的反例。
- 只看 consumer，只有 HADD2、HFMA2 满足同一筛选条件。到 HADD2 的 1,683 条均比表少 1：HADD2/HFMA2 → HADD2 为 5 → 4（973 条），F2FP/SEL → HADD2 为 6 → 5（710 条）。到 HFMA2 的 219 条全是 5 → 4，但三个已覆盖的 producer 都是 packed FP16 指令。另有以 consumer 预测实际 gap 的例子：到 FSETP 的 8,975 条（8 种 producer）全填 5，其中仅 2,603 条低于表值。

控制表值后仍可看到两端组合的影响。下面九格的 TABLE_TRUE 都是 6，格内为实际 gap × 静态位置数。

| producer ↓ / consumer → | IADD.64 | LOP3 | IMAD.LO |
|---|---:|---:|---:|
| IADD | 5 × 1,276 | 5 × 4,807 | 5 × 8,218 |
| IADD.64 | 4 × 9,034；5 × 2 | 5 × 657 | 6 × 702 |
| LOP3 | 5 × 271 | 4 × 6,333 | 5 × 2,401 |

做一次两库交叉检查：从一个库按 producer、按 consumer、或按有序指令对分别取实际 gap 的众数（并列取较小值），到另一个库检查是否精确命中。三个方法使用相同的验证位置，仅纳入训练库见过该有序对的位置；单端众数用训练库该端的全部位置计算。下列百分比可衡量静态发码的可重复性，两个库可能共享实现。

| 训练 → 验证 | 验证覆盖位置 / 总位置 | 仅 producer | 仅 consumer | producer + consumer |
|---|---:|---:|---:|---:|
| cuBLAS → cuBLASLt | 327,996 / 366,896 | 75.33% | 79.19% | 99.62% |
| cuBLASLt → cuBLAS | 89,014 / 99,295 | 68.13% | 78.26% | 99.55% |

这支持用有序形式对或形式集合描述常见发码，并对同一形式对内的源字、其他依赖另行区分。众数不能给出安全调度下界。[复核用直方图](data/cublas_fixed_raw_sm120/histogram.csv.gz)
