# sm_120 上 cuBLAS 和 ptxas 何时发出 END_GROUP

对要自动填 control code 的汇编器，最有区分度的量是**当前指令种类与当前 stall 的组合**。例如同在 stall 4，LDG 的 166,946 处全部用 W4，FFMA/FHFMA 的 62,000 处有 61,048 处用 W4EG。下一条带 scoreboard wait 并不强制当前指令结束 group。这里的 EG 是本条指令的 `USCHED_INFO.WAITn_END_GROUP`。[sm_120 枚举](../../sm120_instructions.txt) · [调度位与操作数 reuse](../CONTROL_CODES.md)

## 两库机器码

CUDA 13.4，libcublas 与 libcublasLt 均为 13.7.0.27。扫描 `cuobjdump -arch sm_120 -xelf all` 提取的全部 1,801 个 ELF，12,460 个 `.text.*` 节，共 12,616,080 个 16-byte 字。每个静态位置权重为 1。逐条解 [109:105]，0 单列为 DRAIN，1～15 为 WnEG，17～27 为 Wn。DRAIN 有 156,500 处，其中 141,427 个 NOP 恰好解释直接读取 ELF 与此前 nvdisasm 统计之间的数量差。其余 12,459,580 处均有明确的 n，EG 共 2,398,303 处。相邻指同一代码节的 PC+16。分支后的静态邻居可能不会执行。成品库没有逐 kernel 的代码生成工具标记。[覆盖计数](data/cublas_end_group_sm120/coverage.json) · [两库 SHA-256 与原调查](cublas_fixed_raw_schedule_zh.md)

| 当前 stall | Wn | WnEG | EG 比例 |
|---:|---:|---:|---:|
| 1 | 6,340,470 | 167 | 0.0026% |
| 2 | 1,737,045 | 215,545 | 11.04% |
| 3 | 154,593 | 463,894 | 75.01% |
| 4 | 629,340 | 609,200 | 49.19% |
| 5 | 596,788 | 573,008 | 48.98% |
| 6 | 101,685 | 109,697 | 51.89% |
| 7 | 24,047 | 135,317 | 84.91% |
| 8 | 57,275 | 18,965 | 24.87% |
| 9 | 8,898 | 27,675 | 75.67% |
| 10 | 15,929 | 7,979 | 33.37% |
| 11 | 395,207 | 16,623 | 4.04% |
| 12～15 | 0 | 220,233 | 100% |

**按指令拆开后，分布比总直方图清楚。** 下表单元格为 EG 数 / 本格总数。按编码 opcode 归类，共用 opcode 的 FFMA/FHFMA 合并。单独有 FFMA 名称的 opcode 也计入同一行。[逐指令和控制字段](data/cublas_end_group_sm120/controls.csv.gz)

| 指令 | stall 2 | stall 3 | stall 4 | stall 5 |
|---|---:|---:|---:|---:|
| FFMA/FHFMA | 11,847 / 56,057 | 75,390 / 76,778 | 61,048 / 62,000 | 26,649 / 26,649 |
| IMAD（含多种形式） | 31,402 / 194,448 | 67,326 / 68,476 | 153,371 / 156,963 | 106,762 / 106,774 |
| IADD | 37,655 / 206,544 | 66,041 / 70,132 | 41,454 / 46,532 | 110,887 / 110,939 |
| LDG | 0 / 93,803 | 0 / 52,679 | 0 / 166,946 | 0 / 2,382 |
| BRA | — | — | — | 0 / 331,126 |

- **W1EG 几乎只见于矩阵指令之前。** 167 处的下一条分别为 QMMA 79、HMMA 54、DMMA 28、IMMA 5、VIADD 1。152 处下一条有 req。反方向，在这些矩阵指令前也有 10,230 个普通 W1；另有 1,047,579 个 W1 的下一条带 req。由“下一条是 MMA”或“下一条等 SB”都推不出 W1EG。跨全部 n，后继带 req 的 2,197,577 个位置中仅 279,946 个为 EG。[邻接直方图](data/cublas_end_group_sm120/adjacent.csv.gz) · [可定位的原始指令字](data/cublas_end_group_sm120/examples.csv.gz)
- **W11 的尖峰来自固定填充模式。** 395,207 个 W11 中有 369,036 个是逐位相同的 `@!UPT UIADD3 URZ, UPT, UPT, URZ, URZ, URZ`，两库分别为 52,050 和 316,986。可在 libcublas cubin 192 的 cutlass d884 grouped kernel 的 PC 0x30e0～0x3120 看到连续实例。把这些指令单列后，普通 UIADD3 的调度画像会完全不同。[覆盖计数](data/cublas_end_group_sm120/coverage.json)
- **长 stall 和 reuse 有编码条件。** n=12～15 只有 EG 枚举。带显式源 `.reuse` 的相应 class 要求普通 W1～W11。两库 EG 中 [124:122] 非零的 20 处全是 `DEPBAR` 的 W11EG、上三位为 5，对应该 class 的 batch_t。LDG 则在 1～11 拍从未用 EG，而在 12～15 拍出现 89 处 EG。前一现象只能作为策略偏好。[编码的上下文复用](../CONTROL_CODES.md)
- **没有短的固定分组长度。** 在同节、两端按 EG/DRAIN 切分的线性扫描中，最长的 EG 结尾片段有 3,632 条（包含结尾指令）。这是编码间距，不能直接解释成一个 warp 动态连续发射的条数。[编码间距分布](data/cublas_end_group_sm120/runs.csv.gz)

