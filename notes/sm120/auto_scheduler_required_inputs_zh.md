# Auto scheduler 需要调用方补充的输入

<!-- notes-status -->
**Status:** active
**Evidence:** mixed
**Tier confidence:** medium
**Last verified:** 2026-12-13
**Probe:** v2 catalog、Machine IR 和 scheduler 源码检查；结合现有 sm120 reschedule 回归
**Open items:** 见文末
**Audit:** `tools/notes_audit.py` · basis: generated capability report 与 scheduler 调用约定

## 结论

SASS 能提供指令形式、操作数、直接控制流、物理寄存器读写、编码中显式存在的
memory order/scope 修饰符，以及可选的原始控制字证据。它不能提供完整的程序级
同步协议、对象身份、memory alias 和运行时控制流目标。

需要补充的信息分两层：

1. **每个 kernel 的调用方输入**：动态跳转目标、索引寄存器范围、逻辑同步协议、
   alias/object identity、async counter 初始状态等。
2. **target model**：指令延迟、pipe 发射间隔、合法控制字、特殊 DRAIN 规则等
   硬件事实。这些不是逐 kernel 输入，但也不能从单个 SASS 序列反推，需要维护在
   target 配置和测量记录中。

自动 solver 不应该接收固定 `SBn` 编号。调用方提供逻辑事件关系，solver 负责选择
物理 scoreboard、`stall`、`req` 和 DEPBAR 编号。

## Triton 对照能验证哪些输入

[RTX 5090 上的完整记录](triton_test_core_handoff_zh.md) 覆盖 11,507 个
有实际启动且通过的测试。重调度器从 ptxas 的成品出发，保留物理寄存器、
指令排布和一部分原始协议信息。接入 LLVM 时，各类依赖的来源需要分开。

| 依赖 | 目前固定顺序回放的来源 | LLVM 直出 SASS 时的验证方法 |
|---|---|---|
| 普通寄存器 RAW、WAR、WAW | 按指令形式绑定访问和晚读，重新分配 SB 与 req | 在寄存器分配后改变寄存器编号、重叠方式和独立指令间隔，验证调度下限 |
| 异步 copy 和 DEPBAR | 从 LDGDEPBAR、同一计数器的所有 claim、阈值和完整等待恢复 `ScoreboardStream` | 在 lowering 时保留 commit 分组、wait 阈值和跨迭代关系，隐藏原始控制字后再分配 |
| TMA、mbarrier 和内存顺序 | 从涉及协议端点的 claim/req 或完整 DEPBAR 提取 `completion_waits` | 传递对象、别名、阶段、字节数、作用域及发布/获取关系，验证独立生成的协议 |
| CALL/RET | 导入边界等待，CALL 前及返回后的有效位置保守等待全部 SB，保留仅从 CALL 可达的代码 | 同时调度调用双方，显式定义参数、返回值、异步操作和 clobber 的 ABI |

在 core 与扩展语料的对照中，去掉从普通操作导入的 3,538 条 CALL 等待边
后，399 个内核逐字节不变。这个结果依赖当前的保守调用规则。ELECT 已转入
普通调度，仍能充当 FENCE 的等待位置。两者都不能作为删除内存协议的依据。
原有 A/B/C reuse 标记和部分 stall、END_GROUP 信息也会影响复用规划。

## Triton 自动化验证背景

这条输入边界是在把“从算子库抽 kernel -> 抹除控制字 -> 自动重排 -> 数值验证”
扩展成持续自动化验证时总结出来的。cuBLAS/CUTLASS 能提供大量真实高价值 kernel，
但抽取和参数构造依赖具体 hash、monolithic ABI 和手工 fixture。Triton 提供另一条
更机械的来源：

- kernel 就是 Python/Triton source，可以稳定重新编译；
- Triton 自身和上层算子库已经有大量输入 fixture 与 reference output；
- 编译产物同时保留 TTIR、TTGIR、LLVMIR、PTX、SASS/cubin 和 metadata；
- launch ABI 可以从 Python signature、PTX entry、ELF KPARAM 和 metadata 合并恢复；
- TTGIR/LLVMIR 保留 `cp.async`、TMA 和 mbarrier 的 token/commit/wait 结构，
  更适合生成逻辑同步协议 sidecar。

