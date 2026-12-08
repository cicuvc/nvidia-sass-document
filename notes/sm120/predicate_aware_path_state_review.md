# Predicate-aware path state 改动审阅记录

**后续验收（RTX 5090）**　本文记录的通用谓词剪枝已撤回。
`@P0 BRA.U.ANY` 可以把整个执行组带到目标，目标上的 `@!P0 MOV` 仍会为部分 lane 写寄存器。
复测中只有 lane 0 的 P0 为真，求解器为目标上的 MOV 到 STG 安排 8 拍，8 次启动都得到 lane 0 为 11、其余 31 lane 为 33。下述旧结论与测试数字保留作审阅记录。
非 causal 内核改用显式 copy-group 协议后已在非整块形状上完成数值复核。[复测记录](flash_attn_v2_fwd_schedule.md)


日期：2026-12-08

状态：实现和回归已完成，尚未提交。工作树中原有的 FlashAttention v2
实验改动继续保留。

## 目标

通用 stall/scoreboard 路径分析目前只使用静态 CFG。因此下面这类路径会被
误认为可执行：

```sass
@P0 BRA join
...
@P0 LDS R10, [R30]
```

从 `BRA` 的 fall-through 边到达 `LDS` 时，`P0` 必然为 false。旧分析仍会
把 `LDS` 当作 pending `LDGSTS` 的 consumer，也可能会为它分配不必要的
scoreboard wait。

本次改动在 Machine IR 的通用 CFG 路径分析中加入 must-known predicate
facts。目标不是消除所有保守判断，而是只在能够证明 instruction 不可执行
或 branch successor 不存在时删除对应 effect。

## 核心实现

主要代码在：

- `assembler/sass_cfg.py`
- `assembler/cfg_schedule.py`
- `tests/asm_construct/test_cfg_schedule.py`
- `ASSEMBLER_MANUAL.md`

### 1. CFG 携带 predicate facts

`ControlFlow` 新增：

- `predicate_facts`：每个 PC 上所有 incoming paths 共同成立的 predicate
  facts；
- `guard_states`：每个 instruction 的 `true` / `false` / `unknown` guard
  状态；
- `schedule_successors`：应用 branch facts 后仍然可能执行的 successors。

同时提供：

- `can_execute(pc)`
- `executes_unconditionally(pc)`
- `live_successors(pc)`

facts 使用 physical `Word` 作为键，支持 `PRED` 和 `UPRED`。

### 2. Branch edge assumptions

动态 predicate branch：

```sass
@P BRA target
```

- taken edge：`P=true`
- fall-through edge：`P=false`

`@!P BRA target` 完全相反。

特别处理：

- unconditional `BRA` 不附加 predicate fact；
- `@PT` 且存在 successor split 时不擅自删除 fall-through，因为 split 可能
  来自 `BRX` 的 UR lane selector；
- `@!PT` transfer 只保留 fall-through；
- `@P EXIT` 的 fall-through 边附加 `P=false`；
- branch 目标恰好等于 fall-through 时合并两种 outcome，不单方面保留 false；
- `CALL` 的本地 continuation 可以同时来自 call 和 fall-through，因此不附加
  predicate fact。

### 3. Must-facts 数据流

实现使用 worklist，而不是枚举所有发散路径：

```text
facts_in[join] = intersection(facts_out[pred] for pred in predecessors)
```

这保证只有在所有 incoming paths 都成立的事实才会用于删除 effect。

loop 和 irreducible CFG 通过 worklist 收敛。任何 instruction 写入 predicate
时都会清除旧事实，包括：

- `ISETP` 等单 predicate writer；
- `PLOP3` 等 predicate ALU writer；
- `R2P` 按 destination mask 写 predicate；
- partial predicate write 保守清除对应事实。

`@!PT` instruction 的 `guard_state` 为 false，因此不产生 read、write、
memory use、pipe occupancy 或 wait obligation。

### 4. 调度分析接入

`assembler/cfg_schedule.py` 中以下分析改为使用 `live_successors`，并跳过
证明不可执行的 instruction：

- `walk_after`
- `fixed_gaps`
- `claim_req_gaps`
- `scoreboard_hazards`
- `async_groups` 的 issue path

`WaitPlacement` 新增已证明必执行的 PC 集合。guarded instruction 只有在：

- 普通 instruction 本身无 guard；或
- 当前 CFG facts 证明 guard 必为 true；或
- 已有 `exec_users` 证明 wait 覆盖当前执行 lane

