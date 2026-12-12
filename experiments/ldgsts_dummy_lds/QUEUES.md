# LDGSTS 前的占位指令与 LSU 准入

在本地 RTX 5090 和 Modal H100 80GB HBM3 上用同一组 SASS 探针，分开测量请求准入、STS 源寄存器采集和跨 launch 的时序变化。这里的周期均为设备时钟。没有实测 B200。

**结论**　两张卡的有效准入容量不同，却表现出相同的四周期规律。这个规律对已经结束的 launch 中的指令敏感，不能直接当成四个尚未出队的请求。简单的 shared 专用半队列模型缺少支持。另一级队列、循环指针、仲裁相位等解释仍需区分。这里没有触发可归因于缺少占位指令的内存顺序错误。

## 1. Global 能用掉多少准入容量

[queues.py](queues.py) 在两次 CS2R 之间发射独立请求，末尾不等结果。单 warp 的空载基线为 5+2N，四个子核各一个 warp 时取最早起点到最晚终点，基线为 6+2N。每个点预热一次、取 11 次中位数。下表为首次高于基线的 N，N 为每个 warp 发射的条数。

| 流量 | H100 | 5090 |
|---|---:|---:|
| 单 warp，合并 LDG | 16 | 6 |
| 单 warp，STG.128 | 12 | 6 |
| 四 warp，LDG | 15 | 6 |
| 四 warp，LDS、SHFL 或 @!PT LDS | 17 | 6 |

单 warp 的 STG.128 每条有 6 个源寄存器，受压后约 12 周期放行一条。在 H100 上，前 10 条 STG.128 用 25 周期，再加一条 LDG、LDS、SHFL、dummy LDS 或 NOP 都是 27。加两条的总时间分别为 39、38、38、38、29。5090 上，6 条 STG.128 用 28 周期，再加一条分别是 40、39、39、39、30。已经受阻时，没有看到 shared 类能直接利用另一半空槽。绝对膝点还包含已开始服务的请求和测量期间的排出量。

[pressure.py](pressure.py) 复用 [admission.py](admission.py)，让另一个 SMSP 上的 warp 发出 48 条 32 路 bank conflict 的 LDS，阻塞下游。被测 warp 延迟 64 个 NOP 后发射请求。两类请求在 H100 上都能以基线速度连续发 10 条，5090 都能发 5 条。使用第一个超过基线的长度作交叉替换，表内为 9 次中位数。

| 前缀 | 末尾 NOP | 末尾 LDG | 末尾 LDS | 末尾 dummy LDS |
|---|---:|---:|---:|---:|
| H100，10 LDG | 27 | 30 | 29 | 29 |
| H100，10 LDS | 27 | 476 | 476 | 476 |
| 5090，5 LDG | 17 | 35 | 34 | 34 |
| 5090，5 LDS | 17 | 48 | 481 | 481 |

5090 的 48 是双峰分布的中位数，实际范围为 33–481。下游放行速度强烈依赖请求类型和历史。不能从这项差异中推导不同的容量。若只有一半槽位可供 global 使用且没有其他暂存，纯 global 应当更早阻塞，或者在其阻塞时 shared 还能继续发射若干条。两种特征均未见到。未采集 LG throttle 或 short scoreboard 计数器，不能据此确定计数器与物理资源的映射。

## 2. STS 的源数据何时被采集

[latch.py](latch.py) 在 0、2、4、8 条 STG.128 后发出 STS，再插入 0–8 条填充指令，最后用 LDGSTS 拷贝到另一个地址。故意不为 STS 设置读屏障，在 LDGSTS 前或后改写 STS 的源 GPR，读取两个 shared 槽。每点 9 次 × 32 lane。表中为全部读到旧值的最小填充数量，填充用 dummy LDS、LDS、SHFL、STG.32 四种时结果完全一致。

