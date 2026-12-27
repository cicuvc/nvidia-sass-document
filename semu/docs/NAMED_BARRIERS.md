# CTA 命名屏障

同一个 CTA 有 16 个命名屏障 ID。每个 ID 保存当前轮次的到达记录和累加值。
每个 warp 另有一个结果字，所有分歧路径共用。查看一轮是否仍在进行用
`B2R Rd, id`，查看本 warp 的结果用 `B2R.RESULT Rd, Pu` 或 `B2R.WARP Rd`。
共享内存里的 64 位 `mbarrier` 另有[独立的状态与等待协议](ASYNC.md)。

## 状态字与轮次

[实测记录](../../notes/sm120/arch/named_barrier_state.md)中，未使用和刚完成的
屏障读回零。下表列出活跃期间观察到变化的位。其余位按零返回。字段的物理宽度、
保留位用途和上下文保存格式均未确定。

| 位 | 读数 |
|---|---|
| 31 | 活跃样本为 1 |
| 29:28 | 0 为 SYNC 或 ARV，1 为 POPC 或 SCAN，2 为 AND，3 为 OR |
| 25:20 | 显式线程目标除以 32。隐式 CTA 目标读回 0 |
| 17:8 | SYNC 和 ARV 累加实际参与线程数，AND 累加假值数，其他操作累加真值数 |
| 4:0 | 到达事件数 |

每次非空执行组到达增加一个事件。显式目标 96 需要三个事件。若同一 warp 的
5 个线程和另 27 个线程分两次执行同一个 `BAR.ARV 3, 96`，ID 3 依次读回
`0x80300501` 和 `0x80302002`。再来一个完整 warp 就完成，即使累计只有 64 个线程。
隐式目标随整个 warp 的退出而调整。尾 warp 仍占一个事件。

显式计数必须是 32 的倍数。立即数和寄存器形式都会检查，同一执行组的寄存器参数
须一致。无效的非对齐目标报 `kInvalidInstruction`。计算内核中的 `R2B` 和
`R2B.WARP` 按 A100、RTX 5090 上的 CUDA 715 处理，谓词恒假也会出错。
恢复状态的语义未知。SM90 和 SM100 的故障处理沿用这一观测。

## 每个 warp 的结果

| 指令 | 写回时刻和结果 |
|---|---|
| SYNC | 释放时，等待的 warp 得到实际参与线程数，包括不足 32 个线程的尾 warp |
| RED.POPC | 释放时，等待的 warp 得到真值线程数 |
| RED.AND、RED.OR | 释放时，真值为 `0xffffffff`，假值为零 |
| ARV | 非阻塞。完成该轮的发送者得到总线程数，先前的发送者保留原结果 |
| SCAN | 非阻塞。每个到达者立即得到本次贡献之前的真值前缀 |

`B2R.WARP` 读取结果低 11 位，`B2R.RESULT` 读取完整 32 位，可选的 Pu 表示结果非零。
读出不清除结果。其他 warp 在相同 ID 上开启新一轮也不会改写它。阻塞到达的释放与获取
只作用于参与的 lane。ARV 发布到达之前的访问，发送者没有对应的获取操作。

[PTX ISA §9.7.15.1](https://docs.nvidia.com/cuda/parallel-thread-execution/index.html#parallel-synchronization-and-communication-instructions-bar)
给出了上层同步约束。这里的分歧、短间隔和错误用例来自手写 SASS，不能作为可移植的同步写法。

## SM120 的发射限制

`--precise`、`--fast` 直接等待阻塞到达的释放。SM90 和 SM100 机制模式也采用保守等待。
B200 上未汇合的 `BAR.SYNC` 有[报错证据](../../notes/sm90/instr/bar.md)，SM100 机制模式保留此检查。
SM120 的 `--mechanism` 在发射前按整个 warp 检查屏障，包括兄弟路径和不同 ID。
全屏蔽指令也要通过检查。阻塞生效后，普通 SYNC 阻止所有后继，带
`DEFER_BLOCKING` 的操作允许 fixed 指令继续，直到遇到需要等待的指令。

- 分类与[调度器](../../assembler/sass_dependencies.py)共用反汇编数据库中的
  `INSTRUCTION_TYPE` 和[例外表](../../assembler/targets/sm120/scheduling.json)。
  `INST_TYPE_COUPLED_MATH` 中除 `UMOV ULEPC VOTEU NOP DEPBAR` 以外的形式归 fixed，
  其余归 MIO。分类仅决定是否检查等待，执行管线、寄存器依赖和 scoreboard 独立处理。
- [短间隔实验](../../notes/sm120/mem_scbd_zh.md)给出的经验边界为已过 5 个时钟，
  直接前驱设置 END_GROUP 时为 6 个。W1EG 占两个时钟。边界之前的 LDS 可能先读到旧值，
  此时竞争报告仍然有效。对尚未释放的下一条 BAR 采用保守串行化。
- 从辅助 warp 的时钟和到达之间扣去编码间隔，普通 SYNC 完成时估计响应为 14 个时钟，
  ARV 完成时为 25 个。B2R 经 scoreboard 读取的结果延迟取 27，连续读取服务间隔取 15。
  为匹配初始突发，模型采用四个名额，在服务开始后第 9 个时钟归还。
  这些参数可复现采样间隔，硬件队列深度和检查级数仍不确定。
- 开启 `--issue-trace` 后，后继 PC 的 `barrier_wait` 代表本地等待区间。
  `scoreboard_wait` 单独报告数据依赖。观察者按 B2R 发射时的状态取值，
  因而两轮之间读到零的次数可能与真机不同。详见[机制报告](MECHANISM.md)。

## 复查

以下命令只使用 CPU。常规门禁覆盖全部状态样例和两组机制测试的子集。
`--full` 把 45 个收敛样例扩展到三代，检查三种机制策略，并展开时序矩阵。

```bash
python3 semu/tests/named_barrier.py --cli semu/build/cli/semu --full
python3 semu/tests/barrier_issue.py --cli semu/build/cli/semu --full
python3 semu/tests/barrier_split.py --cli semu/build/cli/semu --full
```

- 状态回放使用 [RTX 5090 采样](../../notes/sm120/data/b2r/)、
  [A100 收敛对照](../../notes/sm80/data/b2r/a100.jsonl.gz)和
  [H100 七项对照](../../notes/sm90/instr/b2r.md#h100-converged-controls)。
  重复采样先检查每次结果一致，再按每个配置和模式执行一次。
  H100 以外的补充配置按 RTX 5090 和 A100 的共同参考值核对，尚无同组 B200 真机数据。
- [B200 采集包](B200.md)的 `smoke` 与 `state` 两组合计覆盖 45 个收敛对照。
  `interlock` 用完整的 warp 判断固定和变延迟指令能否提前推进，
  `turnover` 用独立观察者查看同一 ID 上的两轮状态。未汇合的阻塞 SYNC 单独隔离。
- 发射测试按 [NCU 采样](../../notes/sm120/bar_defer_blocking_zh.md)核对等待 PC，
  还比较时钟先后、LDS 取值和访问冲突。分歧回放核对 MACTIVE、两个 ID 的状态、
  每个组的结果和跨轮清零顺序。这里只对有直接依据的间隔要求具体时钟数。
- H100 的可选真机入口为 `modal run semu/tests/h100_smoke.py --barrier --out DIR`，
  每项只启动一个 CTA。RTX 5090 上用
  `python3 tests/asm_construct/probe_b2r.py --returns --repeat 1 --raw FILE`
  复现两项非阻塞结果测试。二者都不会在 CPU 门禁里发起真机任务。
