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
