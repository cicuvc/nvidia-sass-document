# LDGSTS 前的 @!PT LDS

**已在 RTX 5090 上复现同址读写错序。** [正确性实验](CORRECTNESS.md)用手写 SASS 和 ptxas 产物交叉验证。在高冲突负载下，把三条中的一条原位换成 NOP 就可能读错。下文的早期计时实验未触发该条件。

在仓库根目录运行，实测 CUDA 13.4。matrix.py 只编译，里面的地址和重叠拷贝不能用于运行。bench.py 在设备 0 的 RTX 5090 上运行。

```sh
export PATH=/usr/local/cuda-13.4/bin:$PATH
python3 experiments/ldgsts_dummy_lds/matrix.py
PYTHONPATH=. python3 experiments/ldgsts_dummy_lds/bench.py
```

## 后续结果

- [H100 交接](H100_HANDOFF.md)和[复现实验](H100_RESULTS.md)。在 H100 上同样复现了只删一条导致的 WAR 和 WAW。
- [cp.async 流水线与错误 lane 分布](PIPELINE.md)。固定 shared 布局，移动全局源或交换 lane 对源数据的归属，观察 128 B 和 512 B 地址边界。

## 静态观察

单条和连续六条拷贝在 -O0 和 -O3 下结果相同。sm_80、86、89 都没有插入，sm_90、100、120 只在首条前插三条。另用 tests/ldgsts_test.cu 编译到 compute_80 PTX 再编译到上述目标，4、8、16 字节、BYPASS、ZFILL、LTC128B 和 cache hint 的插入数量一致。

下表来自 sm_120 -O3。D 表示 @!PT LDS，C 表示 LDGSTS，M 表示 MEMBAR。只列相关指令，省略结尾的 wait_all。

| PTX 操作 | 反汇编顺序 |
|---|---|
| 单独 membar.cta | M |
| membar.cta 后接拷贝 | DDDD M C |
| 一次或六次拷贝后接 membar.cta | DDD C×N D M |
| 两次拷贝间有 LDS、STS、generic ST 或 BAR | DDD C 操作 DDD C |
| 两次拷贝间有 STG 或 wait_all | DDD C 操作 C |

一个能解释这些样本的模型是编译器跟踪某种与 shared 路径有关的状态，C 需要补到 3，M 需要补到 4，部分操作会重置状态。单独 M 的反例说明还存在启用条件。数字并不能推出物理队列深度。NVIDIA [论坛讨论](https://forums.developer.nvidia.com/t/what-is-pt-lds-rz-rz-for/261301)也只给出了猜测。

## 原位替换

每线程循环 4096 次，在两组输入间交替，拷贝 4 字节到自己的 shared 槽，wait_all 后用 LDS 读回累加。将前 N 条 D 换成普通 NOP，保留控制位和 PC。每种配置轮换顺序，预热 4 轮后取 20 轮中位数。每轮连续发射 5 次后同步，主机计时除以 5，校验最后一次输出的所有线程。

| grid × block | 保留 3 条 | 2 条 | 1 条 | 0 条 |
|---|---:|---:|---:|---:|
| 1 × 32 | 174.8 µs | 173.4 µs | 172.0 µs | 172.0 µs |
| 512 × 256 | 641.8 µs | 558.9 µs | 479.0 µs | 380.0 µs |

这组循环校验全部通过。成本随并发和 D 数量变化，单纯指令占位无法解释。测试没有覆盖跨线程通信、分歧、抢占或其他芯片，不能据此认定可安全删除。

## SHFL 可以逐条替代 D

运行 `python3 experiments/ldgsts_dummy_lds/fences.py`。仅编译，地址和同步条件不适合执行。后缀 0、1、2、3 分别表示 C/op/C、STS/op/C、STS/op、op/C。以最终 SASS 顺序为准。

CUDA 13.4 sm_90、100、120 的 chainN_3 和 chainfN_3 结果一致。连续 N 条 SHFL.IDX 构成寄存器依赖链，最后的结果作为 shared 地址。

| N | C 前 D 数 | MEMBAR.SC.CTA 后接 C 时，栅栏前 D 数 |
|---|---|---|
| 0 | 3 | 4 |
| 1 | 2 | 3 |
| 2 | 1 | 2 |
| 3 | 0 | 1 |
| 4、5 | 0 | 0 |

chain3_1 在 sm_90 排成 SHFL、STS、SHFL、SHFL、D、C，只有 STS 后的两条 SHFL 抵扣。stg_1 中 STS 后连续八条 STG.E.STRONG.SYS 仍需三条 D。普通 LDS 会重新触发补齐。SHFL 无内存语义，却与 D 一比一抵扣，更符合对特定路径上的请求间距计数。不能据此断言物理 FIFO 深度或具体失效模式。

async_s_1 生成 STS、四条 D、MEMBAR.ALL.CTA、FENCE.VIEW.ASYNC.S、C。async_s_2 去掉 C 后保留两个栅栏且没有 D。cta_1 不带 FENCE.VIEW 也补四条。按 [PTX 规范](https://docs.nvidia.com/cuda/parallel-thread-execution/#data-movement-and-conversion-instructions-cp-async)，普通 cp.async 属于 generic proxy。

对照 [GB202 的 SHFL/LDS 争用测量](../../notes/sm120/mio_lsu_xu_topology.md) 和 [B200 admission 测量](../../notes/sm100/arch/b200_mio_admission_depth.md)，两者局部 LSU 有效积压容量约为 4 和 8，编译器阈值相同。

## 混合准入与跨 launch 的四周期

见 [H100 和 RTX 5090 的对照实验](QUEUES.md)，包括 STS 数据采集、下游拥塞和逐次 launch 的历史效应。

[跨 subcore 实验](QUEUES.md#6-不同-subcore-上的贡献能否相加)比较同步发射、时序偏移及全部 70 种四 warp 布局。

[四路调度与顺序追踪假说](HYPOTHESIS.md)记录了正确性实验前的推测与反例判据。