| STG.128 前缀 | H100 拷贝前 / 后改写 | 5090 拷贝前 / 后改写 |
|---:|---:|---:|
| 0 | 0 / 0 | 0 / 0 |
| 2 | 5 / 4 | 4 / 3 |
| 4 或 8 | 8 / 7 | 3 / 2 |

前缀为 4 或 8 时，纯 NOP 填到 8 仍不足。所有未改写的对照组都正确，独立 LDGSTS 的结果也全部正确。这个边界跟着局部拥塞变化，STG 能抵扣采集等待，但不能抵扣 ptxas 的 dummy LDS。**寄存器采集不能单独解释编译器规则**。末尾有 LDGDEPBAR、DEPBAR 和 BAR.SYNC，未直接测量另一线程或 proxy 能首次看见数据的时刻。

## 3. 四周期来自哪里

[period.py](period.py) 将受压序列固定在 H100 的 11 条和 5090 的 6 条。顺序为一条 S、N−k 条 G、k−1 条 S，S 代表 LDS，G 代表 LDG。每组丢掉首次后保留 33 次，按低于 150 周期统计快样本。

| 条件 | H100 出现快样本的 k | 5090 出现快样本的 k |
|---|---|---|
| 基线 | 1、5、9 | 1、5 |
| 全部 S 换成 SHFL 或 dummy LDS | 1、5、9 | 1、5 |
| 计时结束后加一条 LDS | 4、8 | 4 |
| 计时结束后加一条 NOP | 1、5、9 | 1、5 |

上述出现快样本的点均为 17/33，其余为 0/33。另一 warp 的冲突 LDS 数改成 45–52 不改变基线的 k 集合。仅看中位数会漏掉交替现象。

[history.py](history.py) 固定 k=1，只改结束时间戳之后、记录结果之前的指令。每次单 CTA launch 后同步、回读。连续运行某个结尾、与单 NOP 结尾交替、每八次插入一次三种模式各 32 次。每张卡记录 7680 次，逐对统计本次结尾与下次耗时的关系。基线稳定交替，典型快慢值 H100 为 29/477，5090 为 33/481。150 周期阈值位于两簇之间，H100 快样本最大 46、慢样本最小 477，5090 分别为 49、161。

| 本次计时后的附加指令 | 1 条 | 2 条 | 3 条 | 4 条 |
|---|---|---|---|---|
| NOP、有效 LDG、STG、STS、单独 MEMBAR.ALL.CTA | 翻转 | 翻转 | 翻转 | 翻转 |
| LDS、LDS.128、SHFL、dummy LDS | 保持 | 变慢或保持慢 | 变慢或保持慢 | 翻转 |
| @!PT LDG、STG、STS、SHFL | 保持 | 变慢或保持慢 | 变慢或保持慢 | 翻转 |

“翻转”表示本次快则下次慢、本次慢则下次快。对两张卡的 dummy LDS，1 条保持的 52 对为快快 42、慢慢 10，4 条翻转的 52 对为快慢 36、慢快 16。该表描述特定受压探针下的转移。同步之后仍能观察历史效应，不能解释成前一次 launch 的访存还没做完。未定位状态归属，未确认不同 launch 对应的物理 SMSP 或 warp slot。额外插入 SMID 读取和结果写回的试验会扰动该现象。

组合结尾也有重要限制。D 表示 dummy LDS，C 表示 LDGSTS，W 表示 LDGDEPBAR 加 DEPBAR。D×3+C+W 恢复了基线翻转，但单独 W 就会改变基线。D×4+MEMBAR.ALL.CTA 在 H100 恢复翻转，在 5090 上下一次仍是慢样本。因此不能用四周期直接证明 ptxas 修复的 hazard，也不能推断 sm_120 的策略多余。没有测到可证明多出一条四项 FIFO 的独立容量膝点。

## 复现与数据

在本目录执行。远端只上传探针脚本、驱动包装器和本地组装的 cubin。history 的 H100 初版在预热时返回 CUDA 700，最终版本显式提供 LDGSTS descriptor 并在启动时请求额外 shared memory，两张卡重跑通过。未单独定位初版故障原因，未将其作为缺少 dummy LDS 的证据。