目标不是用 Triton 替每条指令写特判，而是持续寻找现有通用 scheduler 在未特判时
暴露的问题。遇到尚未支持的形式应停止并报告 preflight 缺口，不能静默保留 native
控制字来掩盖调度错误。

固定指令顺序的 native cubin 回放可直接从完整控制字提取协议。
`port_validate.py schedule` 使用这条路径；TTGIR/LLVMIR 用于独立的 async-copy 协议核对。

### 当前整体流程

```text
Triton Python kernel
  -> TTIR / TTGIR / LLVMIR / PTX / cubin
  -> lift 到 assembler/Machine IR
  -> native round-trip 与非控制位一致性检查
  -> capability preflight
  -> 重建逻辑 protocol / reuse
  -> scoreboard + stall solver
  -> 替换控制字得到 replacement cubin
  -> native/replacement 同输入启动并比较输出
```

对照验证要同时检查两点：

1. replacement 与 native 的非控制编码一致，确保没有借调度修改指令语义；
2. replacement 与 native 输出一致，并尽可能与 Triton/算子的 reference 一致。

### IR 中可复用的同步协议

matmul 的 TTGIR 明确保留了 copy token 关系：

```mlir
%a_20 = ttg.async_copy_global_to_local ...
%a_21 = ttg.async_commit_group tokens %a_20
%b_28 = ttg.async_copy_global_to_local ...
%b_29 = ttg.async_commit_group tokens %b_28
%a_39 = ttg.async_wait %a_33, %b_34 {num = 0}
```

LLVMIR 保留对应的 `cp.async` inline asm、
`llvm.nvvm.cp.async.commit.group()` 和 `llvm.nvvm.cp.async.wait.group(0)`；
ptxas 再把它们 lower 为：

```text
LDGSTS -> LDGDEPBAR -> DEPBAR.LE
```

TMA descriptor kernel 在 TTGIR 中保留更完整的生命周期：

```mlir
ttng.init_barrier
ttng.barrier_expect
ttng.async_tma_copy_global_to_local
ttng.wait_barrier
ttng.inval_barrier
```

对应的 LLVMIR 包含 mbarrier/TMA inline asm、`llvm.nvvm.elect.sync` 和 CTA
barrier；SASS 则 lower 为：

```text
ELECT
SYNCS.EXCH
SYNCS.ARRIVE.TRANS64
UTMALDG
SYNCS.PHASECHK.TRANS64.TRYWAIT
SYNCS.CCTL.IV
BAR.SYNC
```

因此后续 sidecar 更合适的来源是 TTGIR 的 `ttg/ttng` token 操作，再用 LLVMIR
确认 lowering 后的 event 和顺序。SASS 负责提供最终 PC 和硬件指令身份，而不是
反向定义逻辑协议。

### 实测环境

sm_120 验证使用 `blkw` conda 环境：

```text
torch  2.13.0+cu130
triton 3.7.1
target sm_120
```

base 环境的 Triton 3.2 不能正常 lower sm_120 的 reduction、matmul 和 TMA kernel。
这不是 scheduler 问题，而是编译环境版本不足。

### 已跑通的样例

| Triton kernel | SASS 指令 | 控制字变化 | 结果 |
|---|---:|---:|---|
| add | 32 | 28 | native/new 输出一致 |
| scale | 32 | 28 | native/new 输出一致 |
| ids | 32 | 23 | native/new 输出一致 |
| affine reduction | 64 | 48 | bit-identical，FP32 error `3.8e-7` |
| 32x32x32 TF32 matmul | 208 | 151 | bit-identical，带 `LDGSTS/LDSM/HMMA` pipeline |
| TMA descriptor copy | 64 | 38 | RTX 5090 上 8 组输入的原版和替换版均与预期一致 |

