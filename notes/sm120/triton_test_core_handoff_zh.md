# Triton `test_core.py` 全量 port validation 交接

<!-- notes-status -->
**Status:** active
**Evidence:** sm120-silicon
**Tier confidence:** medium
**Last verified:** 2026-12-13
**Probe:** Triton v3.7.1 `test_core.py` through `tools/port_validate.py pytest`
**Open items:** validate issue intervals on sm120 forms outside the Triton core corpus
**Audit:** `tools/notes_audit.py` · basis: native/pytest records、preschedule reports 和部分 replacement 执行

## sm120 跳过项补测（2026-12-13）

Triton 3.7.1 原版 `test_core.py` 的 native 和 scheduled 都跳过 347 项，
两侧节点完全一致，均在 kernel 启动前跳过。用 `pytest -rs` 复核跳过原因，
清单在下文全量运行目录的 `skipped.tsv`。补测与原版统计分开。

[补测工具](../../tools/sm120_triton_core_extra.py) 从基线的 `native.json` 选取
跳过项，在独立目录复制测试和 conftest，只放开指定条件。两阶段共用该目录
的私有 Triton cache。默认保留上游 kernel、输入、参考结果和容差。

| 原跳过条件 | 项数 | 补测观察 |
|---|---:|---|
| BF16 `scan2d/cummax` | 56 | 跳过提示写的是 sm90 以前，实际检查没有判断架构 |
| BF16 `scan2d/linear_recurrence` | 56 | 随机输入有 44 项在原生 cubin 上超过 1% 相对误差 |
| 小块 `dot3d` | 54 | `(BLOCK_M, BLOCK_N)` 分别为 (1,32)、(32,2)、(8,8) |
| FP8 E4B15 | 11 | abs 1 项、permute 2 项、dot_max_num_imprecise_acc 8 项 |
| FP64 非 IEEE 参数 | 84 | tf32、tf32x3、bf16x3、bf16x6 各 21 项，均与对应 IEEE 用例的原生指令逐位相同 |

261 项中，native 和 scheduled 各通过 217 项，共同失败 44 项，均为 BF16
递推原始输入的 `rtol=0.01, atol=0` 检查。56 组递推的输出数组两侧逐位
相同。精确输入模式下两侧均为 56/56 通过，逐项核对两种输入产生的
SASS，native 和 scheduled 各自的指令字都相同。精确输入结果单列，不冲抵
原始输入的失败。

两阶段启动清单一致，195 份重调度镜像的实载哈希全部吻合。按原生 kernel
的指令字（含控制字）去重，得到 190 种序列，其中 167 种未在原版全量
core 的 native 镜像中出现。FP64 的 84 项验证了参数组合，不能据此推断
FP64 使用了 TF32 或 BF16 运算。记录位于 `/tmp/coupled-math.4piEc8yl/extra-core/`
下的 `extra-36eeclw_/report.json` 和 `final/exact-4dnp5s0t/report.json`。

另有 86 项保留跳过。60 项要求向 uint32/uint64 输入负数，6 项专测 HIP 的
gfx 架构。其余 20 项大块 dot3d 在独立副本中去掉资源预判后，15 项实际需要
131,072 字节共享内存，5 项需要 262,144 字节，均超过 RTX 5090 的 101,376
字节上限，无法启动。

### 复现

```bash
export CUDA_VISIBLE_DEVICES=0
base=/tmp/coupled-math.4piEc8yl/issue-pipes/core
core=/home/cicuvc/cs/projects/triton-3.7.1/python/test/unit/language/test_core.py
python tools/sm120_triton_core_extra.py "$core" "$base" --jobs 16
python tools/sm120_triton_core_extra.py "$core" "$base" --jobs 8 --exact-recurrence
```

默认模式保留原断言失败，返回码为 1。`report.json` 分别记录两侧失败项、
启动差异、加载镜像哈希不符项以及 BF16 递推输出的逐位比较。精确输入模式
单独执行 56 项 BF16 递推。将系数与加数取自 −1、0、1，沿扫描轴每 64 项
将系数归零，限制中间结果的绝对值不超过 64，正反两个方向均可由 BF16 精确
表示。此模式还要求 GPU 输出和顺序参考逐元素相等。

## 两类发射间隔（2026-12-13）