```sh
for probe in queues pressure latch period history
do
    python3 "$probe.py"
    modal run remote.py --probe "$probe"
done
python3 summarize.py
```

每个探针对应两个 `<probe>_sm90.csv` 和 `<probe>_sm120.csv` 文件。history 保存逐次数据，period 保存直方图。其余保存各点统计。使用 [summarize.py](summarize.py) 可以离线复核。history 的结尾编码如下。

| 记号 | 指令 |
|---|---|
| N S D H V | NOP、LDS、dummy LDS、SHFL、LDS.128 |
| T C G M | STG、STS、LDG、MEMBAR.ALL.CTA |
| X Y Z U | 被屏蔽的 LDG、STG、STS、SHFL |
| A P B | 有效或被屏蔽的 LDGSTS、NOP，均接 W |
| Q R | D×n 后接有效或被屏蔽的 LDGSTS，再接 W |
| E I | D×n 后接 MEMBAR，或 LDGSTS 后接 D×n 和 W |

## 4. 真实谓词寄存器与 lane 掩码

[predicates.py](predicates.py) 让被测 warp 的全部 32 个 lane 执行同一条指令，按运行时传入的 32 位参数计算每个 lane 的 P0。每种操作和长度的 cubin 固定，只改参数。在计时实验外用一次 @P0 STG 向每个 lane 的独立地址写入线程号，逐个检查了全部 14 个掩码。

下表每格依次表示计时后添加 1、2、3、4 条同类指令，对下一次 launch 快慢状态的影响。X 表示翻转，K 表示保持，L 表示下一次慢。H100 和 RTX 5090 的结果一致。

| @P0 指令 | 0 lane 为真 | 32 lane 为真 | 混合掩码（12 种） |
|---|---|---|---|
| LDS | KLLX | KLLX | KLLX |
| LDG.E.STRONG.GPU | KLLX | XXXX | XXXX |
| STS | KLLX | XXXX | XXXX |
| STG.E.STRONG.GPU | KLLX | XXXX | XXXX |

即使只有 lane 0 或 lane 31 为真，后三种指令也与全真一致。全假时可复现 @!PT 的效果。由此能区分零参与和非零参与，无法仅凭转移表确认硬件是否将全假请求重新路由。此处没有通过分支改变 warp 的 active mask。

每个试次先用两条 dummy LDS 结尾的 launch 令下一次慢，按需用 NOP 结尾的 launch 翻转，再测 @P0 结尾的 launch 和随后的固定 NOP 对照。每个组合两种起始状态各 8 次，顺序随机打乱。每卡 3584 对均符合表中规律。用 150 周期区分快慢，H100 两次读数中快样本最多 46 周期、慢样本最少 472 周期，5090 分别为 78 和 463。原始记录见 [H100](predicates_sm90.csv) 和 [5090](predicates_sm120.csv)。

在本目录运行 `python3 predicates.py` 和 `modal run remote.py --probe predicates` 重新测量。用 `python3 predicates.py --summary` 离线读取 CSV，列顺序为架构、掩码、LDS、LDG、STS、STG。

## 5. 分歧分支与当前路径的有效掩码

[divergence.py](divergence.py) 在被测 warp 的结束时间戳之后执行 BSSY、@!P1 BRA、两个分支和共同的 BSYNC。P1 决定路径，P0 独立控制访存。单个 64 位参数的高低半分别为 P1 和 P0 掩码。用独立验证内核通过 BMOV.32 MACTIVE 和逐 lane STG 检查两条路径的掩码、P0 写回和汇合后的全掩码。另有两条路径都只放 NOP 的对照，全部观察到基线翻转。

实测六种分歧掩码，包括只有 lane 0、只有 lane 31、低半、高半、偶数 lane、除 lane 31 外全部。另测全走 A 和全走 B 两种无分歧对照。one 表示 A 执行 n 条 @P0 访存，B 只执行 NOP。both 表示 A、B 各执行 n 条相同类型的 @P0 访存。n 从 1 到 4，符号沿用上一节。