matmul 暴露了通用 scheduler 缺少 `SGXT` 支持，补充该整数 pipe 形式后通过。
早期 TMA descriptor copy 探针曾从原版控制字提取出 12 条协议相关等待。

Triton 3.7.1 的普通 ABI 固定追加 global-scratch 和 profile-scratch 指针，即使
size 为 0 也存在。TMA descriptor 则按 by-value 128-byte `CUtensorMap`、shape/stride
和两个 hidden scratch pointer 传递。`blockDimX=32*num_warps`，动态 shared memory
来自 metadata，不占用 KPARAM。

### 自动化基础

仓库中的自动化原型包含以下入口。

- `portval/triton_abi.py`：合并 PTX 参数、Triton metadata 和 ELF KPARAM，
  生成 launch recipe；
- `portval/preflight.py`：一次收集所有 unsupported scheduling forms 和 manual
  protocol sites；
- `portval/schedule.py`：lift、round-trip、preflight、protocol reconstruction、
  reuse planning、scoreboard solve 和非控制位比较；
- `tools/port_validate.py` 提供 `inspect`、`preflight`、`schedule`、`async-copy`
  和 [pytest 两阶段运行入口](../../README.md#run-triton-correctness-tests-against-rescheduled-cubins)。

```bash
python3 tools/port_validate.py inspect add.cubin
python3 tools/port_validate.py preflight matmul.cubin --json
python3 tools/port_validate.py schedule matmul.cubin matmul.rescheduled.cubin
```

`schedule` 校验重建后的控制字并输出 cubin。数值验证由使用该 cubin 的调用方测试完成。

### 与本文输入边界的关系

Triton 能自动提供 ABI、launch metadata、输入和 reference，并能从 TTGIR/LLVMIR
恢复大部分逻辑 token 关系。它不能消除本文列出的调用方输入，只把这些输入从“手工
看 SASS 猜”提升为“由更高层 IR 或测试框架机械生成”。

lineinfo 可以帮助把 SASS PC 关联到 source region 和 PTX 行，但同一 location 可能
覆盖多个 TTGIR/LLVM op，且 ptxas 插入的 `BAR.SYNC/ELECT/VOTE` 没有一一对应的 IR
op。因此自动化协议重建不能依赖最终 SASS 的 lineinfo 反推，应以 TTGIR/LLVMIR
sidecar 为主，lineinfo 只用于诊断和 site binding 辅助。

## SASS 本身能提供的部分

- concrete form、opcode、修饰符、operand slots 和 variant；
- 直接 `BRA` 目标、fall-through、`BSSY`/`BSYNC` 静态结构；
- GPR/UGPR/PRED/UPRED/RPC/CGABARRIER 等物理读写；
- 指令编码中显式的 memory space、order、scope 和宽度修饰符；
- 原始 cubin 中尚未抹除的控制字，可作为 completion edge 的旁证；
- 通过 lineinfo 得到的 source file/line 和 PTX 行，但不保证唯一对应一个 IR op。

## 每个 kernel 必须补充的信息

| 信息 | SASS 缺口 | 当前入口或 fallback |
|---|---|---|
| 动态控制流目标 | 寄存器分支或调用的目标在运行时决定 | `indirect_targets` 可指定所有本地目标。所有 CALL 在调用和返回路径上 drain，未知间接分支仍由 `indirect_policy` 控制 |
| 调用图和返回点 | `RET` 从显式地址操作数取目标，手写代码可能使用自定义返回约定 | 调度器按普通 ABI 从调用点继续分析返回路径；仅从 CALL 可达的被调函数保留原控制字 |
| 动态寄存器范围 | indexed RF 形式只编码 selector，不编码运行时 base register 范围 | `dynamic_register_range`，按 operand 提供 inclusive base range |
| memory protocol 边 | `SYNCS/FENCE/UTMA*/NANOSLEEP/MEMBAR` 等只编码动作，不编码在等哪个逻辑事件 | `completion_waits` 将 consumer 映射到 `(producer, wr_sb/rd_sb)` |
| barrier/TMA 对象身份 | 地址寄存器相同不表示对象相同，不同地址也可能 alias | mbarrier/tensor-map identity、alias group、phase/parity、tx count、scope |
| async-copy 计数器拓扑 | 控制字抹除后，不能唯一恢复哪些 commit 共用一个 counter | `ScoreboardStream(claims, waits, full_waits, list_waits)` |
| async-copy 入口状态 | fragment 可能带 outstanding credits，也不能从当前片段证明为空 | 显式 incoming-credit 信息；完整 kernel 才能按空 counter 处理 |
| 访问范围和 alias | TMA/bulk copy 的地址来自寄存器，byte count 可能是 runtime 值 | `tma_object`、`memory_alias`、`memory_bytes` |
| shared tile 生命周期 | SASS 不证明 copy 何时 ready、buffer 何时可复用、何时需要 CTA rendezvous | 作者或上层 IR 提供 race-free、fixed-order 协议契约 |
| callee 摘要 | 外部函数的内存副作用、跨调用同步协议和返回时序由 ABI 约定 | 普通 scoreboard 可以保守 drain。额外的内存协议仍需由调用方描述 |

### 逻辑同步协议

当前 `completion_waits` 只表达逻辑生产者和消费者：

```text
(producer instruction, wr_sb/rd_sb completion)
    -> (consumer instruction, wait)
```

空 tuple 表示调用方确认该 manual site 没有入向协议依赖。solver 仍会检查普通寄存器
RAW/WAR/WAW 和 claim-to-wait 可见性。

以下信息仍属于调用方责任，而不是 scoreboard allocator：

- barrier 或 TMA object identity；
- phase/parity 和 pending transaction count；
- 发布/获取关系；
- warp、CTA、cluster 或 GPU scope；
- wait 是否覆盖整个执行组。

`ARRIVES.LDGSTSBAR` 是另一个例子：它可以通过 mbarrier 完成 copy，而不建立普通
DEPBAR copy counter，因此不能只按 `LDGDEPBAR` 恢复。

### Async copy

当前 scheduler 对异步 copy 采用“race-free、固定顺序程序”的假设。它不会自动证明：

- 哪个 group 使 shared tile 变为 ready；
- tile 何时可以安全复用；
- 是否需要 CTA rendezvous。

当 native controls 可用且一个 group 无歧义时，可以从 commit、threshold、DEPBAR list
和普通 req 反推 stream。以下情况必须显式提供 `scoreboard_streams`：

- 多个 group 共用同一组控制字，裸 SASS 无法区分；
- fragment 开头已有 outstanding credits；
- 普通 wait 已被抹除；
- 控制字被重新编号且只剩下多个可能解释。

## v2 catalog 的覆盖情况

`assembler/targets/sm120/v2/generated/coverage.md` 当前记录：

| Capability | known | requires_input | unknown |
|---|---:|---:|---:|
| match | 1414 | 0 | 0 |
| encode | 1414 | 0 | 0 |
| effects | 1385 | 29 | 0 |
| flow | 1390 | 24 | 0 |
| schedule | 1414 | 0 | 0 |
| metadata | 1405 | 9 | 0 |

`effects` 的 29 项包括：

- 5 个 indexed register-file form：需要 `dynamic_register_range`；
- 4 个 `UBLKCP` form：需要 `memory_alias` 和 `memory_bytes`；
- 20 个 TMA form：需要 `tma_object`、`memory_alias` 和 `memory_bytes`。

`flow` 的 24 项包括：

- 16 个 indirect transfer form：需要 `indirect_targets`；
- 8 个 `RET` form：需要 `call_graph`。

`metadata` 的 9 项是 warp-wide site 和 mbarrier source annotation。它们影响 ELF
EIATTR，不是 scoreboard 调度输入，不能混入 scheduler 缺口统计。

注意：`schedule` 显示 1414/1414 known，只表示每个指令 form 已有合法 timing/control
规则。跨指令 memory protocol 仍通过 `completion_waits` 和 `scoreboard_streams`
单独表达，因此不能把这个数字理解为完整同步语义已知。

## 当前 hard failure 与保守行为

- 未知 indirect target：
  - `require`：直接失败；
  - `drain`：等待 `{SB0..SB5}`，并把所有 kernel 内 label 当作可能目标。
- indexed footprint 未知：scheduler 直接拒绝，当前没有安全的自动全文件保守覆盖。
- manual protocol site 未在 `completion_waits` 中声明：scheduler 直接拒绝。
- copy commit 需要 scoreboard 但 stream 未声明或不唯一：直接拒绝。
- TMA/bulk 的 object、alias 或 byte count 缺失：effect binding 报
  `requires_input`。
- 普通 memory alias/order 还没有进入当前 scoreboard hazard graph；高层的
  region-based memory consistency 和 alias analysis 尚未实现。

## Target model 中的人工事实

以下规则已经位于 target 配置，但仍需要人工研究、测量和维护：

- 每个 concrete producer/consumer/operand connector 的 RAW/WAR/WAW gap；
- 按 [fixed 和 MIO 两类](mem_scbd_zh.md#调度器采用的两类发射间隔)计算的 `MIN_WAIT_NEEDED`，以及普通 BAR 和 DEPBAR 自身的间隔；
- scoreboard claim 到普通 req 或 DEPBAR operand wait 的最小可见间隔；
- 合法 `stall/yield/END_GROUP/reuse/batch` 组合；
- 特定指令的 fixed control，例如 `ERRBAR` 用 DRAIN 填充；
- manual protocol forms 和其 external event fields；
- fixed/variable latency、pipe 分组和 phase-sensitive forwarding 下限。

这些规则不可能由“当前这条 SASS 序列”自行证明。它们是 target 能力，而不是 kernel
输入，应继续带证据版本化在 target profile、latency tables 和 notes 中。

## 建议的分层

```text
TTGIR / LLVMIR
  -> object identity, alias, token graph, barrier phase, memory order
target model
  -> instruction latency, pipe, legal controls, hardware protocol roles
solver
  -> logical edges -> physical scoreboard, stall, req, yield
```

近期最值得从 TTGIR/LLVMIR 自动生成的是：

- TMA/mbarrier/cp.async 的 issue/commit/wait/barrier 协议图；
- alias group 和 transfer extent；
- async-copy stream membership；
- scope、phase 和 transaction count。

不建议把 lineinfo 当作精确 provenance。它可以缩小到 source region 和 PTX
instruction，但同一 source location 往往覆盖多个 TTGIR/LLVM op，且 ptxas 自动插入的
`BAR.SYNC/ELECT/VOTE` 没有一一对应的 IR op。自动流水线应依赖 TTGIR/LLVMIR 生成的
sidecar，而不是从最终 SASS 反推全部逻辑协议。

## 相关入口

- Machine IR caller inputs：`assembler/machine_ir.py`；
- caller input symbols：`assembler/targets/sm120/v2/author/profile.json`；
- v2 requires-input 明细：`assembler/targets/sm120/v2/generated/scope.json`；
- scheduler manual forms 和 external fields：`assembler/targets/sm120/scheduling.json`；
- protocol edge enforcement：`assembler/sass_schedule.py`；
- CFG/scoreboard path analysis：`assembler/cfg_schedule.py`；
- 使用说明：`ASSEMBLER_MANUAL.md`。

## Open items

- 为“逻辑协议 sidecar”定义稳定 schema，覆盖 producer/consumer、object identity、
  phase、tx count、scope 和 incoming credits。
- 决定普通 memory alias/order 如何从 TTGIR/LLVMIR 传入 solver。
- 为自定义返回点和外部调用的内存副作用设计显式摘要。
- 将当前 `completion_waits` 的调用方责任拆成可验证的结构化字段，不再只靠注释约定。
- 为 indexed RF 设计可接受的全范围保守模式，或明确要求调用方总是指定 range。
- 区分 scheduler 输入与 ELF metadata 输入，避免 coverage 统计混用。