块内调度和 CFG 校验都按 fixed 和 MIO 两类计算 `MIN_WAIT_NEEDED`，
具体判据见 [MEM_SCBD 笔记](mem_scbd_zh.md)。旧版按九个 base pipe 划分，
漏掉了 `BAR.SYNC.DEFER_BLOCKING → UTMASTG`。新版在 UTMASTG 之前检查
累计间隔，UTMACMDFLUSH 之前的额外等待不能补足这段间隔。

新运行目录为 `/tmp/coupled-math.4piEc8yl/issue-pipes/core`。复用原 native
记录和 Triton 编译缓存，重新生成全部 9,238 个 replacement。与旧版相比，
4,499 个内核的控制字有变化。逐条核对原始指令，控制字段外完全一致。
预调度与 scheduled pytest 并行进行，pytest 耗时 639.09 s。

| test_core.py | 结果 |
|---|---:|
| 通过（有 kernel 启动 / 无启动） | 8,987（8,030 / 957） |
| 跳过 | 347 |
| 失败（与 native 相同 / 仅 scheduled） | 2（2 / 0） |
| hook 错误 / 启动记录不一致 | 0 / 0 |
| 实际加载镜像哈希一致 | 9,238 / 9,238 |

剩余失败是 float8e5 dot 的 PTX 字符串断言和 gather 需要 131,072 字节共享
内存（上限 101,376）。全部 96 个 `test_trans_4d` 用例通过。独立运行
`test_standard.py` 通过 177/177。FP64 dot 的四组回放每组分别运行原始
和重调度镜像各 128 次，结果全部正确。

在 RTX 5090 上直接回放新调度的 `shape0-int32` 的 24 个排列，输出 BAR
均为 W6，未手改控制字。每个排列加载 4 份镜像，perm1 和 perm18 各跑
4,000 次，其余各跑 400 次，全部 16,800 次与 NumPy 逐字节一致。
两例的独立探针默认保留各自的 END_GROUP，native 为 W6，新版为 W6EG。

```bash
run=/tmp/coupled-math.4piEc8yl/issue-pipes/core
python tools/sm120_mem_scbd.py --core "$run"
CUDA_VISIBLE_DEVICES=0 python tests/asm_construct/probe_triton_trans4d.py "$run" \
    --copies 4 --repeats 1000 --gaps 6
```

## 修复前的全量 scheduled 结果（2026-12-13）

完整运行目录为 `/tmp/coupled-math.4piEc8yl/core`。沿用下文原目录的 native
记录和 Triton cache，另建 replacement 目录并复用本轮定向验证的 cubin。
所有 9,238 个内核都通过了调度前逐位检查、预调度和调度验证。原先阻塞的
142 个内核对应 189 个上游用例，本次全部通过。

| 指标 | 结果 |
|---|---:|
| pytest 用例 | 9,336 |
| 通过（有 kernel 启动 / 无启动） | 8,985（8,028 / 957） |
| 跳过 | 347 |
| 失败（与 native 相同 / 仅 scheduled） | 4（2 / 2） |
| hook 错误 / 启动记录不一致 | 0 / 0 |
| scheduled pytest 耗时 | 607.63 s |

`scheduled.log` 保留 pytest 输出，`scheduled.json` 记录每个用例的阶段和启动次数，
`comparison.json` 记录与 native 的逐项对照。对磁盘上的 replacement 应用
`sm120_sass_image` 后逐一核对 `loaded_sha256`，9,238 个哈希全部一致。
两个 native 失败仍是下文的 float8 PTX 断言和 gather 共享内存超限。

仅 scheduled 失败的是 `test_trans_4d[perm1-shape0-int32]` 和
`test_trans_4d[perm18-shape0-int32]`，分别有 42 和 80 个元素不符（共 2,048 个）。
另做 3 轮对照，每轮按相同的 SASS 加载方式交替执行原始和重调度镜像的
24 个 int32 排列。原始镜像 72/72 通过，重调度镜像 70/72 通过，三轮分别
失败于 perm5、perm18、无失败。原始记录在同级 `trans-native{0,1,2}`
和 `trans-scheduled{0,1,2}` 目录。下节记录独立回放定位的调度问题。