| 两条路径均非空 | LDS | LDG / STS / STG |
|---|---|---|
| one，A 中 P0 全假，包括只在 B 为真 | KLLX | KLLX |
| one，A 中 P0 至少一个为真 | KLLX | XXXX |
| both，两边 P0 都有真值 | LXLX | XXXX |
| both，恰好一边 P0 全假 | LXLX | KLLX |
| both，两边 P0 都全假 | LXLX | LXLX |

在这些序列里，一个简洁的拟合规则是按每次动态执行的路径计数。令 A 为该路径的 MACTIVE。若 A 为零，分支体被跳过，贡献为零。否则，每条 LDS 贡献 1，每条 LDG、STS、STG 在 `(A & P0) == 0` 时贡献 1，有交集时贡献 0。对路径求和后模 4，余数 0、1、2、3 分别对应翻转、保持、慢、慢。仅在本次探针的同类指令和长度上检验了这一规则。表中没有测量队列物理深度。

每轮随机交错 11,584 对，其中 10,032 对确实发生分歧。每组从两种初始状态各采样 4 次，按实测 current 和 next 的 150 周期阈值分类。[H100](divergence_sm90.csv) 无偏离。[5090 初测](divergence_sm120.csv) 有两对分歧 STS 偏离，均为 470 → 515 周期，分别为仅 lane 0 执行三条和低 31 lane 执行四条。[5090 复测](divergence_sm120_repeat.csv) 这两个组合均通过，另有一对无分歧 STS 偏离（469 → 515）。原因未定。保留所有样本，未按初始状态预设值剔除。

在本目录执行 `python3 divergence.py`、`python3 divergence.py --repeat` 和 `modal run remote.py --probe divergence`。用 `python3 divergence.py --summary` 离线复核，输出每轮的偏离项，以及按 one、both 分组的 LDS、LDG、STS、STG 转移表。问号表示同一配置下的样本无法归为单一模式。

## 6. 不同 subcore 上的贡献能否相加

**不能直接相加。** 相同数量的请求分配给不同 warp，下一次 launch 的压力探针读数可以不同。还可从时序数据恢复 warp 的四组配对。现有证据能说明读数对 subcore 分组敏感，尚不能说明四周期来自四路仲裁或某个四项 FIFO。

### 两个 warp 同步发射

[subcores.py](subcores.py) 使用同一 CTA 的两个 warp。压力侧发出 48 条 32 路冲突 LDS，在第 44 条后等待。读出侧执行原来的计时序列，在读完结束时钟后等待。两侧通过 BAR.SYNC 1 汇合，加四条 NOP 再各用 CS2R 包围四个指令位置。压力侧填 i 条、读出侧填 j 条，剩余位置用 NOP 补齐。压力侧随后还有四条冲突 LDS。分别测试 dummy LDS、实际 LDS、SHFL 和纯 NOP。调换 warp 0 和 1 的角色再测一次。使用仓库已有的 warp 编号模 4 映射，未在主测量内读取硬件 SMSP 编号。

每卡 2400 对读数，两个窗口的起始时钟差全部为零。时钟反映发射窗口，无法确定下游实际服务时刻。current 是读出侧在同步前的耗时，next 是随后的标准双 warp launch 耗时。按实测值低于 150 周期记为快。每卡各有一次 current 与预置状态不符，按实测值计入。纯 NOP 对照均为翻转。CSV 的 w0/w1 列按压力侧和读出侧归一化，reverse=1 时实际 warp 编号互换。

| i + j | 两张卡均观察到的转移 | 每卡样本数，合并三种非 NOP 指令和两个方向 |
|---|---|---:|
| 0 + 0 | 翻转 | 72 |
| 0 + 1 | 保持 | 72 |
| 1 + 0 | 下一次慢 | 72 |
| 0 + 3 | 下一次慢 | 72 |
| 1 + 2 | 保持 | 72 |
| 2 + 1 | 下一次慢 | 72 |
| 3 + 0 | 下一次慢 | 72 |
| 2 + 3 | 下一次快 | 72 |

