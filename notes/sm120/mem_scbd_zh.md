# sm120 的 MEM_SCBD、MEM_SCBD_TYPE 与 MIN_WAIT_NEEDED

<!-- notes-status -->
**Status:** active
**Evidence:** mixed
**Tier confidence:** medium
**Last verified:** 2026-12-13
**Probe:** [分类与静态统计](../../tools/sm120_mem_scbd.py)、[双 warp BAR 探针](../../tests/asm_construct/probe_sm120_barwait.py)
**Open items:** SOURCE 到 SINK 的匹配范围、BAR 延迟阻塞的后继集合及各自的最短安全间隔

## 结论

sm120 有 **8 种组合**。第一列可作为内存顺序角色的线索，第二列把普通访存、
控制流和少数同步形式进一步分开。两列不足以推导 BAR 的等待规则。
特别是 `BAR` 自身属于 `NONE / BARRIER_INST`，与 `MOV` 同组。
`MEMBAR` 和 `UTMASTG` 都是 `SINK / BARRIER_INST`，但前者的
`MIN_WAIT_NEEDED` 为 6，后者为 1。

下文先给出 dump 里能直接核对的规律，再用 Triton 原生控制字与 GB202
实验检验它们对调度的解释力。末尾列出全部助记符。

[NCU 逐 PC 对照](bar_defer_blocking_zh.md)进一步验证了 97 个样例。
91 个 NONE 样例里有 26 个在延迟阻塞下仍会等待。UMOV 的全部 4 个 CLASS
都能复现。该组实验中，能提前推进的指令恰好对应 NCU 的 alu、fma、
uniform 和 tensor 执行计数增量。

## 字段间有哪些约束

