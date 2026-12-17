# sm120 结构化 CFG 调度差分测试与路线

<!-- notes-status -->
**Status:** active
**Evidence:** sm120-silicon
**Tier confidence:** medium
**Last verified:** 2026-12-18
**Probe:** NVIDIA GeForce RTX 5090 (sm_120), CUDA_VISIBLE_DEVICES=0 python3 tests/asm_construct/test_cfg_scoreboards.py --gpu
**Open items:** 2
**Audit:** 逐 lane CPU 预期、两次 DRAIN、相同物理 SB 和 reuse 的配对 cubin、损坏控制字的负向测试，以及 CUDA 和 Triton 实际内核。

## Conclusion

目标是为 LLVM 直出 SASS 的后端验证调度约束。固定程序语义、寄存器分配和布局，只改变调度控制字。
P2 在 Machine IR 上增加可选的 `cfg_scoreboards="bounded"`。同一物理 SB 可以同时承载多个
跨基本块的独立 claim。每条可达路径仍须满足自己的数据依赖，容量按整个 warp 的上界检查。
入口必须是一个已汇合的执行组，且普通 SB 为空。默认沿用 `conservative`。下述实验只验证正确性，
减少的静态 req 位数无法直接换算成加速比。

## Evidence

### 初始结构化 CFG

2026-12-14 在 RTX 5090 上运行以下命令。第二条命令包含 42 个 case，分 6 批，合计
228 次 kernel launch。六种形状各 7 个，共 210 个 Machine IR 基本块，84 条静态 BRA，
42 对 BSSY/BSYNC，2 个包含 HMMA 回边的 case。三个分支形状各自覆盖了全部七种外层
mask。DRAIN 与主机侧检查一致，所有候选版本的快照与 DRAIN 逐位相同。

```bash
CUDA_VISIBLE_DEVICES=0 python3 tests/asm_construct/test_schedule_fuzz_cfg.py --gpu
CUDA_VISIBLE_DEVICES=0 python3 tests/asm_construct/probe_schedule_fuzz.py \
    --cfg mixed --cases 42 --length 32 --memory --tensor-rate .25 \
    --mio-rate .55 --guard-rate .3 --modes scheduled reuse experimental \
    --randomize 2 --randomize-fields all --sb-count mixed --reps 4
```

[CPU 回归](../../tests/asm_construct/test_schedule_fuzz_cfg.py)还会有意去掉 join、循环头和
退出路径的 req，并缩短跨回边的 HMMA 间隔，要求验证器拒绝。GPU 回归另用
`--tensor-rate` 等价值 1 强制覆盖两类有 HMMA 的循环。

### P2 配对复跑

2026-12-17 至 18 日在 RTX 5090 上用以下配置复跑上一轮 2 小时的语料。实跑按 8 个
case 的批界拆成不重叠的区间并行执行，合并后核对 seed 0–3543 连续且各出现一次。

```bash
CUDA_VISIBLE_DEVICES=0 python3 tests/asm_construct/probe_schedule_fuzz.py \
    --cfg mixed --cfg-scoreboards both --seed 0 --cases 3544 --batch-size 8 --length 64 \
    --memory --tensor-rate .25 --mio-rate .55 --guard-rate .3 \
    --modes scheduled reuse experimental --randomize 3 --randomize-fields all \
    --sb-count mixed --reps 8
```

去重前和最终版分别完整跑一轮相同的种子。每轮 443 批、17,720 个基本块、294 个带
HMMA 回边的 case。每批先跑 2 次 DRAIN，再跑 2 种策略 × 3 种模式 × 4 份调度 × 8 次重复。
每轮 85,942 次启动，两轮共 171,884 次，全部通过，无超时。
逐 lane 的定向结果满足主机预期，候选快照均与 DRAIN 逐位相同。两种策略逐 PC 对比
cubin，仅允许 req、stall、END_GROUP 改变。覆盖 SB0–SB5 中大小为 2–6 的全部
57 种物理池和 30 种有序双 claim 配对。默认版本的指令、形状、SB 池及双 claim
统计与原来 43,414 次启动的保守实验一致。

