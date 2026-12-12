# 从 cp.async 流水线看同址错序

**错误落在哪些 lane 上，强烈依赖 LDGSTS 的全局源地址分组。** 在 RTX 5090 上平移指针后，原先的高半 warp 错误可以变成仅 lane 31 错、最后四个 lane 错或最后七个 lane 错。固定地址集合再交换源数据的 lane 归属，常见错误也会移动。这个现象给[同址错序](CORRECTNESS.md)提供了新的定位线索。下文的分组实验只在 GB202 做过。[H100 复现](H100_RESULTS.md)覆盖原始布局。

后续[独立改变前置 LDG 和其他 warp 的地址](ADDRESS.md)发现，固定 LDGSTS 地址也能改变错误分布。

## 旧实测中的三个约束

1. **地址采集和写回相隔很远。** [旧 LDGSTS 探针](../../notes/sm90/instr/ldgsts.md#read-scoreboard-release-is-operand-collection-not-copy-completion)的冷路径上，空载时两个地址操作数的读记分牌约 7 拍释放，拷贝完成约 357–359 拍。最多八条 32 路冲突 LDS 没延长地址可被改写的窗口。当前实验中同址指令的地址寄存器保持稳定，出错值都能追到本线程的两次写入。延迟采集本身很难解释这些错误。
2. **进入下游与排空下游是两件事。** [GB202 旧准入和冲突实验](../../notes/sm120/mio_lsu_xu_topology.md#lds-bank-conflict-wavefronts-expose-a-second-downstream-queue)中，每条 32 路冲突 LDS 只算一次请求，产生 32 个数据 wavefront。单流稳态每请求约 64 拍，多流可以重叠。局部约 4 项，SM 共享下游约 16–18 项。尤其有价值的是[SHFL 替换实验](../../notes/sm120/mio_lsu_xu_topology.md#shared-and-global-traffic-share-downstream-backpressure)。插入 0、4、8 条零源 SHFL 时，首条被阻塞的 LDS 分别是第 18、14、10 条。SHFL 不发 tag 请求，仍逐条占用同一批下游额度。这给 SHFL 抵扣占位提供了独立证据。仍不能凭这条曲线把 dummy LDS 定位到具体物理队列。
3. **区分两种 128 B。** [旧 bank conflict 笔记 §4](../../notes/sm90/arch/shared_bank_conflicts.md#4-cpasync--ldgsts--full-execution-model)中的 128 B 数据单元按有效载荷宽度划分，4 B 拷贝时一个满 warp 就是一个单元。全局侧的 128 B 缓存行按地址划分。本实验每 lane 搬 4 B，全局地址间隔 16 B，一个 warp 取数覆盖 4 或 5 行。一个数据单元完全可能对应多个源行。§4.3 早期关于 LDG 预热无效的说法已由 §4.4 和[综合笔记 §4](../../notes/sm90/arch/sm_memory_microarch_synthesis.md#4-hitmiss-dichotomy--corrected-2026-08-13-clean-measurements)纠正。旧实验中冷热路径的 SharedWf 相同，不能据此推论耗时或错序概率相同。

旧项目 `../arch/l1tex/` 的后续实验也值得保留。按仓库根目录定位，[本仓库的 C++ 移植](../../semu/src/memory/l1tex_model.cpp)可独立阅读。

- `queue_hypothesis_results.md` 中 72 组跨数据单元置换的 SharedWf 不变。单元内 8 或 16 个片段重新排序，测得 20 或 24 个 wavefront，简单 FIFO 模型预测过高。这限制了**单条指令内部**的打包模型，不能直接否定**指令间**存在队列。
- `collector_capacity_results.md` 中 168 到 180 个 128 B 单元附近开始拉长 wait，issue 仍线性，未增加数据 wavefront。不能用这个数充当入口队列容量。
- `unified_model.py` 对规则布局按每单元“读波数 + 写波数 − 相同源、目的 bank 组合的最大重复数”估计 SharedWf。将下文 11 个偏移代入，4 B 拷贝的读波数均为 4，写波数 32，重叠 4，预测总量恒为 32。目标 stride 16 B 时对应 4 + 4 − 4 = 4。这是工作量模型，本轮没有采集 NCU。旧模型对随机散布的 4 B 布局只精确匹配 176/400。

## 实验一 · 移动源指针

复用 [patch_order.py](patch_order.py) 的 waw 和 read，分别隔离 WAW 和 WAR。与原始 stride 128 B 组未修改 cubin 的 SHA256 一致。保留同样的 16 条压力 LDS、每线程独占的 shared 目标、wait_all 和 CTA 屏障。在每种固定的指令序列内，只改内核的全局源指针，预热 LDG 同步移动。起始地址对齐 128 KiB。原始布局满足：

```
src = base + shift + 512 * warp_in_cta + 16 * lane
dst = shared_base + 128 * thread_in_cta
```

每种 shift、占位数和 hazard 测 32 轮，每轮 1024 个 CTA × 4 warp，打乱各轮内的配置顺序。表内合并两个 hazard，每格 262,144 个 warp 样本。把错误 lane 记为一位，位 0 对应 lane 0，排除全对、全错后统计局部错误掩码。数据见 [lane_masks.csv](lane_masks.csv)。

| 源偏移 B | 留两条 D 时出错的 warp | 最常见错误掩码 | 次数 | 对应 lane |
|---:|---:|---|---:|---|
| 0 | 33 | ffff0000 | 31 | 16–31 |
| 16 | 656 | 80000000 | 489 | 31 |
| 64 | 472 | f0000000 | 452 | 28–31 |
| 112 | 479 | fe000000 | 426 | 25–31 |
| 128 | 435 | ff000000 | 428 | 24–31 |
| 256 | 310 | ffff0000 | 306 | 16–31 |
| 384 | 28 | ffffff00 | 19 | 8–31 |
| 512 | 7 | ffff0000 | 6 | 16–31 |
| 768 | 7 | ffff0000 | 6 | 16–31 |
| 1280 | 257 | ffff0000 | 257 | 16–31 |
| 1792 | 13 | ffff0000 | 11 | 16–31 |

**最显著的是 512 B 边界。** 当 shift 为 16 到 384 B 时，最常见掩码精确选中落在下一个 512 B 对齐区间内的源地址。128、256、384 B 三组都访问四条整齐排列的 128 B 行、16 个 32 B sector，仍有这种差异。512 B 是此处观察到的地址分界，不是 sector 大小，也没有证据证明硬件无条件执行 512 B 事务。

用更严格的判据复算每个局部错误 warp。若同一对齐区间内的 lane 要么全对、要么全错，就计为该列匹配。三种地址宽度的列相互包含。固定 8 lane 列按 lane 编号分组，忽略地址。

| 保留 D | 全 warp 错 | 局部错 | 匹配 128 B | 匹配 256 B | 匹配 512 B |
|---:|---:|---:|---:|---:|---:|
| 0 | 277,701 | 215,806 | 215,178 | 193,151 | 142,496 |
| 1 | 41,579 | 68,612 | 68,535 | 65,264 | 50,959 |
| 2 | 0 | 2,697 | 2,695 | 2,672 | 2,394 |
| 3 | 0 | 0 | — | — | — |

仅取最能区分两种模型的 16、64、112 B 三组，留两条时 1,607 个局部错误中 1,606 个符合 128 B 源行分组，**零个**符合固定 8 lane 分组。删光时对应为 92,205/92,367 和 8/92,367。

两个反例也很重要。留两条时出现了 `00000e00` 和 `00070000` 两个切进源行内部的掩码。另一个反例针对 tag bank 假说，shift 256 B、CTA 内 warp 0 的源行号是 2、3、4、5，按旧 hash 对应 bank 2、3、1、0，预测只需一个 tag wavefront。这组仍出现 136 个错误 warp，全是 `ffff0000`。单靠第二个 tag wavefront 无法解释。偏移 256、768、1280、1792 B 模 512 相同，错误数量仍相差很大，值得继续区分更高地址位和不同 warp 的仲裁。

## 实验二 · 固定预热和地址集合，交换搬运数据的 lane

[置换实验](lane_xor.csv)在内核里加入运行时参数 key。预热 LDG 仍读自己的地址，LDGSTS 改读 `16 * (lane XOR key)` 对应的源。每个 warp 的源地址集合不变，shared 上每个 lane 的地址与所用 bank 不变。各 key 之间使用同一份 cubin。编译这版 PTX 时增加了地址运算，故只在这版内部比较。

shift 为 16 B 时，恰好只有源序号 31 落在下一个 512 B 区间。删光 D 后，在局部错误的 warp 中最常见的掩码始终只包含搬运这个源的 lane。两种 hazard 分别统计也有相同的首位掩码。

| key | 搬运源序号 31 的 lane | 最常见局部错误 | 该掩码次数 / 局部错误 warp |
|---:|---:|---|---:|
| 0 | 31 | 80000000 | 10,242 / 27,104 |
| 8 | 23 | 00800000 | 10,010 / 27,182 |
| 16 | 15 | 00008000 | 9,607 / 26,521 |
| 24 | 7 | 00000080 | 8,919 / 25,041 |
| 31 | 0 | 00000001 | 8,645 / 23,868 |

**保留两条 D 会改变这个规律。** 取 shift 128 B、key 31，最后一条源行交给 lane 0–7。删光时，局部错误中 `000000ff` 最多，8,095/20,889。留两条时，220 个局部错误中 214 个为 `ff000000`，没有一个为 `000000ff`。两条路径的结果有显著的 lane 位置或服务次序依赖。两次扫描中所有保留三条的对照均通过。

## 更新后的工作假说

把两个问题分开建模。第一，哪些先前指令还可能被 LDGSTS 超越。请求间距、显式等待、shared 路径背压会影响这个窗口。第二，窗口存在时哪些 lane 会被超越。LDGSTS 可能按全局源地址片段逐步使写入就绪，较早的 LDS 或 STS 同时按 shared bank 展开。在两者的服务时间接近时，部分片段先到，剩余片段后到。这个模型允许占位数量改变最常见错误掩码，也允许总 SharedWf 不变而结果不同。

尚未观测片段进入或离开硬件的时间，不能由最终值直接断定哪条路径优先。当前数据没有把 512 B 分界定位到 tag 仲裁、返回路径或 shared 写回中的某一级，也没有把跨 launch 四周期和这一分界联系起来。若继续，最有区分力的是在保持同一源集合时同时打乱 shared 槽与 lane 的对应关系，并单独扫描 4、8、16 B 的全局地址步长。

## 复现

在本目录运行。汇总命令仅需 Python、NumPy 和仓库代码。测量使用本地 RTX 5090、CUDA 13.4 V13.4.59。CSV 的 warp 列是 CTA 内序号，masks 列为该序号在 1024 个 CTA 中的非零错误掩码直方图。bad 列按错误线程计数。

```sh
export PATH="$HOME/miniconda3/envs/blkw/bin:/usr/local/cuda-13.4/bin:$PATH"
python lane_masks.py --summary
python lane_masks.py --permute --summary
python lane_masks.py --output /tmp/lane_masks.csv
python lane_masks.py --permute --output /tmp/lane_xor.csv
```