全量预调度还暴露了 `test_scan2d[cummax-int32-shape616-0-True-16]` 中的
控制位冲突。i477 的 LOP3 产生 P5，i478 的 P2R 读取 P5，需要 13 周期。
若为 i479 的 Ra 复用在 i477 新增标记，stall 上限只有 11。planner 现在
检查紧随指令的 RAW 间隔，拒绝该标记。重新生成此内核后全量用例通过了该项。

## trans_4d 输出 BAR 与 UTMASTG 的间隔

RTX 5090，sm120。两例使用一个 256 线程 CTA，输入是按顺序排列的
2,048 个 int32，形状为 (2, 2, 8, 64)。UTMALDG 将输入放入共享内存。
每个线程用两条 LDS.128 读取 8 个元素，CTA 同步后用 8 条 STS 将转置结果
写回同一片共享内存。每个 warp 的 UTMASTG.1D 取走连续 256 个输出元素，
其中包含其他 warp 写入的值。

| 阶段（指令从 0 编号） | perm1 (0,1,3,2) | perm18 (3,0,1,2) |
|---|---:|---:|
| STS 写转置结果 | 266–273 | 263–270 |
| MEMBAR.ALL.CTA、FENCE.VIEW.ASYNC.S | 274–275 | 271–272 |
| BAR.SYNC.DEFER_BLOCKING | 276 | 273 |
| UTMASTG.1D | 277 | 274 |

两例输出 BAR 的控制字都从 native 的 `[7:7:{1}:6:0]` 变为 scheduled 的
`[7:7:{0}:1:0]`。各自的 req 均等待前一条 FENCE 声明的写屏障。两例
native 和 scheduled 的 reuse 位逐条相同。

### 单变量对照

[探针](../../tests/asm_construct/probe_triton_trans4d.py) 在两种镜像上分别
只改输出 BAR 的 stall 位，保留 yield、scoreboard、reuse 以及其他指令。
以下是 16 份独立加载的镜像各交错运行 500 次的失败次数，每格共 8,000 次。
失败频率随运行环境波动，个别短间隔也可能整轮通过。

| 内核与基准镜像 | stall 1 | stall 5 | stall 6 |
|---|---:|---:|---:|
| perm1 native | 0 | 0 | 0 |
| perm1 scheduled | 1 | 0 | 0 |
| perm18 native | 2,898 | 14 | 0 |
| perm18 scheduled | 2,340 | 195 | 0 |

另一次 1–8 周期扫描中，perm1 native 仅将输出 BAR 改为 stall 3 或 4，
分别失败 29/3,000 和 37/3,000 次。两例所有 6–8 周期配置都通过。

单独在 native 镜像上把 8 条 STS 的谓词改为 `@!PT`，让同一条 UTMASTG
直接读回转置前的共享内存。该对照与输入的 128B swizzle 布局一致。上表
实验的 **109,012 个错误元素全部等于对应地址的转置前旧值**。例如
perm1 的输出下标 1554 应为 1666，实际为 1074。按地址计算，这是 warp 5
的 STS 写、warp 6 的 UTMASTG 读。perm18 的下标 88 应为 1538，实际为
144，对应 warp 4 写、warp 0 读。结果支持跨 warp 的输出读取过早。

在全部 96 个上游 `test_trans_4d` 用例中，只把各自输出 BAR 的 stall
从 1 改回 6。三轮交替执行，原 scheduled 分别失败 1、3、3 例，
修改版 288/288 通过。实验副本在 `/tmp/coupled-math.4piEc8yl/trans-study/`，
保留原始镜像和全量报告。复现命令如下。

```bash
export CUDA_VISIBLE_DEVICES=0
python tests/asm_construct/probe_triton_trans4d.py /tmp/coupled-math.4piEc8yl/core \
    --copies 16 --repeats 500 --gaps 1 5 6
```

### 原调度模型缺口