每列统计 3,544 × 3 × 4 = 42,528 份 case 调度，排除公共初始化和快照代码。
计数不乘 GPU 重复次数或循环次数。两轮的默认策略计数完全一致。首轮在校正 BRA
等待统计后做了逐份静态复查，第二轮直接在生成时统计。

| 静态计数 | conservative | bounded 去重前 | bounded 最终版 |
|---|---:|---:|---:|
| 读写 claim 总数 | 3,211,104 | 3,211,104 | 3,211,104 |
| claim 同时等待自身 SB | 3,211,104 | 1,426,398 | 1,420,857 |
| req 位 | 5,050,914 | 3,428,070 | 3,319,767 |
| 至少带一个 req 的指令 | 3,464,967 | 2,510,628 | 2,437,050 |
| 至少带两个 req 的指令 | 1,397,082 | 787,779 | 767,391 |
| 未预等且有同 SB 的旧 claim 可达 | 0 | 575,532 | 575,532 |
| 其中存在跨基本块的路径 | 0 | 55,263 | 55,263 |
| 其中存在跨回边的路径 | 0 | 0 | 0 |

最终版省去 1,790,247 个 pre-claim wait。其中 1,214,715 个位置在本路径上没有旧 claim
可达，其余 575,532 个位置可能与旧 claim 共存。前者不能证明兄弟组没有占用该 SB。
逐 PC 核对所有 req，最终版比默认策略删除 1,874,109 位，增加 142,962 位，净减少
1,731,147 位（34.27%）。带等待的指令数减少 29.67%。同一等待可以覆盖多个 claim，
移除预等待后有时必须在更晚的真实消费者上恢复 req。局部去重额外省去 108,303 位。

`cfgsb.*.shared` 根据每个 PC 入口处可能仍未完成的 SB 集合统计。每份调度按
（PC，SB）去重，不把互斥臂串接为同一条路径。`cross_block` 和 `backedge` 是其子集。
统计没有求解不同分支的谓词相关性，也没有扣掉可能在发射间隔内自行完成的请求。
跨块共享涉及 1,444 个种子、12,210 份调度。diamond、if、nested 分别贡献
16,620、9,105、29,538 个位置。普通循环的回边可能反复分歧，容量预算限制了共享，
另用下述固定次数统一分支验证回边。

### P2 定向压力与回边

2026-12-17 至 18 日在同一张 RTX 5090 上测试。

```bash
export CUDA_VISIBLE_DEVICES=0
python3 tests/asm_construct/test_cfg_scoreboards.py --gpu
python3 tests/asm_construct/test_schedule_fuzz_cfg.py --gpu
python3 tests/asm_construct/test_reschedule_cubin.py
python3 tests/asm_construct/probe_schedule_fuzz.py --cfg loop --cfg-uniform-loop \
    --cfg-scoreboards both --seed 60 --cases 32 --length 32 --memory --tensor-rate 1 \
    --mio-rate .55 --guard-rate .3 --modes scheduled reuse experimental \
    --randomize 3 --randomize-fields all --sb-count 2 --reps 16
```

- [单 SB 压力测试](../../tests/asm_construct/test_cfg_scoreboards.py)强制两臂的 LDG 都用
  SB5，汇合后才消费。普通分支让每半个 warp 走一臂，每臂 32 次 load，在第 32 次前补等待。
  用相同的半 warp 谓词执行 `BRA.U.ANY` 时，全组走一臂，每臂 64 次 load，在第 64 次前补等待。
  两例各执行 2 次 DRAIN、32 次默认策略和 32 次 P2，逐 lane 与主机独立计算的每行结果一致。
  这些数是静态容量上界，实际发射时一些请求可能已经完成。
- CPU 负向测试分别删除容量、RAW、WAR、WAW、LDC 首次访问和循环携带依赖所需的等待。
  验证器均拒绝。另检查不能用另一臂的 NOP、可能跳过的谓词 NOP 或没有普通等待能力的
  BSYNC 代替本路径的等待。