## Scoreboard claim 到首次等待或首次读结果

对上述两个库的原始 ELF 逐字检查，同节 PC+16 的后继中，**没有一处**在 producer 为 W1 或 W1EG 时用普通 `req` 等它刚设置的同一 SB。这个相邻检查包含所有谓词和控制流指令。对更远的等待，从每个物理写 claim（`dst_wr_sb`）或读释放 claim（`src_rel_sb`）向前找第一条 `req` 含同一位的指令，在代码节、CBU、DEPBAR 和 DRAIN 处截断，边界指令本身可以是等待者。一个等待可以对应多条同号 claim。gap 累加从 producer 到等待指令之前的编码 stall，不加 EG 或动态等候时间，每个静态 claim 只计一次。[覆盖计数](data/cublas_sb_wait_sm120/coverage.json) · [首次等待直方图](data/cublas_sb_wait_sm120/histogram.csv.gz)

| producer | claim 类型 | 找到普通 req | 最短 gap | producer W2，下一条等 | producer W1，隔一条 W1 再等 |
|---|---|---:|---:|---:|---:|
| LDG | 写 | 526,539 | 2 | 14,744 | 3,163 |
| LDS | 写 | 407,233 | 2 | 80,211 | 6,166 |
| LDC | 写 | 183,913 | 2 | 17,098 | 8,832 |
| SHFL | 写 | 56,167 | 2 | 36,528 | 621 |
| S2R | 写 | 40,779 | 2 | 1,079 | 683 |
| MUFU | 写 | 27,730 | 2 | 10,893 | 2,031 |
| SYNCS | 写 | 2,003 | 2 | 1,376 | 250 |
| LDG | 读释放 | 151,788 | 2 | 6,204 | 1,132 |
| 全部 opcode | 写 | 2,064,331 | 2 | 348,991 | 117,899 |
| 全部 opcode | 读释放 | 459,004 | 2 | 176,964 | 6,792 |

达到 2 拍的 466,890 个写 claim 和 183,756 个读释放 claim，在等待前全部没有 EG。等待者自身可以结束 group。例如 LDG 写 claim 的 17,907 个最短样本中，有 10,483 个等待者带 EG。个别 opcode 的观测下限更高，例如 POPC 写为 3，LDSM 写为 7。LDG 写后为 W1 的配对有 237,296 处；这些等待都排在更后面。成品库采用的间距与 GB202 的相邻等待探针相符，探针中可行的 W1EG 紧邻等待在两库中出现 0 次。[可定位指令对](data/cublas_sb_wait_sm120/examples.csv) · [GB202 探针](../../tests/asm_construct/probe_scoreboard_claim_visibility.py)

再按 `nvdisasm -c -lrm wide -hex` 的 GPR、UGPR、PRED、UPRED 读写标记查真正的寄存器消费者。统计同一直线窗口中，无谓词写 claim 的第一个实际读者；若第一个读带谓词则放弃这条边，覆盖寄存器字、标签和控制流均限制追踪。宽写的多个字只计一次。1,801 个 ELF 的反汇编共 12,474,653 条指令，得到 1,677,408 条边，最短亦为 2。370,669 条两拍边的读者**全部**在自己指令上等对应 SB。LDG 有 422,111 条边，其中 11,117 条两拍边（8,609 条紧邻 W2，2,508 条 W1+W1）。例如 libcublas cubin 10 的 GEMV 在 0xf10 用 `LDG.E.128 R20,…` 写 R20～R23，0xf20 的 `DMUL R24,R22,R18` 等 SB2 后取 R22。[首读统计](data/cublas_sb_wait_sm120/first_read.csv.gz) · [逐条反汇编实例](data/cublas_sb_wait_sm120/first_read_examples.csv)

