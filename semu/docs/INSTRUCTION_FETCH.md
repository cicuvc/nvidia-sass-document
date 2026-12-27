# 取指、跳转目标与指令缓存

机制模式按每个 warp 实际发射的 PC 更新前端。选择候选 warp 时可反复查询，
只有成功发射才会更新标签和统计。谓词全假的指令也需要取指。
`mechanism.instruction_cache` 汇总整个 launch，`--issue-trace` 还给出每条指令的
`fetch` 和 `fetch_wait`。以下命令从仓库根目录运行。

```sh
semu run --mechanism --summary --issue-trace --icache-miss-cycles=11 \
    --global=0000803f000000400000000000000000 \
    --param-hex=0000000000000000080000000000000002000000 \
    tests/m2_smoke.cubin k 1 32
```

这个例子中 15 条指令占两条缓存行，其中 13 次顺序取指、2 次未命中，共等待 22 拍。
参数 11 是演示用的假设。默认延迟为 0，仍统计命中和失效。
C++ 入口为 `MechanismOptions::icache_miss_cycles`。

## 取指路径

按下表的先后顺序判断，每次发射只计入一项。

| `fetch` | 统计量 | 判定 |
|---|---|---|
| `sequential` | `sequential` | PC 相邻且仍在该 warp 当前的 128 字节行中 |
| `target` | `target_hits` | 非顺序 PC 命中了当前 SMSP 的跳转目标行 |
| `icc` | `hits` | 主指令缓存命中 |
| `miss` | `misses` | 需要填入新的主缓存行 |

地址由代码基址与 PC 相加得到。用虚拟行号对组数取模索引，用完整行号比对标签。
顺序跨行直接查询主缓存。第一次取指也直接查询主缓存。后续所有非顺序 PC 都计入
`target_probes`，其中包括同一 warp 切换分歧路径的情况。
`evictions` 仅统计主缓存的容量替换。为便于复现，组内用 LRU 选择牺牲行。

| 依据 | 主缓存及共享范围 | 跳转目标工作集的近似 |
|---|---|---|
| [H100](../../notes/sm90/arch/h100_icache_loop_replay.md) | 每个 SM 128 KiB，64 组 16 路 | 每个 SMSP 16 组 16 路，等索引间隔 2 KiB |
| [B200](../../notes/sm100/arch/b200_icache_topology.md) | 每个 SM 32 KiB，16 组 16 路 | 每个 SMSP 16 组 16 路，等索引间隔 2 KiB |
| [GB202](../../notes/sm120/icache_topology.md) | 每个 TPC 64 KiB，32 组 16 路 | 每个 SMSP 最多 12 行，跳转位于行末时按 9 行处理 |

共享边界和容量来自仓库的探针。连续两个模拟 SM 编号组成一个 TPC。
H100 的计时证据仍不能区分同一 SMSP 上的不同 warp 是否共享目标结构。
GB202 上混合跳转位置的有效容量、各设备的替换顺序和复用范围都还有待测量。
这些参数是对目标行复用的描述，不能据此推断物理缓冲区形态。

## 时序与失效

主缓存未命中的额外延迟从 warp 上一次发射后的最早可运行时间算起。
其他 warp 执行和已有的等待可覆盖部分延迟。`fetch_wait` 为剩余的取指等待，
`wait_cycles` 为各次发射该字段之和，多个 warp 的等待可以重叠。
当前模型只在指令提交时将行放入缓存，尚未模拟推测取指、在途填充合并和重排。

有效掩码非空的 `CCTL.I.IVALL` 和 `CCTL.I.IVALLP` 会清除所属主缓存的标签、
发射 SM 的跳转目标和该 SM 上所有 warp 的当前取指行，并累计 `invalidations`。
其他 SM 的私有窗口保留。数据缓存操作和仅写回操作不会触发这项失效。
模型从装载的代码读取指令，当前不能重现对代码地址写入后的指令替换和在途旧行回填。

[前端回归](../tests/test_mechanism_frontend.cpp) 覆盖跨行、跳转环、组冲突、
SM 及 SMSP 共享、失效和失败发射的回滚。[机制模式](MECHANISM.md) 介绍其余调度和依赖事件。
