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
`R2B.WARP` 按 A100、B200、RTX 5090 上的 CUDA 715 处理，谓词恒假也会出错。
恢复状态的语义未知。SM90 的故障处理沿用这一观测。

B200 的[分歧对照](../../notes/sm100/arch/b200_named_barrier.md)中，两个执行组在同一
PC 执行显式目标 64 的 SYNC。辅助 warp 分两轮释放它们，依次读到 `0x80201b01`、
`0x80200501`，末次读零。另两项对照只改变谓词，隐式和显式目标都得到 37、59。
早先[分配器的 719](../../notes/sm100/arch/tcgen05_multiwarp_allocator_v1.md)来自分歧路径上的
隐式目标。SM100 机制模式只在隐式 SYNC 的发射组尚未汇合时保留这一保守报错。
尚未确定触发 719 的充分必要条件。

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

## SM100 和 SM120 的发射限制

`--precise`、`--fast` 直接等待阻塞到达的释放。SM90 机制模式也采用保守等待。
SM100 和 SM120 的 `--mechanism` 在发射前按整个 warp 检查屏障，包括兄弟路径和不同 ID。
全屏蔽指令也要通过检查。阻塞生效后，普通 SYNC 阻止所有后继，带
`DEFER_BLOCKING` 的操作允许 fixed 指令继续，直到遇到需要等待的指令。

- 分类与[调度器](../../assembler/sass_dependencies.py)共用反汇编数据库中的
  `INSTRUCTION_TYPE` 和[例外表](../../assembler/targets/sm120/scheduling.json)。
  `INST_TYPE_COUPLED_MATH` 中除 `UMOV ULEPC VOTEU NOP DEPBAR` 以外的形式归 fixed，
  SM100 还把 `INST_TYPE_COUPLED_EMULATABLE` 归 fixed。类型和助记符都按完整名称
  比对，SM100 的 `UMOV.64` 归 fixed，`UMOV` 归 MIO。其余归 MIO。分类仅决定是否
  检查等待，执行管线、寄存器依赖和 scoreboard 独立处理。
- [短间隔实验](../../notes/sm120/mem_scbd_zh.md)给出的经验边界为已过 5 个时钟，
  直接前驱设置 END_GROUP 时为 6 个。W1EG 占两个时钟。边界之前的 LDS 可能先读到旧值，
  此时竞争报告仍然有效。对尚未释放的下一条 BAR 采用保守串行化。
- 开启 `--issue-trace` 后，后继 PC 的 `barrier_wait` 代表本地等待区间。
  `scoreboard_wait` 单独报告数据依赖。观察者按 B2R 发射时的状态取值，
  因而两轮之间读到零的次数可能与真机不同。详见[机制报告](MECHANISM.md)。

下表以时钟为单位。释放响应从辅助 warp 的读钟到解除阻塞的间隔扣除前导 stall。

| 目标 | SYNC 完成 | ARV 完成 | B2R 结果延迟 | B2R 连续服务间隔 |
|---|---:|---:|---:|---:|
| B200 | 14 | 24 | 26 | 14 |
| RTX 5090 | 14 | 25 | 27 | 15 |

B200 的 POPC 完成与 ARV 同为 24，AND 和 OR 暂沿用 POPC。为匹配初始突发，
模型采用四个本地名额，在服务开始后第 9 个时钟归还。B200 在每个 warp 的
连续服务间隔外增加每 SM 两拍一次的授权，允许其他 warp 在间隙插入。
一个到四个 warp 的采样流可复现全部时差。五个和八个 warp 共享子核心时，
模型可以检查结果与进度，长突发仲裁和实际队列结构尚未确定。

## 复查

以下命令只使用 CPU。常规门禁覆盖全部状态样例和两组机制测试的子集。
`--full` 把 45 个收敛样例扩展到三代，检查三种机制策略，并展开时序矩阵。

```bash
python3 semu/tests/named_barrier.py --cli semu/build/cli/semu --full
python3 semu/tests/barrier_issue.py --cli semu/build/cli/semu --full
python3 semu/tests/barrier_split.py --cli semu/build/cli/semu --full
python3 semu/tests/h800_replay.py --cli semu/build/cli/semu --filter barrier/
python3 semu/tests/b200_barrier.py --cli semu/build/cli/semu --full
```

- 状态回放使用 [RTX 5090 采样](../../notes/sm120/data/b2r/)、
  [A100 收敛对照](../../notes/sm80/data/b2r/a100.jsonl.gz)和
  [H100 七项对照](../../notes/sm90/instr/b2r.md#h100-converged-controls)。
  重复采样先检查每次结果一致，再按每个配置和模式执行一次。
- [SM90 功能回放](H800.md)另有 49 个收敛用例、54,608 个 32 位字。
  其中 23 个来自原始 45 项，另 26 个避开阻塞观察窗口。与 H100 合计覆盖原始用例
  中的 27 项。其余 18 项仍按 RTX 5090 与 A100 的共同参考值核对。
  1,024 线程目标在 31 个 warp 已到达时，ARV 与 SCAN 的状态分别为
  `0x8203e01f` 和 `0x9203e01f`，最后一个发送者分别收到 1,024 和 992。
  [读数顺序](../../notes/sm90/instr/b2r.md#sm90-functional-controls-on-the-h800-channel)
  不依赖到达延迟，无法据此确定 BAR 的发射锁定时刻。
- [B200 回放](B200.md)用归档的 cubin 和初始内存摘要核对重新生成的 1,814 个配置。
  `smoke` 和 `state` 共 45 个收敛对照，`retention` 和 `split` 检查结果保留及分歧。
  `interlock`、`issue` 和 `controls` 检查发射先后、取值及 LDS 冲突，
  `turnover` 和 `service` 检查两轮间的状态和连续读取。8 个隔离用例也在 CPU 上回放。
- 发射测试按 [NCU 采样](../../notes/sm120/bar_defer_blocking_zh.md)核对等待 PC，
  还比较时钟先后、LDS 取值和访问冲突。分歧回放核对 MACTIVE、两个 ID 的状态、
  每个组的结果和跨轮清零顺序。这里只对有直接依据的间隔要求具体时钟数。
- H100 的可选真机入口为 `modal run semu/tests/h100_smoke.py --barrier --out DIR`，
  每项只启动一个 CTA。RTX 5090 上用
  `python3 tests/asm_construct/probe_b2r.py --returns --repeat 1 --raw FILE`
  复现两项非阻塞结果测试。二者都不会在 CPU 门禁里发起真机任务。