- [枚举](../../sm120_instructions.txt#L281)中 `MEM_SCBD` 有 7 个值，
  `SOURCE_SINK_RD` 没有实例。4 个 `MEM_SCBD_TYPE` 均有实例。
  `BARRIER_INST` 覆盖 1,251 个形式，其中 1,215 个角色是 `NONE`。
  应把它当作常见分类值，不能据此判定一条指令有屏障语义。
- 所有 760 个 `INST_TYPE_COUPLED_MATH` 形式均为 `NONE / BARRIER_INST`，
  无 `VIRTUAL_QUEUE`。另有 455 个 decoupled 形式也在这一组。
  其余 199 个非 `NONE` 形式全部是 decoupled 且带有 VQ。
- `NON_BARRIER_INT_INST` 恰好分两支。110 个 `MEM_INST` 全在
  `mio_pipe`，VQ 为 AGU（54）、AGU_UNORDERED_WR（34）或 ATOM_UNORDERED（22）。
  49 个 `BB_ENDING_INST` 全在 `cbu_pipe / VQ_CBU`。两个逆命题都不成立。
  `LDL STL LDGSTS` 也走 AGU 系列队列，`BSSY BSYNC WARPSYNC` 也走
  VQ_CBU，它们全是 `NONE`。不能用管线或 VQ 反推这两类。
- 同一助记符的 `MEM_SCBD` 全部一致。只有 `SYNCS` 跨两个 TYPE。
  [syncs_cctl_ 与 syncs_cctl_all_](../../sm120_instructions.txt#L97010)
  属于 `ALL`，其余 `arrive / flush / ld / phasechk / tcnt / uniform_cas /
  uniform_exch / uniform_ld` 属于 `BARRIER_INST`。`ALL` 仅见于这两个
  CCTL 形式及 `FENCE` 的两个形式。
- 同一助记符的 `MIN_WAIT_NEEDED` 有 8 处例外。IADD、IMNMX、ISETP、MOV、
  SEL 各有 0 和 2，RPCMOV 读 PC 为 0、写 PC 为 6，TTULD 有 1 和 2，
  CCTL 有 1、8、11。8 和 11 分别来自 `cctl_c_ivall_wball_nosrc_` 和
  `cctl_i_ivall_wball_nosrc_`。统计保留原始 0，不经过调度器的最小值归一化。

### SOURCE 的方向和实际控制字

| MEM_SCBD | 指令 | FORMAT 可用声明槽位 | Triton native 实际使用 |
|---|---|---|---|
| `SOURCE_RD` | UTMACMDFLUSH | 仅 src_rel_sb | 490 条仅 rd |
| `SOURCE_WR` | FENCE | 仅 dst_wr_sb | 318 条仅 wr |
| `SOURCE_SINK_WR / ALL` | SYNCS.CCTL | rd、wr 均可用 | 116 条仅 wr |
| `SOURCE_SINK_WR / BARRIER_INST` | 其余 SYNCS | flush、uniform_ld 仅 wr，其余两个槽位均有 | 256 条仅 wr、116 条仅 rd、92 条两者均用 |
| `SINK` | MEMBAR、四种 UTMA 操作 | 仅 src_rel_sb | 此行仅列 FORMAT |

`SOURCE_RD` 均有 rd 槽，`SOURCE*_WR` 均有 wr 槽。后缀与可用槽位相符，
实际声明仍取决于具体控制字。例见 [trans4d](triton_test_core_handoff_zh.md)
perm1 的 i233，`SYNCS.ARRIVE.TRANS64 RZ, ...` 使用 `[7:1:{1}:1:0]`。
同一内核 i275 的 FENCE 声明 wr=1，i276 的 BAR 通过 req={1} 等它，
i277 才是 UTMASTG。仅凭 SOURCE、SINK 字样无法还原这条依赖链，
也无法确定硬件是否直接实现了这些分类。

## BAR 后哪些指令可以先走

### Triton test_core 静态统计

取[全量运行目录](triton_test_core_handoff_zh.md)的 9,238 对内核。
只选无谓词、无显式线程数的 `BAR.SYNC.DEFER_BLOCKING 0`。
沿指令地址顺序累计 stall，累计到 6 或遇到首条非 NONE 即停止。
统计单位为静态 BAR 位置，每处至多记一次命中。未模拟分支、谓词、
实际发射及动态等待。此版 ISA 的所有低 12 位 opcode 对这两个字段都无歧义，
脚本会先验证这一点。

| 镜像 | BAR 总数 | 下一条距 BAR 1–5 | 距 BAR 1–5 内出现非 NONE | 首条非 NONE 的分布 |
|---|---:|---:|---:|---|
| native | 29,140 | 15,617 | 0 | 无 |
| 旧版 scheduled | 29,140 | 16,838 | 859 | EXIT 561、BRA 76、UTMALDG 116、UTMASTG 106 |
| 两类间隔 scheduled | 29,140 | 15,950 | 0 | 无 |

native 在这个窗口中出现的指令全部是 coupled math。旧版 scheduled 中另有
`NONE` 的 BSSY、LDCU、DFMA 进入窗口。859 处是相对 native 的静态差异，
不能直接算作错误。旧版 106 处 UTMASTG 的间隔都为 1，其中两个 int32 trans4d
用例实测读到转置前的旧值，间隔 5 仍有失败，6–8 未见失败。

另按下文的两类发射间隔检查同一窗口，遇首条 MIO 即停止。累计不足 6 周期
的 BAR 在 native、旧版和新版中分别有 0、1,169 和 0 处。这个口径也会
统计 `MEM_SCBD=NONE` 的 MIO 指令。新版 106 处紧邻的 UTMASTG 均为间隔 6。

### GB202 双 warp 对照

单 CTA，64 线程。线程 32 先将共享字清零，全 CTA 同步。warp 1 再延迟
100 条 stall 10 的 NOP，由线程 32 写 1。两个 warp 都在测试 BAR 前读时钟，
在待测指令后再次读时钟，最后才用 req 等待待测指令的 SB2 并保存结果。
下表以 warp 0 第一次读时钟为原点，warp 1 的第一次读数中位数为 1,006。
BAR stall 为 10，待测指令 stall 为 8，每项运行 64 次。

| BAR 模式 | 待测指令（每项独立运行） | warp 0 第二次读数中位数 | 早于 warp 1 第一次读数 |
|---|---|---:|---:|
| DEFER_BLOCKING | MOV、UIADD3 | 23 | 各 64/64 |
| DEFER_BLOCKING | UMOV、NOP、MUFU.RCP、MEMBAR、FENCE、UTMACMDFLUSH、LDS | 1,033 | 各 0/64 |
| 普通 SYNC | MOV | 1,033 | 0/64 |

**UIADD3 与 UMOV 是关键对照。** 两者都是 `NONE / BARRIER_INST`、wait 0、
`udp_pipe`、`INST_TYPE_COUPLED_MATH`，但后续时钟能否提前读取不同。
[latency 表](../../sm120_latencies.txt#L214)将 UMOV 单列在
`ULDC_VOTEU_UMOV_ULEPC`，从 `UDP_subset` 排除。这个分组值得追查，
尚未证明它决定 BAR 的行为。

在 BAR 和 LDS 的 EG 均为 0 时，固定 `LDS R14, [RZ]`，扫 BAR stall 1–6。两种 BAR 模式
在 1–4 时每档均有 64/64 次读到 0，5、6 时均有 64/64 次读到 1。
普通 SYNC 在 1–4 时后续时钟已经延迟，LDS 仍然读到旧值。
因此时钟只能说明执行推进到了哪里，数据是否正确需要单独测。
这个 LDS 探针的分界也不能推广到 UTMASTG。

[BARWAIT_Occupancy](../../sm120_latencies.txt#L524) 给 BAR 标 6、其余操作标 1。
原先按 base pipe 匹配会漏掉 BAR → UTMASTG，给所有 BAR 强制单条
stall 6 又会排除大量 native 序列。

### 调度器采用的两类发射间隔

按匹配到的指令形式读取 `MIN_WAIT_NEEDED`，约束到同类下一条指令的
累计 stall。中间另一类的指令可以贡献间隔。每条 CFG 路径都要满足下限。

| 类别 | 判据 |
|---|---|
| fixed | `INST_TYPE_COUPLED_MATH` 中除下列五条外的指令 |
| MIO | 所有 decoupled，以及 `UMOV ULEPC VOTEU NOP DEPBAR` |

这套分类只用于发射间隔。它符合 [97 组 NCU 观察](bar_defer_blocking_zh.md)，
没有改变 scoreboard、寄存器依赖或 reuse 的分类。MIO 在这里是调度分类名，
不能据此推断五个特例的实际执行单元。普通 `BAR.SYNC` 自身至少 W6，以挡住
紧随的 fixed 指令。`DEPBAR` 自身仍至少 W4。带 `DEFER_BLOCKING` 的 BAR
可在 W1 后发射 UIADD3，若 UIADD3 为 W5，下一条 UTMASTG 的累计间隔就为 6。
各条指令的硬件最短安全距离仍需单独测量。

### 去掉 DEFER_BLOCKING 和切换 END_GROUP

在同一个双 warp 探针上交叉改变 BAR 模式、BAR 的 EG、后继的 EG 和两条
指令各自的 stall。Wn 表示 `[...:n:0]`，WnEG 表示 `[...:n:1]`。
原始编码中 DEFER_BLOCKING 为 bit 80，END_GROUP 为 bit 109 的反值。
[逐配置结果](data/barwait_controls_5090.csv)共 1,268 组，每组 64 次。
`CLOCK` 表示让第二条 CS2R 紧跟 BAR，`early` 为它早于 warp 1 首次读时钟的
次数，`old` 为 warp 0 的 lane 0 读到共享字 0 的次数。

**长间隔下，去掉 DEFER_BLOCKING 消除了 UIADD3 和 UMOV 的时间差。**
固定 BAR stall 10、后继 stall 8。每行分别测试两条指令的 EG 组合
00、01、10、11，四种组合结果一致。表中次数按每种组合单独计算。

| BAR 模式 | 后继 | warp 0 第二次读数中位数 | 提前次数 |
|---|---|---:|---:|
| SYNC | UIADD3 | 1,033 | 0/64 |
| SYNC | UMOV | 1,033 | 0/64 |
| SYNC.DEFER_BLOCKING | UIADD3 | 23 | 64/64 |
| SYNC.DEFER_BLOCKING | UMOV | 1,033 | 0/64 |

直接接 CS2R 时，普通 SYNC 下中位数为 1,025，DEFER_BLOCKING 下为 15。
两者分别加 8 都与 UIADD3 行相符。测得的是后续指令推进时间，不能由此
精确定位 UIADD3 本身的执行阶段。

**临界间隔下，EG 会改变能否观察到 BAR 等待。** 下表同一列只改 BAR 的
控制字。UMOV 和 LDS 自身固定为 W8。每格 64 次，读数为中位数。

| 观测量 | W4 / W4EG | W5 | W5EG | W6 / W6EG |
|---|---:|---:|---:|---:|
| SYNC → CS2R 时钟 | 9 | 1,025 | 10 | 1,025 |
| SYNC.DEFER_BLOCKING → UMOV → CS2R 时钟 | 17 | 1,033 | 18 | 1,033 |
| 两种模式各自的 LDS 旧值次数 | 64 | 0 | 64 | 0 |

普通 SYNC 的 W5EG 后接 LDS W8 时，LDS 已读到 0，但后面的 CS2R 读数为
1,025。去掉 DEFER_BLOCKING 也不能挽回已经提前执行的 LDS。

**EG 的位置有影响。** 在 BAR 和 LDS 之间插入一条独立 UIADD3。两种
BAR 模式下，以下每行对两个模式各重复 64 次，LDS 均为 W8。

| BAR | UIADD3 | LDS 旧值次数 |
|---|---|---:|
| W2 | W3 | 0 |
| W2EG | W3 | 0 |
| W2 | W3EG | 64 |
| W2EG | W3EG | 64 |

把 LDS 换成直接读时钟也能看到这个区别。普通 SYNC W2 后接 UIADD3 W3，
其后 CS2R 读数为 1,025。只改成 UIADD3 W3EG，读数降到 10。
反过来，只翻转 LDS **自身**的 EG，从未改变该条 LDS 的读值。

### 双 warp 探针内的经验拟合

取 BAR 至观察指令 X 之前的控制字序列，包含 BAR，不含 X。令 D 为其
stall 总和，其中每个 W1EG 按 2 计，其余 Wn 和 WnEG 均按 n 计。
W1EG 多一拍也见于[单 warp 对照](cublas_end_group_zh.md)。
用下面的条件描述 X 能否在这个探针中观察到等待。

```text
visible(X) = D >= 5 + END_GROUP(X 的直接前驱)
```

- 对两种模式的 LDS，visible 为真时读到 1，否则读到 0。
- 普通 SYNC 下，如果待测指令或后面的 CS2R 已满足 visible，则第二次读时钟晚。
  直接接 CS2R 的版本只检查 CS2R。
- DEFER_BLOCKING 下，只有满足 visible 的 UMOV 或 LDS 让读时钟变晚。
  这批序列内的 UIADD3、MOV 和 CS2R 都能提前推进。

这组条件符合全部 1,268 组时钟早晚和其中 680 组 LDS 的读值。
包括 BAR 后插入 UIADD3 或 UIADD3 加 MOV，将 4、5、6 分拆为所有正整数
间隔并遍历 EG 的 400 组。CSV 的 `middle` 列依次给出这些中间指令的控制字。
这些是本探针的经验边界。它们不证明硬件在哪一级检查等待，也不能把 W5
或 W1EG 多出的一拍当作跨内核调度保证。

### DEFER_BLOCKING 能提前执行多少条指令

在 [双 warp 探针](../../tests/asm_construct/probe_sm120_barwait.py)中，BAR 前
将 UR12 清零，BAR W10 后连续执行 N 条 `UIADD3 UR12, UR12, 1, URZ`，
每条 W8。读取时钟后检查两个 warp 的 64 个线程都得到了 N。另一组在末尾
读时钟之前插入一条 `UMOV UR14, UR12`。每种配置另做一次 BAR 及链中各条
指令都设 EG 的对照。未设 EG 和全设 EG 结果相同。

[56 组原始数据](data/barwait_chains_5090.csv)，每组 64 次。以 warp 0
第一次读时钟为原点，warp 1 到达前的读数中位数为 1,006。表中为 warp 0
第二次读时钟的中位数。

| BAR 模式与链尾 | N=1 | N=2 | N=8 | N=32 | N=64 |
|---|---:|---:|---:|---:|---:|
| SYNC，直接读时钟 | 1,033 | 1,041 | 1,089 | 1,281 | 1,537 |
| SYNC.DEFER_BLOCKING，直接读时钟 | 23 | 31 | 79 | 271 | 527 |
| SYNC.DEFER_BLOCKING，先 UMOV 再读时钟 | 1,033 | 1,033 | 1,033 | 1,033 | 1,033 |

延迟阻塞时，至少 64 条相互依赖的 UIADD3 连同后续 CS2R 都能在另一 warp
到达前执行。插入 UMOV 后，即使前面已有 64 条 UIADD3，后续时钟仍会等。
实测排除了“只放行第一条指令”，也排除了“只放行第一个 EG 组”。
这些数据支持部分指令能继续执行、等待状态仍然保留的解释。尚未确定哪些
指令触发阻塞的完整条件，也未探测能提前执行的条数上限。

### UTMASTG 的共享内存读取与 UTMACMDFLUSH

[独立 1D TMA 探针](../../tests/asm_construct/probe_sm120_bar_utmastg.py)
用一个 CTA 的两个 warp 访问同一块 128 B 共享内存。warp 1 先清零，全 CTA
同步，延迟 160 条 W10 NOP 后将 32 个字写成 1。两个 warp 都经过
MEMBAR.ALL.CTA 和 FENCE.VIEW.ASYNC.S，等 FENCE 的 wr 后读时钟 T0，
再进入测试 BAR。仅 warp 0 发出 UTMASTG.1D。全局输出预填 0xff，防止把
没有写入误判为复制了旧值 0。

```text
BAR.SYNC[.DEFER_BLOCKING] 1
UTMASTG.1D W10
CS2R T1 W10
[可选] LDS 逐 lane 读取相同的 32 个字，CS2R T2 经 req 等待 LDS
UTMACMDFLUSH W8
CS2R T3
DEPBAR.LE SB0, 0
```

[40 组数据](data/bar_utmastg_5090.csv)，每组 64 次。下表固定
DEFER_BLOCKING，时间为相对 warp 0 的 T0 的中位数。warp 1 的 T0 为 1,609。
T3 在显式 DEPBAR 前采样。旧块指 32 个字全部为 0，新块指全部为 1。

| BAR | T1 | FLUSH 前的 T2 | FLUSH 后的 T3 | LDS 新块 | TMA 旧块 |
|---|---:|---:|---:|---:|---:|
| W1 | 16 | 无 LDS | 1,636 | — | 64/64 |
| W1 | 16 | 1,656 | 1,672 | 64/64 | 64/64 |
| W6 | 1,638 | 无 LDS | 1,656 | — | 0/64 |
| W6 | 1,638 | 1,676 | 1,692 | 64/64 | 0/64 |

W1 且无 LDS 的序列中，两个时钟之间只有 UTMACMDFLUSH。T1 提前而 T3
延后，说明在 FLUSH 处能观察到等待。加上 LDS 后，**FLUSH 之前已经确认
同一块共享内存全为 1，但 TMA 仍然送出了全 0**。因此只保证 FLUSH 足够晚
无法保证 UTMASTG 读到新值。W6 时 T1 已经延后，TMA 也送出了全 1。
时钟只定位执行推进的边界，没有直接测量 TMA 内部采样共享数据的时刻。

### 回到 trans4d 的 UTMASTG

[真实内核对照](data/trans4d_bar_controls_5090.csv)只改输出 BAR 的
DEFER_BLOCKING、stall 和 EG。每格为 perm1、perm18 各自 native、scheduled
四个基准的失败次数之和，每个基准 16 份镜像交错执行 500 次，每格共
32,000 次。启动位置和竞争会改变失败率。

| BAR 模式 | W4 | W4EG | W5 | W5EG | W6 | W6EG |
|---|---:|---:|---:|---:|---:|---:|
| SYNC | 9,725 | 9,138 | 439 | 10,331 | 0 | 0 |
| SYNC.DEFER_BLOCKING | 7,650 | 9,810 | 534 | 9,682 | 0 | 0 |

全部 951,143 个错误元素均为转置前旧值。两种模式下 W5EG 的失败次数都显著
多于 W5，且 **W5 本身也会失败**。对这两个内核，保留 BAR 到 UTMASTG
至少 6 周期的建议。去掉 DEFER_BLOCKING 或清除 EG 均不足以替代该间隔。

### 固定 BAR 到 FLUSH 的总间隔

[第二轮真实内核对照](data/trans4d_store_gaps_5090.csv)保留
DEFER_BLOCKING，分别只改 BAR 和紧随的 UTMASTG 的 stall。两处 EG 均为 0，
其余指令、req、rd 和 wr 不动。每格仍为四个基准合计 32,000 次的失败数。

| BAR → UTMASTG | UTMASTG → FLUSH 为 1 | 为 6 | 为 11 |
|---|---:|---:|---:|
| 1 | 6,891 | 10,296 | 10,013 |
| 6 | 0 | 0 | 0 |

`1+6` 和 `6+1` 的编码间隔都为 7。只有在 UTMASTG 前留够间隔的后一组
全过。全部 519,603 个错误元素都与对应的转置前旧值一致。失败率随镜像和
竞争变化，不能据此断言推迟 FLUSH 本身会增加失败率。调度时应独立保护
BAR → UTMASTG，保留原有的 FLUSH 和 DEPBAR 完成协议。

## 复现和完整分类

```bash
python3 tools/sm120_mem_scbd.py --check
python3 tools/sm120_mem_scbd.py --csv > /tmp/sm120_mem_scbd.csv
python3 tools/sm120_mem_scbd.py --core /tmp/coupled-math.4piEc8yl/core
CUDA_VISIBLE_DEVICES=0 python3 tests/asm_construct/probe_sm120_barwait.py --repeats 64
CUDA_VISIBLE_DEVICES=0 python3 tests/asm_construct/probe_sm120_barwait.py --controls --repeats 64
CUDA_VISIBLE_DEVICES=0 python3 tests/asm_construct/probe_triton_trans4d.py /tmp/coupled-math.4piEc8yl/core \
    --bar-controls --gaps 4 5 6 --copies 16 --repeats 500
CUDA_VISIBLE_DEVICES=0 python3 tests/asm_construct/probe_sm120_barwait.py --chains --repeats 64
CUDA_VISIBLE_DEVICES=0 python3 tests/asm_construct/probe_sm120_bar_utmastg.py --repeats 64
CUDA_VISIBLE_DEVICES=0 python3 tests/asm_construct/probe_triton_trans4d.py /tmp/coupled-math.4piEc8yl/core \
    --gaps 1 6 --store-gaps 1 6 11 --copies 16 --repeats 500
```

前两条仅依赖仓库中的 [ISA 数据](../../assembler/targets/sm120/isa.json.gz)。
带运行目录参数的命令依赖保留的 Triton 镜像。所有 probe 命令需要 sm120 GPU。

按每个形式自身的 PROPERTIES 统计 1,012 个 CLASS 和 402 个 ALTERNATE CLASS，
共有 259 个不同助记符。备选类未继承文本中前一个 CLASS 的属性。
各行内部按助记符去重，跨行可重复。各组的助记符数相加为 260，因为
SYNCS 出现两次。CSV 逐形式保留 class 名、opcode、管线、VQ 和可用声明槽位。

<!-- sm120_mem_scbd begin -->

| MEM_SCBD | MEM_SCBD_TYPE | 主类 | 备选类 | 合计 | 助记符数 | MIN_WAIT_NEEDED（形式数） |
|---|---|---:|---:|---:|---:|---|
| `NONE` | `BARRIER_INST` | 865 | 350 | 1215 | 226 | 0 (717)、1 (399)、2 (32)、4 (5)、5 (25)、6 (35)、8 (1)、11 (1) |
| `NON_BARRIER_INT_INST` | `BB_ENDING_INST` | 28 | 21 | 49 | 12 | 5 (49) |
| `NON_BARRIER_INT_INST` | `MEM_INST` | 93 | 17 | 110 | 13 | 1 (110) |
| `SINK` | `BARRIER_INST` | 14 | 13 | 27 | 5 | 1 (24)、6 (3) |
| `SOURCE_RD` | `BARRIER_INST` | 1 | 0 | 1 | 1 | 1 (1) |
| `SOURCE_SINK_WR` | `ALL` | 2 | 0 | 2 | 1 | 1 (2) |
| `SOURCE_SINK_WR` | `BARRIER_INST` | 7 | 1 | 8 | 1 | 1 (8) |
| `SOURCE_WR` | `ALL` | 2 | 0 | 2 | 1 | 1 (2) |

### `NONE` / `BARRIER_INST`

| MIN_WAIT_NEEDED | pipe | 形式数 | 助记符 |
|---:|---|---:|---|
| 0 | `cbu_pipe` | 5 | `ACQBULK ACQSHMINIT ELECT` |
| 0 | `fe_pipe` | 8 | `CSMTEST NOP PMTRIG VOTE_VTG` |
| 0 | `fmalighter_pipe` | 89 | `FADD FADD32I FFMA FFMA32I FHADD FHFMA FMUL FMUL32I FSWZADD IDP IDP4A IMAD IMUL IMUL32I VIADD` |
| 0 | `fp16_pipe` | 103 | `HADD2 HADD2_32I HFMA2 HFMA2_32I HMMA HMNMX2 HMUL2 HMUL2_32I HSET2 HSETP2 MXQMMA OMMA QMMA` |
| 0 | `int_pipe` | 276 | `BMSK CS2R F2FP F2IP FMNMX FSEL FSET FSETP I2FP I2I I2IP IABS IADD IADD3 IADD32I IMMA IMNMX ISCADD ISCADD32I ISETP LEA LEPC LOP LOP3 LOP32I MOV MOV32I MOV64IUR P2R PLOP3 PRMT PSETP R2P RPCMOV SEL SGXT SHF SHL SHR VIMNMX VOTE` |
| 0 | `mio_pipe` | 1 | `ERRBAR` |
| 0 | `udp_pipe` | 235 | `CS2UR R2UR UBMSK UBREV UCGABARGET UCGABARSET UCGABARWAIT UCGABAR_GET UCGABAR_SET UCGABAR_WAIT UCLEA UF2F UF2FP UF2I UF2IP UFADD UFFMA UFHADD UFHFMA UFLO UFMNMX UFMUL UFRND UFSEL UFSET UFSETP UI2F UI2FP UI2I UI2IP UIABS UIADD3 UIADD3.64 UIMAD UIMNMX UISETP ULEA ULEPC ULOP ULOP3 ULOP32I UMOV UP2UR UPLOP3 UPOPC UPRMT UPSETP UR2UP USEL USGXT USHF USHL USHR UVIADD UVIMNMX VOTEU` |
| 1 | `cbu_pipe` | 9 | `BSSY NANOTRAP PREEXIT RTT` |
| 1 | `fma64lite_pipe` | 21 | `CLMAD DADD DFMA DMMA DMUL DSETP` |
| 1 | `int_pipe` | 1 | `MOVM` |
| 1 | `mio_pipe` | 324 | `AL2P ALD ARRIVES AST B2R BREV CCTL CCTLL CCTLT F2F F2I FCHK FLO FOOTPRINT FRND GETLMEMBASE I2F IPA ISBERD ISBEWR LDC LDGDEPBAR LDGMC LDGSTS LDL LDTRAM MATCH MUFU OUT PIXLD POPC QSPC R2B REDAS S2R SETCTAID SETLMEMBASE SHFL STAS STL SUATOM SULD SUQUERY SURED SUST TEX TLD TLD4 TMML TXD TXQ` |
| 1 | `ttu_pipe` | 4 | `TTUCCTL TTUGO TTULD TTUST` |
| 1 | `udp_pipe` | 40 | `LDCU REDUX S2UR UBLKCP UBLKPF UBLKRED UCGABARARV UCGABAR_ARV UMEMSETS USETMAXREG USETSHMSZ UTMACCTL UVIRTCOUNT` |
| 2 | `int_pipe` | 30 | `IADD IMNMX ISETP MOV SEL` |
| 2 | `ttu_pipe` | 2 | `TTUCLOSE TTULD` |
| 4 | `fe_pipe` | 4 | `DEPBAR` |
| 4 | `ttu_pipe` | 1 | `TTUMACROFUSE` |
| 5 | `cbu_pipe` | 24 | `BMOV BSYNC ENDCOLLECTIVE NANOSLEEP WARPSYNC YIELD` |
| 5 | `int_pipe` | 1 | `IDE` |
| 6 | `int_pipe` | 5 | `RPCMOV` |
| 6 | `mio_pipe` | 27 | `BAR CGAERRBAR` |
| 6 | `ttu_pipe` | 1 | `TTUOPEN` |
| 6 | `udp_pipe` | 2 | `UGETNEXTWORKID` |
| 8 | `mio_pipe` | 1 | `CCTL` |
| 11 | `mio_pipe` | 1 | `CCTL` |

### `NON_BARRIER_INT_INST` / `BB_ENDING_INST`

| MIN_WAIT_NEEDED | pipe | 形式数 | 助记符 |
|---:|---|---:|---|
| 5 | `cbu_pipe` | 49 | `BPT BRA BREAK BRX BRXU CALL EXIT JMP JMX JMXU KILL RET` |

### `NON_BARRIER_INT_INST` / `MEM_INST`

| MIN_WAIT_NEEDED | pipe | 形式数 | 助记符 |
|---:|---|---:|---|
| 1 | `mio_pipe` | 110 | `ATOM ATOMG ATOMS LD LDG LDS LDSM REDG REDS ST STG STS STSM` |

### `SINK` / `BARRIER_INST`

| MIN_WAIT_NEEDED | pipe | 形式数 | 助记符 |
|---:|---|---:|---|
| 1 | `udp_pipe` | 24 | `UTMALDG UTMAPF UTMAREDG UTMASTG` |
| 6 | `mio_pipe` | 3 | `MEMBAR` |

### `SOURCE_RD` / `BARRIER_INST`

| MIN_WAIT_NEEDED | pipe | 形式数 | 助记符 |
|---:|---|---:|---|
| 1 | `udp_pipe` | 1 | `UTMACMDFLUSH` |

### `SOURCE_SINK_WR` / `ALL`

| MIN_WAIT_NEEDED | pipe | 形式数 | 助记符 |
|---:|---|---:|---|
| 1 | `mio_pipe` | 2 | `SYNCS` |

### `SOURCE_SINK_WR` / `BARRIER_INST`

| MIN_WAIT_NEEDED | pipe | 形式数 | 助记符 |
|---:|---|---:|---|
| 1 | `mio_pipe` | 8 | `SYNCS` |

### `SOURCE_WR` / `ALL`

| MIN_WAIT_NEEDED | pipe | 形式数 | 助记符 |
|---:|---|---:|---|
| 1 | `mio_pipe` | 2 | `FENCE` |

<!-- sm120_mem_scbd end -->