- 另用独立的显式状态枚举检查容量分析。固定历史数 K，对每个 SB 枚举所有可达的
  `(PC, 计数)`，遇到谓词指令分别走执行和跳过两种情况。枚举器不合并前驱计数。
  `test_credits_against_explicit_states` 默认覆盖 512 个随机小图，本轮把 seed 扩到
  0–19,999，共 398,400 个抽象指令位置。两种检查的结论完全一致，5,376 个图直接通过，
  14,624 个图超限。调度器为后者共补 47,235 个等待位，枚举复查全部通过。
  这项测试只检查给定 K 时的计数算法，K 自身由独立的分支与回边用例检查。
- 在分歧前和两臂内分别用 LDG 的写 claim 或 STG 的读 claim。汇合后先消费较早或较晚的
  结果，检查新值及 STG 覆盖前读到的数据。每个物理 SB 都覆盖 wr→wr、wr→rd、rd→wr、
  rd→rd 与两种消费顺序，共 48 种配置。P2 仅在汇合后的第一条消费者上等待。
  每次实跑包含 2 次 DRAIN 和 6 × 2 × 32 次候选启动，共 386 次，逐 lane 主机预期
  和各镜像结果一致。全局 load 使用跨启动轮换的地址，store 保存到每个 lane 独占的槽位。
- `--cfg-uniform-loop` 只改变固定次数的 `loop` 和 `loop-if`，将回边改为
  `@P5 BRA.U.ANY`，并在循环头插入独立 LDG 到 R229。R222 每次累加该值，主机按
  输入第 0 行乘实际轮数检查 `cfg.waw`。上列 32 个 `loop` 全部含 HMMA，1,544 次启动
  全通过。默认、P2 去重前和最终版的 req 位分别为 23,277、11,955、11,322，
  对应带等待的指令位置为 17,274、9,576、9,144。最终版有 7,449 个可能共享的位置，
  其中 2,496 个跨基本块，276 个跨回边，228 个跨回边位置属于实际执行至少两轮的 case。
  26 个多轮 case 中共有 90 份调度让上一轮 BREV 的写 claim 与下一轮头部 LDG 的写
  claim 使用同一 SB，且中间和 LDG 本身都没有对它的 req。
- [CUDA cubin 对照](../../tests/asm_construct/test_reschedule_cubin.py)覆盖 9 个内核、
  49 组输入。原始镜像、默认重调度与 P2 的输出一致。后两者的 req 位数从 159 降到 97，
  配对检查仅允许 req、stall 和 END_GROUP 不同。

### Triton 定向回放

使用 Triton 3.7.1、PyTorch 2.13.0+cu130，`TRITON_SRC` 指向同版 Triton 源码。

```bash
python tools/port_validate.py pytest --cfg-scoreboards bounded --jobs 4 --output /tmp/portval-p2 -- \
    -q -p no:cacheprovider "$TRITON_SRC/python/test/unit/language/test_core.py" \
    -k 'test_if or test_nested_if_else_return or test_nested_while or test_while or test_for_iv or test_temp_var_in_loop or test_trans_4d or (test_dot and float64)'
```

先用上述选择器检查早期版本，再在完整 core 中按用例名和原始镜像哈希核对同一子集。
179 个用例通过且启动计数一致，99 个由上游跳过。每阶段 182 次启动，171 个不同镜像。
这组已包含在 core 中，不重复累加。默认、P2 去重前和最终版的 req 分别为 180,375、
97,988、96,678 位。默认与最终版配对的 310,800 条静态指令中，72,012 条控制字改变，
涉及 72 个镜像。物理 claim、reuse 和其他指令位完全一致。

37 个控制流用例、25 个 FP64 dot3d 和 21 个 FP64 dot 中的 18 个加载了改变的镜像。
96 个 trans_4d 在两种策略下镜像相同，仅作回归对照。按默认物理分配，43 个 dot 系列镜像
有 81,178 个可能共享的位置，全部在块内。37 个控制流用例对应 29 个镜像，去掉了部分
预等待，但没有同一路径上尚未等待的旧 claim 到达下一次同 SB 的 claim。