特别是 1+2 和 2+1 各有 36 个快起点和 36 个慢起点。前者快快、慢慢各 36，后者快慢、慢慢各 36。硬件间也有差异，例如 1+3 在 H100 翻转，在 5090 下一次慢。5090 的 0+4 存在混合结果。不能沿用单 warp 测试的模 4 规则预测这张表。

[shifts.py](shifts.py) 只用 dummy LDS，固定压力侧为 warp 0。把两侧窗口起点差设为 0、±8、±32、±128 周期，各卡每档 300 对，实际时钟差与设定全部一致。1+2 和 2+1 在七档下都保持上述区别。因此单靠两个窗口谁先开始解释不了差异。起点错开时在途请求仍可重叠。

数据见 [H100 同步](subcores_sm90.csv)、[5090 同步](subcores_sm120.csv)、[H100 错开](shifts_sm90.csv)、[5090 错开](shifts_sm120.csv)。最初尝试的单独写入 kernel 和额外 S2R 观测会改变基线。早期六 warp 同 subcore 对照失去了快起点，未用于判断转移规律。

### 从 8 个 warp 中选 4 个

[fanout.py](fanout.py) 固定 8 warp 的 CTA，保留上述压力和读出角色，其他 warp 提前等在屏障。选中的 warp 各发 n 条 dummy LDS，再用 NOP 补足四个位置。未选中者执行四条 NOP。遍历所有 70 种四 warp 布局，n 从 1 到 4，每个组合 12 次。另有其他参与数量和 CTA 大小的对照。选中者的 CS2R 窗口共同重叠至少 7 周期（H100）和 8 周期（5090）。8 选 4 的 current 全部是慢，以下仅比较 next，无法从这项实验恢复完整的快慢转移表。

固定 n=2，每个布局一共发 8 条。按 [此前测得的 subcore 分组](../../notes/sm120/mio_lsu_xu_topology.md) 统计，表中的 subcore 数只计算执行 dummy LDS 的 warp 覆盖范围。

| 覆盖 subcore | 每组 warp 数 | 布局数 | H100 快样本 | 5090 快样本 |
|---:|---|---:|---:|---:|
| 4 | 1+1+1+1 | 16 | 192/192 | 192/192 |
| 3 | 2+1+1+0 | 48 | 96/576 | 89/576 |
| 2 | 2+2+0+0 | 6 | 36/72 | 24/72 |

反过来枚举 8 个 warp 分成四对的全部 105 种配对。每种配对产生 16 个每对各取一个 warp 的布局。对各布局先取 12 次 next 的中位数，再统计有多少布局中位数低于 150 周期。两卡都只有 (0,4)、(1,5)、(2,6)、(3,7) 得到 16/16，次高均为 12/16。不依赖阈值的检查也得到相同配对。对每个 n 计算这 16 个中位数的总体方差，再把四个方差相加，H100 最低和次低分别为 34.56 和 84096.38，5090 为 1037.11 和 37555.09，单位为周期平方。此为探索性分析，n=2 的对照来自先前的小范围试跑。

该配对与每个 SMSP 共享准入资源、SM 级仲裁的模型一致。也可能是上游调度与下游队列共同影响读数。两种 GPU 都有四个 SMSP，改变参与者数量并未改变物理 SMSP 数量，不能把周期来源唯一定位到仲裁指针。也未验证与 ptxas 插入规则存在因果关系。

原始数据见 [H100](fanout_sm90.csv) 和 [5090](fanout_sm120.csv)。本目录执行以下命令。最后一条可单独离线复核。

```sh
for probe in subcores shifts fanout
do
    python3 "$probe.py"
    modal run remote.py --probe "$probe"
done
python3 analyze_subcores.py
```