时才允许作为完成全部 claim 的 wait carrier。

对于 proved-inactive instruction，路径遍历仍会把它的 control-word stall
计入经过该 instruction 的 issue age，但不把它的寄存器和内存 effect 计入。
这样不会把控制字停顿错误地从跨指令时间中删掉。

## 新增回归

`test_predicate_paths` 覆盖：

1. `@P0 BRA` fall-through 后的 `@P0 LDS` 不消费 pending `LDGSTS`；
2. `@!P0` 反转语义；
3. 已知恒真的嵌套 `@P0 BRA` 删除不可能的 fall-through；
4. `@P EXIT` fall-through 固定 predicate 为 false；
5. `@!PT LDS` 不产生 memory effect；
6. `ISETP` 重写 predicate 后旧 branch fact 失效；
7. `R2P` 写入 P0 后清空对应 predicate fact；
8. join 中只要一个 incoming path 不能证明 predicate，fact 就衰减；
9. predicate-false scoreboard consumer 不再要求 scoreboard wait。

## 验证结果

通过：

```text
python3 tests/asm_construct/test_cfg_schedule.py
python3 tests/asm_construct/test_machine_ir.py
python3 tests/asm_construct/test_auto_schedule.py
python3 tests/asm_construct/test_raw_gap_rules.py
python3 tests/asm_construct/test_completion_schedule.py
python3 tests/asm_construct/test_variant_catalog_v2.py
```

Causal FlashAttention v2 回归：

```text
3968 instructions
2165 controls changed
runtime native == replacement
O_max_abs = 0.000488281
LSE_max_abs = 9.53674e-07
```

4480 指令的非 causal FlashAttention kernel：

- predicate dataflow 正常收敛；
- 156 个 CFG blocks；
- 2258 个 PC 带 must-known facts；
- 332 个 instruction 被证明 inactive；
- 未出现路径状态爆炸。

完整测试集结果：169/178。

CFG/scheduler 相关测试全部通过。失败项为：

```text
test_cache_desc
test_jmp
test_sassdbg_m10
test_sassdbg_m11c
test_sassdbg_m11d
test_sassdbg_m11g
test_tmap_helper
test_usetmaxreg
test_variant_catalog_v2
```

其中 `test_cache_desc`、`test_usetmaxreg`、`test_variant_catalog_v2` 单独复跑
通过；`test_jmp`、sassdbg M10/M11、`test_tmap_helper` 单独复跑仍失败，不在
本次 predicate/CFG 改动路径上。

## 已知边界

1. `control_flow()` 的旧 text/checker 路径尚未填充 predicate facts。当前自动
   scheduler 使用 `machine_control_flow()`，已接入新分析。
2. Must-facts 在 join 后有意保守衰减；无法证明 dead 的 guarded instruction
   仍参与 dependency 分析。
3. 当前尚未实现 trusted-native copy-group 模式。非 causal FlashAttention
   kernel 仍会停在：

   ```text
   LDGSTS [R241] -> STS [R241+0x800]
   ```

   这是已知的 memory-order/alias 检查，不属于 predicate path state 的问题。
4. 本次没有修改 region-based memory order、consistency 或 alias analysis；
   按计划交给更高层 IR。

## 建议主 agent 重点审阅

1. `branch target == fall-through` 时合并两个 predicate outcome 的处理。
2. Must-facts join/fixed-point 是否保持所有路径 sound。
3. `executes_unconditionally()` 用于 scoreboard wait carrier 是否足够严格。
4. Proved-inactive instruction 仍计入 control-word stall，但不计入 effect 的
   取舍是否与预期调度时间模型一致。
5. `R2P`/partial predicate write 的 fact kill 是否需要更细粒度。

## 工作树边界

本次 predicate-aware 改动涉及：

```text
ASSEMBLER_MANUAL.md
assembler/cfg_schedule.py
assembler/sass_cfg.py
tests/asm_construct/test_cfg_schedule.py
```

工作树中另有以下原有 FlashAttention v2 未提交改动，应单独审阅和提交：

```text
assembler/targets/sm120/scheduling.json
assembler/targets/sm120/v2/generated/profile.json
tests/asm_construct/test_auto_schedule.py
notes/sm120/flash_attn_v2_fwd_schedule.md
tests/asm_construct/probe_flash_attn_v2_fwd.py
tests/flash_attn_v2_fwd_custom_cubin.cu
```