对这 29 个镜像额外做双 SB 压力回放。沿用上面的 lift、协议恢复和 reuse 规划，
在调用 Machine IR 时为每个镜像分别枚举 `scoreboard_seed=0..15`，两侧都设
`scoreboard_count=2`。这些参数传给 `MachineFunction.schedule()`。每个种子每种策略
重放 37 个用例、40 次启动，合计 1,280 次启动。全部通过，实际加载哈希、每个用例的
启动次数和物理 claim 配对均已核对。464 份配对中，340 份有旧 claim 可达，
26 份存在跨块共享，分布于 5 个原始镜像，每个种子至少命中一次。静态 req 从 14,484 位
减至 12,005 位。

例如 `test_if[if]` 的调度 seed 0 在 i4 用 `LDCU.64` 读 UR4/5 描述符。经过
`BRA.U UP0` 和 `@P0 EXIT`，i8 的 `LDC.64` 读 R2/3 地址。两次写 claim 都绑定到 SB4，
中间及 i8 均无 SB4 等待，i9 的 LDG 同时使用两对寄存器并等待 SB4。
[缩小后的 CPU 回归](../../tests/asm_construct/test_cfg_scoreboards.py)还检查去掉 LDG
等待会被拒绝。

### Triton 完整 core 和 standard

2026-12-18 在同一张 RTX 5090 上分别完整运行两个文件。单独复跑 P2 可用以下命令。
core 包含两个上游失败，命令会返回非零状态。

```bash
export CUDA_VISIBLE_DEVICES=0
for suite in core standard; do
    python tools/port_validate.py pytest --cfg-scoreboards bounded --jobs 10 \
        --output "/tmp/portval-p2-$suite" -- -q -p no:cacheprovider \
        "$TRITON_SRC/python/test/unit/language/test_$suite.py"
done
```

为了逐 PC 对照，本轮用 `portval.triton_tests` 的分阶段接口保留同一份私有编译缓存，
从同一份原始 cubin 生成默认和 P2 两套替换镜像。每个阶段单独启动 pytest。三组逐节点
核对 setup、call、teardown 结果和每个原始内核的启动次数。每次加载时核对原始镜像
或对替换镜像执行 `sm120_sass_image` 后的 SHA256。每阶段 core 有 16,363 次加载，
standard 有 249 次加载，顺序一致，全部命中预期镜像。调度和替换错误均为 0。

| 每阶段 | core | standard |
|---|---:|---:|
| 通过且有 GPU 启动的用例 | 8,030 | 177 |
| 通过但没有启动的用例 | 957 | 0 |
| 跳过 | 347 | 0 |
| 原生与两种重调度均失败 | 2 | 0 |
| 通过用例中的 GPU 启动 | 17,386 | 249 |
| 通过用例中的不同镜像 | 9,237 | 162 |
| 其中默认与 P2 控制字不同的镜像 | 8,525 | 162 |
| 使用了改变镜像的通过用例 | 7,198 | 177 |

core 共加载 9,238 个不同镜像。仅失败用例使用的一个镜像不计入下文统计。
`test_dot[1-1-2-32-1-False-False-None-ieee-float8e5-float32-1-None]` 在启动后检查 PTX
是否包含特定 `mma.sync` 文本时失败。`test_gather[src_shape2-indices_shape2-0]`
需要 131,072 字节共享内存，超过 101,376 字节上限，未启动。三个阶段的失败原因相同。

**先按可达控制流分组。** [现有 CFG 构建器](../../assembler/sass_cfg.py)在求可达集前
判定 `linear`。ptxas 在无条件 EXIT 后留下的自跳转 BRA 和 NOP 填充也会让它选择多块
分配器。逐字检查了下表中单块镜像的尾部，确认第一个控制转移是无条件 EXIT，后面只有
自跳转和可选 NOP。这些镜像的 K 为 1，主要检验块内共享。保留原有分类便于比较相同的
物理分配。传给 Machine IR 的纯直线片段仍然使用原有直线分配器。