上次出错的 FP32 GEMM 原版位于 libcublasLt cubin 44。第 235 条 `@P0 LDG.E.CONSTANT R7,…` 写 SB5，编码 W1。第 236、237、238 条 FMUL 各自用 W1，依次等 SB2、SB3、SB4。第 239 条 `@P0 FMUL R17,R7,R38` 才等 SB5，编码 W3EG。故 235→239 的 gap 为 4，中间没有 EG。[重排反例及对照实验](../../ASSEMBLER_MANUAL.md#51-automatic-control-codes)

显式 `DEPBAR.LE SBn,k` 自己也能读取 SB 计数。在等待前无其他匹配 req 的直线窗口中，找到 70 处 W1 的 LDGDEPBAR 紧接同号 DEPBAR.LE，其中 45 处阈值为 0。另有 1,858 处 W1 的 DMMA 紧接同号 DEPBAR.LE，阈值为 7、15 或 31。这些一拍样本的 producer 均无 EG。例如 libcublas cubin 193 的 BF16 GEMM 中，0x12d40 的 LDGDEPBAR 写 SB0，0x12d50 的 DEPBAR.LE SB0,0 自身的普通 req mask 为零。[显式计数等待统计](data/cublas_sb_wait_sm120/depbar_operands.csv.gz) · [阈值与 PC](data/cublas_sb_wait_sm120/depbar_adjacent_examples.csv)

可用 `python3 tools/sm120_cublas_sb_wait.py "$work/elf" "$work/stats"` 和 `python3 tools/sm120_cublas_sb_raw.py "$work/live" "$work/stats" -j 12` 复算。输入目录的生成命令沿用[原始 ELF 与寄存器标记提取步骤](cublas_fixed_raw_schedule_zh.md#数据与复现)。

## 用来源明确的 ptxas 对照

本机 ptxas 13.4.59，`-O3 -arch=sm_120`。构造 k 个独立 accumulator，每个展开 12 次相同的 `fma.rn.f32 x,x,a,b`，a、b、初值从 global 读，最终各写回一次。表中只计 FFMA，实际产物恰好每条链 12 个。可由下方源码生成器复现。

| 独立链数 | ptxas 发出的 FFMA 控制码 |
|---:|---|
| 1 | 11 × W4EG，1 × W5EG |
| 2 | 12 × W1，11 × W3EG，1 × W4EG |
| 4 | 44 × W1，2 × W2，1 × W2EG，1 × W3EG |
| 8 | 86 × W1，10 × W4EG |

四链是区分候选规则的最小对照。PC 0xd0 的 FFMA 带两个源 reuse，编码 W2；0x350 的 FFMA 无 reuse，编码 W2EG；0x390 的 FFMA 同样无 reuse，却编码 W2。三处的后继 req 都是零。第一个后继和第二个后继均为 FFMA，第三个后继为 STG。仅给出本条 opcode、stall、是否能 reuse 和后继 req，仍不足以复原选择。八链中开头还连续出现了相依的 FFMA，链数衡量源程序可用的 ILP，最终顺序由 ptxas 决定。

## 对基础求解器的含义

1. 先根据依赖求 issue gap 和必须等待的事件，再按指令 class 枚举合法的 `opex`。默认 W1。n=12～15 时只能选 EG；若与显式 reuse 同时冲突，需要拆分 gap 或报告不可编码。
2. 作为有数据支持的软偏好，对普通标量 FFMA、IMAD、IADD 的 n=3～5 首选 EG，对 n=2 首选 W2。对 LDG 和分支在 n≤11 时首选普通 Wn。tensor、uniform、特殊填充序列宜单列。这个策略用于选择同样满足约束的编码，尚未验证其对应用吞吐的最优性。
3. 保留 scoreboard 的 req 与 EG 的独立性；所需 RAW/WAR/WAW gap 保守按 n 兑现。RTX 5090 单 warp NOP/FADD 对照中仅 W1EG 对 W1 慢一拍，W2～W6 翻转 EG 都未改变测得的发射间隔。把每个 EG 额外计入一个安全拍会低估某些必须编码的 stall。[配对实测](cublas_fixed_raw_schedule_zh.md#把-yield-计入发射间隔)

## 复现

沿用先前的 cuBLAS 提取命令，解出 ELF 后直接运行 `python3 tools/sm120_cublas_end_group.py "$work/elf" "$work/end_group"`。直方图的 `upper` 是原始 [124:122]，`next_req=-1` 是节尾。合并库中的静态位置保留各自权重。[统计工具](../../tools/sm120_cublas_end_group.py) · [提取命令](cublas_fixed_raw_schedule_zh.md#数据与复现)

以下 Python 输出到 `chains.ptx`，再用 `ptxas -O3 -arch=sm_120 chains.ptx -o chains.cubin` 和 `nvdisasm -c -hex chains.cubin` 检查每个 FFMA 的原始高字，`(hi >> 41) & 31` 即 usched。

~~~python
print('.version 9.0\n.target sm_120\n.address_size 64')
for k in [1,2,4,8]:
 print(f'.visible .entry chains{k}(.param .u64 buf) {{\n.reg .b64 p; .reg .f32 x<{k}>, a, b;\nld.param.u64 p,[buf];')
 for j, r in enumerate(['a','b',*(f'x{i}' for i in range(k))]):
  print(f'ld.global.f32 {r},[p+{4*j}];')
 for _ in range(12):
  for i in range(k):
   print(f'fma.rn.f32 x{i},x{i},a,b;')
 for i in range(k):
  print(f'st.global.f32 [p+{4*i}],x{i};')
 print('ret; }')
~~~