BAR 的 `issue_min` 为 6。[块内调度](../../assembler/sass_dependencies.py)
和 [CFG 校验](../../assembler/cfg_schedule.py) 原来把这项间隔用于同 pipe
的操作。BAR 属于 mio_pipe，UTMASTG 属于 udp_pipe，因此漏掉了这条跨
pipe 的时序约束。对照 [sm120_latencies.txt](../../sm120_latencies.txt#L524)
第 524、535–536 行，BARWAIT_Occupancy 单独建模，BAR 占用 6 周期。
native 也存在后接普通计算的短 stall BAR，因此需要区分后继类型。

后续的 [MEM_SCBD 分类和双 warp 对照](mem_scbd_zh.md) 覆盖 1,414 个形式。
在本轮 native 的 29,140 处 `BAR.SYNC.DEFER_BLOCKING 0` 中，前 5 个周期内
只出现 coupled math。双 warp 实测发现，字段相同的 UIADD3 和 UMOV 在
DEFER_BLOCKING 后推进情况不同，不能只按这两个字段决定哪些指令可以提前。
[去掉 DEFER_BLOCKING 和翻转 EG 的实测](mem_scbd_zh.md#回到-trans4d-的-utmastg)
显示两种模式下 W5 都会失败，W5EG 更频繁，W6 和 W6EG 共 128,000 次未见失败。

[独立改变 UTMASTG 前后两段间隔](mem_scbd_zh.md#固定-bar-到-flush-的总间隔)
后，BAR → UTMASTG → UTMACMDFLUSH 的编码间隔为 1+6 时失败 10,296/32,000，
6+1 时失败 0/32,000。独立探针还观察到 FLUSH 前的 LDS 已读到新块，TMA
仍送出旧块。必须在 UTMASTG 前保护共享数据的读取。

## 原始暂停点和保留目录

完整 native phase 已完成；scheduled phase 在约 70% 时被手动中断。用户要求
**不要清理 cache**，所以以下目录必须保留：

```text
/tmp/portval-test-core3/triton-_5btedz4/
```

当前约 1.3 GiB。包含：

- `native.json`、`native.log`、`native.jsonl`；
- `kernels/<sha256>/native.cubin`，共 9238 个 unique image；
- `kernels/<sha256>/scheduled.cubin`，已预生成 9096 个；
- 对应 `schedule.json`；
- `scheduled.json`、`scheduled.log`、`scheduled.jsonl`，为中断时 partial；
- `preschedule-errors.json`；
- `triton-cache`。

不要运行会删除该目录或 `triton-cache` 的清理命令。

## Native phase 完整结果

命令：

```bash
py=/home/cicuvc/miniconda3/envs/blkw/bin/python
up=/home/cicuvc/cs/projects/triton-3.7.1/python/test/unit/language
export CUDA_VISIBLE_DEVICES=0
"$py" tools/port_validate.py pytest \
  --output /tmp/portval-test-core3 --timeout 3600 -- -q "$up/test_core.py"
```

结果：

| 项目 | 数量 |
|---|---:|
| pytest nodes | 9336 |
| native passed | 8987 |
| native skipped | 347 |
| native failed | 2 |
| unique loaded kernels | 9238 |
| native phase time | 893.58 s |

两个 native failure 与 assembler scheduler 无关：

1. `test_dot[1-1-2-32-1-False-False-None-ieee-float8e5-float32-1-None]`
   - native PTX 断言期望 `mma.sync...f32.f16.f16.f32`，当前 sm120 lowering
     不包含该文本；这是上游测试的架构期望问题。
2. `test_gather[src_shape2-indices_shape2-0]`
   - native 编译本身报 `OutOfResources: shared memory`：
     required `131072`，hardware limit `101376`。

## Parallel preschedule

完整 scheduled phase 如果在内层逐个 kernel 调用 solver，会需要数小时。runner
现增加了 native phase 后并行预调度：

```bash
python3 tools/port_validate.py pytest --jobs 16 ...
```

对当前已经存在的 native 结果，可直接调用：

```python
from portval.triton_tests import preschedule
preschedule('/tmp/portval-test-core3/triton-_5btedz4', jobs=16)
```

本次结果：

| 项目 | 数量 |
|---|---:|
| unique native images | 9238 |
| scheduled cubin + report generated | 9096 |
| blocked during preschedule | 142 |

142 个阻塞分类：

| 原因 | 数量 | 主要形态 |
|---|---:|---|
| IMMA 宽度不匹配 | 80 | `IMMA.16832.S8.S8.SAT` 的布局后缀阻止寄存器组展开，见下文修复记录 |
| lift/re-encode mismatch | 42 | 调度前 `lifted words differ from native`，见下文修复记录 |
| histogram unsupported | 15 | `ATOMS` 已加入自动调度支持列表 |
| MUFU 立即数 | 5 | 已修复 `MUFU.RCP64H` 的整数形式浮点立即数 |

详细错误：

```text
/tmp/portval-test-core3/triton-_5btedz4/preschedule-errors.json
```

## 首次中断时的 scheduled partial 结果

中断时 pytest 已执行到约 70%：

```text
112 failed, 6202 passed, 259 skipped
elapsed 434.59 s
```

`scheduled.json` 已记录：

| 项目 | 数量 |
|---|---:|
| completed test records | 6574 |
| passed | 6202 |
| skipped | 259 |
| failed | 112 |
| interrupted setup-only record | 1 |
| hook errors | 108 |

108 个 hook failure 与 preschedule blocker 对应：

- 42 lift mismatch；
- 15 histogram unsupported；
- 39 IMMA matcher；
- 12 MUFU matcher。

数量与 preschedule 的 unique-kernel 数不同，因为同一 kernel 会服务多个 pytest
node。

## MUFU 和 histogram（20 个内核已修复）

`test_bin_op` 的 5 个 cubin 中，cuobjdump 将 `MUFU.RCP64H` 的浮点源打印为
`3`、`2`、`-5`。[`lift.py`](../../sassdbg/lift.py) 现在对 MUFU 使用浮点
立即数转换。例如 `3` 转为 `0f40400000`，编码器按 MUFU 操作类型生成
原始高字 `0x40080000`。5 个 cubin 共 936 条指令逐位匹配，12 例除法通过。

15 个 histogram 内核都使用 `ATOMS.ADD RZ, [Ra+URc], Rb` 一类的共享内存原子操作。
现有描述已包含地址、数据、结果和 scoreboard 事件，缺少的是自动调度支持列表中
的 `ATOMS`。已同步源配置与生成的 profile。[回归测试](../../tests/asm_construct/test_portval.py)
检查了覆盖地址或数据时等待源释放，以及使用非 RZ 返回值时等待写完成。
15 个 cubin 共 4,680 条指令逐位匹配，7 个 histogram、7 个 mask 和 1 个
silent data corruption 用例均通过。两类定向报告在
`/tmp/coupled-math.4piEc8yl/special/scheduled.json`。

## IMMA 布局后缀（80 个内核已修复）

cuobjdump 将 IMMA 的矩阵操作数简写为 `R16.ROW, R6.COL`。
[`_resize_operand`](../../sassdbg/lift.py) 原先只接受裸寄存器或寄存器组，
导致宽度修复无法继续。现在先取下布局后缀，按 matcher 给出的宽度展开，
再将后缀放到整组之后。上述 `16832` 形式得到
`{R16,R17,R18,R19}.ROW, {R6,R7}.COL`。手写 SASS 的宽度与布局检查保持不变。

原始错误清单中的 80 个 cubin 共 43,184 条指令，调度前全部逐位匹配，
重新调度后 `test_dot` 80 例和 `test_dot3d` 40 例全部通过，kernel key 与
启动次数均与 native 一致。[回归向量](../../tests/asm_construct/test_portval.py)
覆盖 RZ 和寄存器累加器。报告在 `/tmp/coupled-math.4piEc8yl/imma/scheduled.json`。

## HFMA2 往返编码（42 个内核已修复）

原始 `preschedule-errors.json` 中的 42 个 lift mismatch 全部来自
`test_scan2d`。共 71 条 `HFMA2.BF16_V2` 指令的高 64 位异或差为
`0x40000`（整条指令的 bit 82）。它们都带有 `RZ.H0_H0` 和末尾的立即数对。

[`hfma2__RRI` 的 FORMAT](instr/hfma2.md) 把 Rb 的半字选择编码在
`iswzC_as_B`。原 matcher 写入 `iswzB`，导致真正的字段保留默认值。
现在按已选形式绑定源操作数的 swizzle 字段，RAW 延迟规则共用该映射。
保留了调度前的逐位比较。回归包含[原生指令字](../../tests/asm_construct/test_portval.py)
和[非零 Rb 的 GPU 数值对照](../../tests/asm_construct/test_hfma2_iswz.py)。

42 个原始 cubin 共 14,504 条指令，重新编码全部逐位一致。独立目录中
重新调度后，42 个上游用例全部通过，kernel key 和启动次数与 native 一致。
报告在 `/tmp/coupled-math.4piEc8yl/scan/scheduled.json`。原始错误清单保持不变。

## 原始记录中的四个 FP64 dot 数值失败（已定位并修复）

除已知 preschedule blocker 外，当前 partial 中发现 4 个 FP64 dot replacement
数值失败。它们的 native 对应 case 均通过。

```text
test_dot[1-64-64-64-4-False-False-none-ieee-float64-float64-1-None]
test_dot[1-64-64-64-4-False-False-add-rows-ieee-float64-float64-1-None]
test_dot[1-64-64-64-4-False-False-add-cols-ieee-float64-float64-1-None]
test_dot[1-64-64-64-4-False-False-chain-dot-ieee-float64-float64-1-None]
```

失败不是精度阈值边缘：

- none：627/4096 mismatch，max abs `0.15414266`；
- add-rows：143/4096 mismatch，max abs `0.05043732`；
- add-cols：203/4096 mismatch，max abs `0.14829373`；
- chain-dot：994/4096 mismatch，max abs `0.94027388`。

完整 traceback 在 `scheduled.json` 各 test node 的 `failure` 字段。

## FP64 dot reuse

2026-12-13，RTX 5090，驱动 615.71.10。旧 replacement 的四组 mismatch 数量和
最大绝对误差均精确复现。保留调度后的 stall、yield、scoreboard，只恢复 native
reuse 或清零 reuse，四例均通过。只恢复 native 的 NOP 时序后，`none` 和
`chain-dot` 仍错。针对每例的一个致错位，分别将 MOV 和紧随的 STL 的普通
stall 从 1 扫到 11，错误仍在。无需提高全局调度间隔。

在所有 reuse 清零的基础上，每次只恢复一个新增 reuse 标记。单独即可触发
错误的 54 个位置全部是 `MOV.64` 的 B 源，下一条为读取同一对寄存器的
`STL.64`。在完整旧调度中只清除这些位置也能消除四例错误。

| epilogue | 单独致错的位置数 | 代表指令索引（从 0 开始） | reuse 位数（native / 旧计划 / 仅相邻 / 按槽与奇偶规划） |
|---|---:|---:|---:|
| none | 19 | 613 | 98 / 175 / 120 / 144 |
| add-rows | 1 | 554 | 120 / 183 / 146 / 149 |
| add-cols | 17 | 1452 | 101 / 175 / 125 / 150 |
| chain-dot | 17 | 5136 | 129 / 219 / 169 / 188 |

`none` 的关键片段如下，寄存器组按反汇编简写。

```text
613  MOV.64 R12, R18.reuse
614  STL.64 [R1+0x18], R18
615  LDS.128 R16, [R3+UR4+0x8200]    wr=4
616  STL.64 [R1+0x30], R16           req={4}
617  MOV.64 R36, R18
```

在 i617 后截断并分别回读寄存器。i616 已等待 LDS，lane 0 的 R18:R19 是
`-0.016441160206832558`，但 R36:R37 等于 i613 记录的 R12:R13 旧值
`0.03074988509735433`。只开 i613 的 reuse 时 128/128 线程取旧值，关闭后
128/128 取新值。STL 的数据源在 IR 中叫 Rb，但该形式没有 opex B reuse 槽。
该序列显示缓存旧值可以跨过访存指令继续生效。

### fixed collector 与 MIO late collector

用 [独立探针](../../tests/asm_construct/probe_sm120_mov_reuse.py) 保留 i613 到
i617 的数据依赖，每个线程单独写回结果。144 组配置各跑 3 次，每次 128 线程。
把 i616 换为读取 R18:R19 的 STG.64，让它等待 LDS，再让 i617 等待 STG 的
读屏障。STG 写出两个新字，紧随的 MOV.64 仍读出两个旧字。这个对照支持
fixed collector 的 reuse 状态能跨过走 MIO late collector 的指令。

MOV.64 的唯一源在编码中是 Rb。把 i617 换成 IADD3，经 Ra、Rb、Rc 分别
复制 R18 或 R19，只有 Rb 读到旧值。另将 i616 换成普通 IADD3，经 Rb
读 R4 时 i617 低字新、高字旧，改读 R5 时低字旧、高字新。模型应允许
B 槽按奇偶寄存器独立保留旧值。物理 tag 的位布局和缓存所在位置仍待确定。
上述 MOV.64 消费者使用 END_GROUP=0，切换为 1 还会改变高字结果。
详见 [控制码实测](../CONTROL_CODES.md#mov-across-mio)。

用 IADD3 分别在 A、B、C 三个槽上建立标量 reuse，只有同槽、同奇偶的
普通读能使后续读取得新值。在 i613 与 i614 之间增加普通 MOV.64 读取
R18:R19，i617 两个字都取新值。给这条额外的 MOV.64 也加上 B reuse，
i617 又读到两个旧字。因此连续复用时，链上的每一次续用都要重新检查。

### reuse planner 的处理

第一版修复仅允许相邻的同槽读。现在的
[`reuse_planner.py`](../../assembler/reuse_planner.py) 在每个基本块内逆序扫描一次。

- 暂按指令形式的 `timing.instruction_type` 分类。仅 `INST_TYPE_COUPLED_MATH`
  使用主 collector，其余类型统一按独立 collector 处理。这是规划假设，
  硬件探针只覆盖了部分指令形式。
- 按 Ra/Rb/Rc 和 GPR 奇偶分别记录下一次主 collector 读取。即使某个源没有
  对应的 opex reuse 位，也会参与读取匹配。只有新增标记才需要可编码的位。任一半最先
  遇到的相关读必须匹配整个寄存器组。其他槽或另一奇偶位置的标量读可以跳过。
- 独立记录每个 GPR 的下一次写入。STL 不消耗 B 槽的旧值，LDS 对任一半
  的写入都会阻止新增标记。i613 因 i615 覆盖 R18:R19 报
  `intervening-write`。若将 LDS 和 i616 的数据移到其他寄存器，i613
  可以标记 reuse，consumer 为 i617。
- 遇到谓词、控制流、未知寄存器范围或中间的 `END_GROUP`
  就停止匹配。原生标记沿用保留约定，无法证明匹配时记作 `consumer=None`。
  显式要求的 `required_reuse` 必须通过检查，否则报错。

[CPU 回归](../../tests/asm_construct/test_machine_reuse.py) 覆盖整组与部分覆盖、
槽和奇偶冲突、连续续用、原生标记及强制要求。

### 回放时确认执行了替换的 SASS

这批 CUDA 13.1 cubin 带 `.nv.capmerc.text.*`。直接加载原 ELF 时曾出现
入口替换成 EXIT 仍输出完整矩阵的情况，仅比较文件哈希无法排除误通过。
在本机将 `e_flags` 从 `0x09007802` 改为 `0x09007804` 后，入口 EXIT 保持
输出缓冲不变，旧调度也稳定复现原错误。这里没有确定驱动内部选择代码的机制。
scheduled pytest hook 对该格式的加载副本做此转换，记录磁盘 `cached_sha256`
和交给加载器的 `loaded_sha256`，保留磁盘 cubin。专用回放还在每例先做入口
EXIT 对照，并对 native 和 scheduled 使用相同加载方式。

```bash
py=/home/cicuvc/miniconda3/envs/blkw/bin/python
export CUDA_VISIBLE_DEVICES=0
probe=tests/asm_construct/probe_triton_fp64_dot.py
# 旧调度应报错，可比较恢复 NOP 时序、恢复 native reuse 和清零 reuse
"$py" "$probe" /tmp/portval-test-core3/triton-_5btedz4 --controls --repeats 4
# 修复后的独立回放目录
"$py" "$probe" /tmp/coupled-math.4piEc8yl/fp64 --repeats 128
```

新生成的四例上游 pytest 4/4 通过。每例再做 128 次 native 与 scheduled
对照，交替使用原 seed 17 和其他随机输入，512 次全部与 native 逐位一致。
对 `test_core.py::test_dot -k float64` 的所有可执行用例重新调度后，
`compare` 得到 21 validated、84 skipped，kernel key 和启动次数与 native
一致。同一版 planner 重新调度了 `test_standard.py`，177 例通过。
报告在 `/tmp/coupled-math.4piEc8yl/{fp64,standard}/scheduled.json`。
原目录保留旧版 replacement 作为负对照。

21 个 FP64 内核的最终 cubin 中，reuse 位数在仅相邻版、白名单版、
`INST_TYPE_COUPLED_MATH` 分类版分别为 1160、1269、1270。
最后一次新增的是 `15f814cc` 的 i61 到 i64，中间的 ULEA 只读 uniform
寄存器，没有占用 Ra 的 R52。原四个失败用例的 cubin 与白名单版逐字节相同。
相比仅相邻版新增 110 个非相邻标记，其中 17 个跨过了调度器新生成的 `END_GROUP`。
这些是静态编码计数，实际命中率和速度尚未测量。正确性检查不依赖
调度器保留原有的 `END_GROUP` 来清除旧值。

另有独立问题，扩大回归时 `test_trans_4d[perm{5,18,20,22}-shape0-int32]`
曾报错。重新生成的这四个 cubin 与旧版逐字节相同，定向复测只剩 perm18
失败，直接执行 native 四例通过。后续对照见上文 trans_4d 分析。

## 原暂停点的未提交代码改动

以下为初次交接时的 worktree 快照。

```text
M assembler/sass_matcher.py
M assembler/targets/sm120/scheduling.json
M assembler/targets/sm120/v2/generated/profile.json
M portval/pytest_triton.py
M portval/triton_tests.py
M tests/asm_construct/test_machine_ir.py
M tools/port_validate.py
?? notes/sm120/triton_instruction_support_handoff_zh.md
?? notes/sm120/triton_test_core_handoff_zh.md
```

已完成的功能：

- `F2FP` uppercase `extract_B` 和 F2F/F16 source `HSEL` half selector；
- bare `FRND` 优先 F32，`FRND` 加入 scheduling profile；
- FP64 immediate：有限值和 NaN payload 保 raw high32，仅规范 ±inf 转
  double high-word；
- packed-half immediate 保持 raw splitter；
- pytest runner 支持并行 preschedule 和 `--jobs`；
- scheduled hook 可直接加载预生成 `scheduled.cubin`。

注意：`portval.triton_tests.run()` 目前会在 native phase 后删除
`triton-cache`，这是为了此前磁盘不足添加的。当前任务已明确要求不清 cache；
继续当前 run 时应直接执行 scheduled-only 命令，不要再调用完整 `run()`，并决定
后续是否保留或回退这个自动清理行为。

## 重新生成 scheduled phase 的方法

原 9096 个 replacement 使用旧 reuse 规则。hook 会优先加载已有的
`scheduled.cubin`。为避免复用旧结果，另建目录链接 native 文件并重新预调度，
沿用原 Triton cache。无需重跑 native。

```bash
base=/tmp/portval-test-core3/triton-_5btedz4
run=$(mktemp -d /tmp/portval-test-core3/reuse-XXXXXXXX)
py=/home/cicuvc/miniconda3/envs/blkw/bin/python
up=/home/cicuvc/cs/projects/triton-3.7.1/python/test/unit/language
export CUDA_VISIBLE_DEVICES=0
export PYTHONPATH=/home/cicuvc/cs/projects/nvidia-sass-document${PYTHONPATH:+:$PYTHONPATH}
export PORTVAL_RUN="$run"
export PORTVAL_MODE=scheduled
export PYTHONHASHSEED=0
export TRITON_CACHE_DIR="$base/triton-cache"

"$py" - "$base" "$run" <<'PY'
import sys
from pathlib import Path
from portval.triton_tests import preschedule

base, run = map(Path, sys.argv[1:])
(run / "native.json").symlink_to(base / "native.json")
for native in (base / "kernels").glob("*/native.cubin"):
    dest = run / "kernels" / native.parent.name
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "native.cubin").symlink_to(native)
preschedule(run, jobs=16)
PY

"$py" -m pytest -p portval.pytest_triton -q "$up/test_core.py" \
  >"$run/scheduled.resume.log" 2>&1
```

完成后合并 native/scheduled：

```python
import json
import os
from pathlib import Path
from portval.triton_tests import compare

root = Path(os.environ['PORTVAL_RUN'])
native = json.loads((root / 'native.json').read_text())
scheduled = json.loads((root / 'scheduled.json').read_text())
native['exit_code'] = 1  # native has two upstream failures
cases, ok = compare(native, scheduled)
print(len(cases), ok)
```

## 建议接手顺序

1. 给调度器和验证器补充输出 BAR 到 UTMASTG 的时序约束和回归测试。
2. 重新生成 replacement，复跑所有排列和全量 scheduled phase，保留本次运行作为对照。