| 文件与可达形状 | 镜像 | 默认 req 位 | P2 req 位 | 净减少 | 可能共享 | 其中跨块 |
|---|---:|---:|---:|---:|---:|---:|
| core 单块加填充 | 7,534 | 980,114 | 307,491 | 68.63% | 544,819 | 0 |
| core 多条历史上界 K > 1 | 1,007 | 64,686 | 33,509 | 48.20% | 16,902 | 373 |
| core 回退保守策略 | 696 | 108,461 | 108,461 | 0 | — | — |
| standard 单块加填充 | 142 | 8,431 | 3,813 | 54.77% | 2,247 | 0 |
| standard 多条历史上界 K > 1 | 20 | 1,073 | 606 | 43.52% | 45 | 0 |

core 的总 req 从 1,153,261 位降至 449,461 位（减少 61.03%），其中 95.57% 的净减少量
来自单块加填充。standard 从 9,504 位降至 4,419 位（减少 53.50%）。去重前分别为
494,767 和 4,776 位。所有配对的差异均限于 req、stall、END_GROUP。core 有 146,513 条
指令的 stall 下降，另有 34,124 条上升。分支路径、实际等待时间和硬件吞吐仍需另测。

**跨块证据。** 131 个通过用例涉及 125 个存在跨块共享的 core 镜像。重新 lift 这些
镜像，核对完整编码和原生的不可达填充。只把可达前缀交给验证器，避免把 ptxas 在 EXIT
后留下的 W0 自跳转当作可发射指令。对每个跨块位置，从实际控制字反向寻找一条到前序
同 SB claim 的路径，要求中间没有无条件生效的清空操作。找到的 373 个位置与前向统计
一致，每处各取一条路径，按旧、新 claim 字段分为 rd→rd 178、rd→wr 135、wr→rd 41、
wr→wr 19。其中 346 个位置来自 `test_scan2d`。两份完整语料都没有出现跨回边共享，
这部分证据来自上面的统一循环实验。

例如 `test_scan2d[cummax-int32-shape616-0-True-16]` 的 i186 和 i195 分别是
`STS.64 [R19], {R16,R17}` 和 `STS [R4+0x2c0], R36`。两条都声明 rd=SB1。
经过 i188 的 BSYNC、i190 的 BSSY 和 i192 的条件 BRA，沿 fall-through 到达 i195，
中间及 i195 均无 SB1 等待。i204 的 LDCU.64 又可在同一 SB 上声明 wr。

## 生成与观测

[生成器](../../tests/asm_construct/schedule_fuzz_cfg.py)给每个 case 加一段结构化前缀。
`--cfg` 等价于 `--cfg mixed`，也可以指定下表中的单个形状。形状和外层掩码分别以
6 和 7 为周期按 case seed 轮换。分支内部指令、汇合后的消费顺序、内层掩码和循环次数
由独立的随机数生成器决定。标签与目标指令共用一行，占零个发射槽。

| 形状 | 控制流 | 重点检查 |
|---|---|---|
| `diamond` | 双臂，B0 汇合 | 分支前的 LDG 在一侧及 join 消费，两臂对 R226 的定义在 join 合并 |
| `if` | 单臂，未进入的 lane 保留旧值 | 部分定义、未执行的 STG、跳过等待的短路径 |
| `nested` | 外层真分支中再用 B1 分歧 | 子集汇合后再与另一执行组合并 |
| `loop` | 全 warp 固定执行 1–8 次 | 回边的 RAW/WAR、末次结果在出口消费、可选 HMMA |
| `loop-if` | 每轮内部先分歧再汇合 | 进入下一轮前的谓词、汇合与累积结果 |
| `lane-loop` | 每 lane 执行 1 + (lane mod 8) 次 | 逐步退出的 lane 在同一 BSYNC 汇合，保留各自末次值 |

外层分支可用 `--cfg-mask` 固定为 `none`、`all`、`first`、`last-off`、`half`、
`even` 或 `input`。最后一种取输入首行每个字的符号位。`none` 和 `all` 用普通谓词 BRA
构造全 warp 同向的动态路径。分歧区只放 lane 私有运算和有界访存，不写 uniform 状态，
不放 SHFL 或 MMA。固定次数循环在所有 lane 汇合后可按 `--tensor-rate` 生成全 1 的 BF16
HMMA，要求 `--tensor-ops` 包含 `hmma`。

- 分支前连续读取 R226 形成一次 reuse 机会。分支内部的 LDG 改写同一寄存器，汇合后
  再读。另有 LDG 到 MOV 的 WAW 和 STG 到数据覆盖的 WAR。reuse planner 仍然只在块内加标记。
- 循环末尾用 BREV 产生逐轮变化的数据，两条互补谓词 LDG 在首轮和后续轮次读不同输入行。
  下一轮头部累加旧结果，出口单独读取最后一轮。首轮 STG 保存计数器，后续轮次覆盖源寄存器，
  不重复写同一槽。HMMA 的前一轮结果在循环头读取，末轮结果在出口读取。
- R216–R241、P3–P6 和 B0/B1 供 CFG 使用。主机独立计算每个 lane 的路径标记、次数、
  关键寄存器和 store 槽，共 11 个字。它们排在 UP0 与可选 memory 快照之间。
  CPU 只预测定向结果，普通随机指令仍由 DRAIN 提供参考。
- [驱动](../../tests/asm_construct/probe_schedule_fuzz.py)对整段 CFG 做调度，块间不插入
  人工 drain。GPU 每批在独立子进程运行，`--cfg-timeout` 默认为 60 秒。超时或失败后
  父进程保存程序、输入、可用快照、每个 case 的结构参数和复现命令。

## P2 的安全条件

`import_sass(source).schedule(cfg_scoreboards="bounded")` 对非线性 CFG 启用实验策略。
返回的 MachineFunction 保留该选项，`verify_schedule()` 和 `randomize_schedule(seed=...)`
会沿用。控制字本身没有入口信息。重新导入裸 SASS 时要重新证明入口约束，并显式调用
`verify_schedule(cfg_scoreboards="bounded")`。LLVM 后端可以在 kernel 入口建立这个条件。
从活跃 warp 中间截取的一段代码不能自动假定入边已经清空。

### 数据依赖与计数器分开检查

1. [分配器](../../assembler/event_schedule.py)先按原策略选物理 SB，保留随机数消耗顺序。
   仅尝试去掉无谓词普通 claim 对自身 SB 的 pre-claim wait。
2. [路径检查](../../assembler/cfg_schedule.py)从每个未完成事件独立向前走到首次冲突或有效等待。
   允许共享只解除同一 SB 编号引起的复用冲突。寄存器 RAW、WAR、WAW、按字检查的 LDC
   首次访问、控制谓词和顺序边仍须逐路径满足。谓词 claim 保留原等待。一个等待覆盖了
   同一计数器上的多个事件时，每个事件各自检查等待的位置及发射间隔。
3. 检查同一基本块内重复的等待。遍历 producer 时可能先遇到较晚的消费者，再给较早的
   消费者补上同一个 req。若较早的等待无条件生效，中间没有该 SB 的新 claim，也没有
   执行组边界，便可尝试删除后一个普通等待。删除后再次沿路径检查，恢复 LDC 逐字
   首次访问等对位置有要求的等待。不能用某条入边上的等待替代 join 后的等待。
4. [容量分析](../../assembler/cfg_scoreboards.py)按下述上界在必要处恢复等待，之后才求解
   stall 与 END_GROUP。验证器解码最终控制字，重新检查路径、容量和发射间隔。验证阶段
   仅报错，不会修补被检查的控制字。

专属 stream 的 SB 和显式命名的 DEPBAR 阈值 SB 排除在可共享集合之外。无条件的 DEPBAR
零阈值或列表全等待可以清空对应计数。含 CALL、间接跳转、手工或外部协议、
显式 completion 关系、部分参与的 BSSY/BSYNC、BREAK、YIELD 等情况整段采用保守策略。
SASS 里已经丢失的内存序和同步协议仍须由上层提供。

### 为什么同一 warp 不会超过 63 个普通 claim

考虑一个 warp 内 lane 自入口以来走过的完整控制流历史。一个会分歧的分支可能发射两臂，
后继历史数的上界取和，不能直接取最大值。即便经过 BSYNC 又走到了同一 PC，也保留两份
历史。默认参与谓词 PT 的 `BRA.U.ANY` 和 `BRA.U.ALL` 对当前执行组的 Pg 做统一归约，
只走一个后继，故取最大值。带 UPq 的另一种编码仍按可能分歧处理。
这个特例依据 [BRA 归约实测](../sm90/instr/bra.md)，
不依据测试输入恰好同向。反向从每个基本块的 1 开始迭代到不动点，按 32 个 lane 截断，
得到入口最多有 K 份历史。目标与 fall-through 相同的边仍分开计数，提前退出也占一份。

对每个普通 SB，从入口的 0 开始沿前向 CFG 跟踪每条路径上未完成 claim 数的上界。
前驱合并取最大值，回边迭代到不动点。无条件且生效的等待清零，随后每个 claim 加一。
谓词等待可能跳过，等待并重新 claim 时取旧值与 1 中的较大者。每条路径的上限为
`floor(63 / K)`。达到上限且即将再次 claim 时，在该指令补等待。

每次动态 claim 至少可以归到一份发射过它、仍欠等待的历史。分歧前的同一次 claim 可能被
多条路径重复计算，这只放大了上界。因而同一 SB 上同时未完成的 claim 数最多为
`K × floor(63 / K) ≤ 63`。这个证明依赖入口和执行组模型，不依赖兄弟组的等待能否清空
本组计数。它允许用 31、21 分别处理普通菱形和三叶嵌套。可能反复分歧的循环按 K=32
处理，每条路径仅 1 个名额。只有统一回边且没有其他分歧的循环可以用满 63 个名额。

## 路线

| 阶段 | 状态 | 范围 |
|---|---|---|
| P0 | 已接入 | 双臂、单臂、固定次数循环，跨块依赖、逐 lane 观测和 CPU 负向检查 |
| P1 | 已接入基本形状 | 嵌套分歧、循环内分支、不同退出次数。后续扩展为可递归组合的多区域 CFG |
| P2 | 已接入，可选 | 保持物理分配和 reuse 不变，对每条路径检查依赖，并给同时存在的执行组预留容量 |
| P3 | 待实验 | 随机数据依赖分支、BREAK、多出口和间接跳转，保留独立的迭代上限与目标集合检查 |

## History / retracted hypotheses

2026-12-14 从直线 fuzz 扩展到结构化 CFG。保留原有直线模式作为对照。

2026-12-17 修正覆盖统计。按源码顺序线性扫描会把互斥臂当成连续执行。改为沿真实 CFG
传播后，初版仍错误地忽略了无谓词 BRA 的普通 req。例如 `loop-if` seed 46 的调度 seed 0，
i10 的 BRA 已等 SB2。现按 `CBU_OPS_WITH_REQ` 计入该等待，BSYNC 和 BSSY 仍不能据此清空。
这只影响覆盖计数，生成代码不变。

## Open questions

- [待实验] 不同 execution group 对同一 SB 的等待能在哪些条件下相互覆盖？
  P2 独立计算每条路径的义务。若要进一步放宽普通回边，需先证明更紧的同时活跃上界，
  或用专门实验区分一个执行组的等待对其他组的作用。
- [待实验] 更深嵌套或多出口回边是否会暴露不同的 collector 状态或固定延迟边界？
  现有路径标记针对六个模板，扩展到一般 CFG 时还需要可区分迭代顺序的签名。
