# sm_120 控制码对比

`benchmark.py` 比较同一组物理指令上的 ptxas 原始控制码与自动调度。CUDA
编译器只负责生成这组实验的对照样本。LLVM 后端直接产出 SASS 和 cubin。
[RTX 5090 同版本对照](snapshot-results.md) 给出 45 个内核的 123 个形状、
每个形状 51 轮配对时间和可复核的命令。固定 CUDA 指令只测控制码的部分
覆盖 111 个形状，直接 LLVM 编译的部分覆盖 107 个形状。
[双精度实验](fp64-residual-results.md) 单列了除法、平方根和乘加链。
[BF16 HGEMM 循环](bf16-hgemm-results.md) 逐步对照共享地址缩放、
累加器 PHI 与出口寄存器合并，提供四版直出 SASS 和配对计时。
[四 warp 多级 BF16 GEMM](bf16-4warp-results.md) 对比单级、双级和三级 LDGSTS
流水，给出每个 warp 用 128 个 FP32 累加器时的寄存器绑定、cuBLAS 对照和 NCU 数据。
[LDGSTS 地址与宽 PHI 合并](bf16-address-results.md) 记录当前共享内存 swizzle、
六对全局地址、自动分配和短 K 的 LDSM 顺序对照。
[LDSM 地址实验](bf16-ldsm-results.md) 验证 XOR 与指令位移、跨轮复用和
uniform 槽偏移，包含逐线程地址跟踪、预处理对照及 RTX 5090 配对计时。
[累加器清零实验](bf16-zero-pairs-results.md) 比较 `--zero-pairs`、原始指令和
相同寄存器分配下的两种 MOV 对照，给出单 warp 时钟与完整 GEMM 计时。

[早期套件](suite-results.md) 包含 57 个主套件形状、9 个循环或尾块形状
和 12 个原子操作形状的对照表、配对样本和复现命令。
[早期实验](results.md) 保留了分步改动、控制变量和对应版本的数据。

## 只重建 LLVM 直接输出

构建 [sass-llc](../../llvm-sass/) 后，可以在仓库根目录使用
[CPU 复核脚本](replay_direct.py)。它读取本地示例和基准的 LLVM IR，
为每个输入分别生成默认版与调优版机器码，检查 IR 和 cubin 的 SHA256。
计时存档只提供预期散列，不参与机器码生成。这里无需 GPU 或 CUDA 工具。

```sh
e=experiments/sm120_schedule
PATH=/usr/bin:/bin python3 "$e/replay_direct.py"
PATH=/usr/bin:/bin python3 "$e/replay_direct.py" vadd short_mix fdiv64 \
    --dump-dir /tmp/sm120-direct
PATH=/usr/bin:/bin python3 "$e/replay_direct.py" --check-scoreboards
```

第一条命令覆盖主套件 37 个输入、双精度 5 个输入共 84 份 cubin。
第二条还写出对应的 `.ll`、`.sass` 和 `.cubin` 文件。
指定 `--dump-dir` 时，脚本会重新读取磁盘上的 SASS 文本，开启
`strict_deps` 重新组装并逐字节核对 cubin。
第三条对每份输出试验另外两种记分牌策略，共 168 次切换。
每次都预览、按版本提交、严格回编、在新会话重放补丁，
再恢复初始策略并比较原始版本号和 cubin。共 60 次切换改变了映像。
若无需改变控制码，策略变化仍会影响后续编辑，版本号也会随之变化。
设备差分验证和计时见[窄加载实例](narrow-results.md#用编辑接口复现)。
如果编译器变化后输入或输出散列不匹配，脚本返回非零状态。
此时应重新测试生成的内核，再判断原有性能数字是否仍适用。

## 用 CUDA 做运行对照

在仓库根目录执行。把同一版 CUDA 工具放在 `PATH` 最前，GPU 验证使用设备 0。

```sh
export PATH=/usr/local/cuda-13.4/bin:$PATH
python3 experiments/sm120_schedule/benchmark.py --static-only --dump-dir /tmp/controls
python3 experiments/sm120_schedule/benchmark.py --verify-only
python3 experiments/sm120_schedule/benchmark.py --pairs 11 --batch 12 --seed 317 \
    --json /tmp/sm120-controls.json
```

`--cases load_loop fma_chain` 和 `--variants auto grouped tuned` 可以缩小样本集。
每个 TSV 逐条列出原始反汇编和各组控制码。JSON 保留每组 cubin 的 SHA256、
静态计数、驱动 API 版本、计时样本和配对比值。

两种计时入口都支持 `--replicas`，额外加载相同 cubin 的独立副本。
固定指令的入口重复原始映像和已选的 `tuned`，直接 LLVM 对照通常重复
原始 CUDA 和 `llvm_tuned`。这些副本提供同次运行的计时噪声对照。

将同一批实验的 JSON 报告放在一个空目录中，可同时归档并显示分组摘要。

```sh
python3 experiments/sm120_schedule/summarize.py /tmp/measurements/*.json \
    --overview --archive /tmp/snapshot.json.gz
python3 experiments/sm120_schedule/summarize.py /tmp/snapshot.json.gz
```

`--overview` 对每个形状先计算配对比值中位数，再对各形状等权取几何均值。
汇总表中的 P10、P90 和最大值属于这些形状的中位数。常规逐行表格中的
P10 和 P90 则来自单个形状的不同配对轮次。每个方案单独统计实际覆盖的
内核数与形状数。若混入不同设备、编译器散列、时序配置、种子集合、
轮次或批大小，摘要会拒绝合并。

用 `--overview --ratio A/B` 可把任意两种策略直接配对。每轮先计算
A 与 B 的时间比，再汇总到形状和套件。允许重复指定多个比值。
当某个套件缺少一方时，对应位置显示 `—`。若没有任何套件同时测过两方，
程序会报错。例如以下命令隔离了两条生成路径上只调整控制码的收益。

```sh
python3 experiments/sm120_schedule/summarize.py --overview \
    --ratio tuned/auto --ratio llvm_tuned/llvm_default \
    experiments/sm120_schedule/rows-13.4.json.gz
```

## 实验方法

1. 用 `nvcc -O3 -arch=sm_120 -cubin` 编译 [probes.cu](probes.cu)。
   通过 `sassdbg.lift` 和 assembler 回编，逐字核对原始内核的全部机器码。
2. 保留最后一个 `EXIT` 之后的填充和自跳转。对正文擦除所有调度括号，
   包括源操作数的 reuse 位。由每组策略重新计算控制码，并用同一 profile
   独立验证。逐条检查只有第 105 至 124 位允许变化，禁止重排和改寄存器。
3. 所有组统一使用本仓库的 sm_120 SASS ELF 标志 `0x06007804`。在 RTX 5090
   和驱动 615.71.10 上，CUDA 13.1 多内核样本保留原标志 `0x06007802`
   时，修改机器码中的存储源寄存器后仍可能执行原逻辑。为检查实际执行映像，
   单独复制一份对照，把所有 `STG.E`、`STG.E.64` 或 `STG.E.128` 输出数据寄存器改为 `RZ`，
   核对修改范围及全零输出。这个副本不参加计时。
4. 四个 CTA 各 128 线程，循环次数 0、1、7。每组逐字比较独立 CPU 结果，
   浮点使用 `fmaf`。所有形状检查输入未改动和前后保护字节，计时形状在计时
   前后均与原始控制码的 GPU 结果比较。
5. 每个内核用两种 grid 规模。预热后每个 CUDA graph 顺序执行 `batch` 次，
   CUDA event 测量整张图并除以次数。每轮随机排列所有组，再逆序各运行一次，
   取正反均值。表中的时间比为每轮候选耗时除以同轮原始耗时的中位数。
   小于 1 表示候选较快。JSON 的 `p10` 和 `p90` 取排序后的相应样本。

## 策略

| 组 | CFG scoreboard | 自动 reuse | RAW 间隙库 |
| --- | --- | --- | --- |
| native | 保留 ptxas | 保留 ptxas | 保留 ptxas |
| auto | conservative | 关 | 无 |
| bounded | bounded | 关 | 无 |
| grouped | grouped | 关 | 无 |
| existing | bounded | 开 | raw-gap-rules |
| all_reuse | grouped | 开 | 四个库 |
| scalar | grouped | balanced | raw-gap-rules 与 scalar-pairs |
| tuned | grouped | balanced | 四个库 |

`grouped` 和 `bounded` 依赖同一入口条件。每个 warp 以一个收敛组从
kernel 入口开始，各 scoreboard 计数为零。普通 claim 优先与同一等待点、
同类读写的事件共用计数器。CFG 上仍逐路径检查依赖和计数上界。沿用
`bounded` 的组内归约分支规则，额外识别无按线程谓词、默认全组参与、
使用统一谓词 UPq 的 `BRA.U` 和 `BRA.U.ALL`。普通分歧路径仍按路径计数
保留容量，上限为 32 个独立历史。未知入口状态的函数片段保留默认策略。

在符合 `grouped` 条件的直接控制流中，跨块间隙若经过循环入口，优先在
任何环都无法到达的入口前缀补足所需周期。前缀容量不够时仍在其余路径上
分摊，并重新验证每条依赖。例如，一次性的计数器初始化到循环内第一次
更新之间的等待可以放在初始化处，避免在循环头的每次迭代重复承担。
验证见 [test_grouped_entry.py](../../tests/asm_construct/test_grouped_entry.py)。

`balanced` 允许在连续两条有寄存器真依赖、且每条最多读取两个通用寄存器
槽的情况下保留 END_GROUP。已存在或显式要求的 reuse 仍按正常规则处理。
如果最后求得的控制码在可选标记和下一次读取之间结束了发射组，则撤销
受影响的可选槽位并重新求解。消费指令本身仍可以结束发射组。
调用者需把选用的 profile 和 scoreboard 模式带给重导入后的验证。

当一个基本块内的 stall 字段容量不足，`balanced` 还会检查能否仅撤销新选的
可选 reuse 来补足缺口。例如，两条相互依赖的 HMMA 中间只隔一条 NOP，
生产者的 reuse 把可用间隙限制在 11 + 15，无法覆盖 29 周期。撤销后重新
求解得到 14 + 15。消费端自己的 reuse 保持不变。若同一块内有多处互不重叠
的缺口，可批量解除限制并重解。显式要求和从原文保留的标记均受保护。
验证见 [test_balanced_padding.py](../../tests/asm_construct/test_balanced_padding.py)。

显式 `required_reuse` 从标记位置到消费位置前一条指令保持同一发射组。
中间指令的 stall 上限为 11。若延时足够分摊，求解器会重新分配间隙。
遇到必须结束发射组的固定控制码或无法编码的长依赖时，调度器会拒绝此次
请求。重计时也保留约束。相关测试见
[test_required_reuse_groups.py](../../tests/asm_construct/test_required_reuse_groups.py)。

```python
from assembler import import_sass

profiles = ["assembler/latencies/sm120.raw-gap-rules.json",
            "assembler/latencies/sm120.scalar-pairs.json",
            "assembler/latencies/sm120.kernel-pairs.json",
            "assembler/latencies/sm120.math-pairs.json"]
trial = import_sass(source).schedule(cfg_scoreboards="grouped", reuse="balanced",
                                     latency_profile=profiles)
trial.verify_schedule(latency_profile=profiles)
```

### 交互调度开销

```sh
/usr/bin/time -f '%M KiB' python3 experiments/sm120_schedule/profile_cost.py
```

这个 CPU 测试在同一段 6 条指令上重复 `schedule` 和 `verify_schedule`，
两组都选 `grouped` 和 `balanced`，只切换 RAW profile。标准 sm_120
后端以 catalog 和按次序读到的文件全文为键，最多缓存 8 组只读的地址、
槽位和修饰符匹配表。每次调用有自己的规则对象和绑定结果。文件每次重新
读取，即使长度和时间戳不变也能识别修改。外部传入的可变数据库默认不缓存。

本机按默认参数先后执行 5、100、250、500 对调用。最后一批每对带
profile 的耗时从提交 `6da5622` 的 8.22 ms 降至 1.62 ms，无 profile
的两次分别是 1.17 和 1.18 ms。进程峰值 RSS 从 257708 KiB 降至
174692 KiB。弱引用计数显示最后一次回收后留存的临时延时模型从 781
个降至 0 个。时间和内存仅作本机参考。文件热更新、并发请求、只读表及
独立生命周期检查见
[test_latency_profile_cache.py](../../tests/asm_construct/test_latency_profile_cache.py)。

### 转发与等待

[scalar-pairs](../../assembler/latencies/sm120.scalar-pairs.json) 覆盖相邻普通
IMAD、IADD3、SHF、LOP3、IADD、LEA 和 HFMA2.BF16_V2 的指定寄存器路径。新增规则只在
同一基本块内的相邻指令生效。每个物理字与每个读槽分别匹配，其他 RAW、
WAR、WAW、资源下界和发射限制仍参与求解。

[kernel-pairs](../../assembler/latencies/sm120.kernel-pairs.json) 显式选择
`when.consumer_kind = "decoupled"`。它要求固定延迟生产者和消费指令双方
给出准确的 variant、槽位和宽度。读取端在实际物理读集合上检查连续寄存器
范围，可以覆盖执行谓词和地址对。旧规则及其通配符只匹配原有固定延迟端点。
生产者必须无条件执行，只有执行谓词自身作为读端时允许消费者带谓词。
下表给出已验证的子集，精确字段和操作数条件以 JSON 为准。

| 生产者 | 读取端 | 默认周期 | 选用后 |
| --- | --- | --- | --- |
| ISETP.LT.U32.AND 或 ISETP.EQ.AND | 普通 BRA 的 Pg，正反极性 | 14 | 13 |
| IMAD.WIDE.U32，乘数 4 | 无偏移 32 位 LDG.E 或 STG.E 的 Ra 寄存器对 | 8 | 6 |
| FADD、IMAD 或立即数加项 FFMA | 无偏移 32 位 STG.E 的 Rb | 8 | 6 |
| FADD、乘数 2 的 IMAD 或移位 1 的 LEA | SHFL.BFLY 的 Ra | 8 | 5 |
| FADD.FTZ 或 FMNMX.FTZ 取最大值且 Pp 为 !PT | SHFL.BFLY 的 Ra | 8 | 5 |

这些规则只缩短数值 RAW 下界。S2R、LDG、SHFL 等可变延迟结果仍按事件
等待，晚读冲突仍使用相应的读屏障。验证时运行

```sh
python3 tests/asm_construct/test_grouped_scoreboards.py --gpu
python3 tests/asm_construct/test_balanced_reuse.py
python3 tests/asm_construct/test_scalar_gap_profile.py --gpu
python3 tests/asm_construct/test_bf16_gap_profile.py --gpu
python3 tests/asm_construct/test_kernel_gap_profile.py --gpu
```

最后一组在支持 CUDA VMM 的设备上把两个 2 MiB 分配映射到相隔 4 GiB 的
虚拟地址，分别检查新旧地址高低字。分支测试预先写入相反谓词，shuffle
逐步回读中间值。测试检查实际编码的 stall，并确认每条待测消费指令的
等待位为空，避免无关等待隐藏故障。

### SHFL 读取间隙的正反对照

```sh
python3 experiments/sm120_schedule/check_shuffle.py --reps 16 --json /tmp/shuffle.json
```

[check_shuffle.py](check_shuffle.py) 使用手写 SASS 把三个生产者分别紧接
`SHFL.BFLY PT, Rd, Ra, mask, 31`。所有地址在探针之前独立计算，测得的
值只作为数据写回。每组先等待 15 周期，生产者和 SHFL 均无等待位。
每次启动只用一个 CTA，32 或 128 个线程。每个线程覆盖四种源和目的重叠
关系、八个掩码。地址范围两侧的保护字节逐次检查。

在本机 RTX 5090、驱动 615.71.10 上，逐一切换 END_GROUP 后，每个
stall 值各有 192 次启动。W5、W4、W3 逐字通过，W2 有 192 次失败。
例如 IMAD 将 lane 0 的 0 更新为 37，再做掩码 0 的同址 SHFL，W2 时
读回了 0。详见[逐组观测与机器码摘要](shuffle-boundary.json)。
另在 `test_kernel_gap_profile.py --gpu` 对 192 个 CTA、32/96/128
线程、全部 32 个异或掩码逐步回读，并在部分样例中随机变更 END_GROUP。
W5 为目前启用的保守值。较短间隙的成功样本只覆盖特定发射环境和输入，
不足以作为通用最小值。实验中的 W2–W4 不加入调度 profile。

### 均匀分支回边

```sh
python3 experiments/sm120_schedule/check_backedge.py --verify-only
python3 experiments/sm120_schedule/check_backedge.py --seed 317 --pairs 11 --batch 8 \
    --json /tmp/sm120-backedge.json
```

[check_backedge.py](check_backedge.py) 用手写 SASS 生成 24 组循环。
每轮先递减统一寄存器、更新 UP0，再对多条独立的 FFMA 或 IMAD 链各做
若干次乘加，最后通过 `BRA.U UP0` 继续迭代。名称 `FFMA_8x4`
表示 8 条独立链各做 4 次乘加。每个线程把最终累加器的原始 32 位字
按模 2³² 求和。CPU 对照检查四个 CTA、1、3、9 轮和前后保护字节。
计时形状为 64 个 CTA 跑 512 轮和 1024 个 CTA 跑 256 轮。

此探针在 JSON 中将 `native` 约定为 `tuned` 直接调度的 SASS。
所有变体只调整回边控制码，逐一验证间隙、scoreboard 和其他机器码不变。
`open`、`close` 在现有间隙下分别尝试保持发射组和结束发射组。
`wN` 使用至少 N 个周期并结束发射组，`w6open` 使用至少 6 个周期并
尝试保持发射组。所有组都保留已有的更大等待值。这里没有 CUDA 编译步骤。

`--suite short` 选择短循环，`--suite alignment` 遍历八种起点位置。
[回边测量与旧策略复现](backedge-results.md) 列出三套实验。
现行 `grouped` 只对满足条件的独立标量乘加链尝试将均匀回边 W1 Y0
改为 W6 Y1。当前探针直接运行时，基线已经包含该优化。

### 混合控制流差分

[check_cfg.py](check_cfg.py) 复用仓库已有的
[生成器](../../tests/asm_construct/probe_schedule_fuzz.py)，对同一个程序分别
执行逐指令 DRAIN 参考、`grouped`、`tuned` 和随机重分配 stall 与 END_GROUP
后的 `tuned`。参考内核的分支路径和特定寄存器结果还要通过逐 lane CPU
检查。每个批次在独立进程执行，默认 60 秒超时。加 `--cpu-only` 可以只做
生成、调度、编码和非控制位比较。

```sh
python3 experiments/sm120_schedule/check_cfg.py --seed 0 --cases 96 --reps 4
python3 experiments/sm120_schedule/check_cfg.py --seed 96 --cases 96 --reps 4 --tensor-rate 0.06
```

RTX 5090 上这两组命令的 192 个程序全部通过。共 26,185 条待调度指令，
336 次内核启动，覆盖六种 CFG、21 个正反极性 UPq 循环、跨块 scoreboard
依赖、加载覆盖旧值、存储源重用和混合张量运算。该差分关注正确性。

采用循环入口优先和失效复用清理后，另测 768 个程序。第一个种子分别为
0、192、384、576，各运行 192 个，统一使用 `--batch-size 16 --reps 4`。
四组 `--length` 分别为 64、64、96、128，`--tensor-rate` 分别为
0、0.06、0.06、0.12。合计 125,536 条待调度指令，672 次启动，85 个
UPq 循环和 2,112 个跨块事件，全部通过。

采用含浮点归约规则的四份 profile 后，在 RTX 5090 上再测 256 个程序。
三批共 52,663 条待调度指令、224 次发射，包含 28 个 UPq 循环。
静态分析计得 746 个可能跨块的等待和 515 个 DMMA 读屏障声明。
所有差分检查均通过。

```sh
python3 experiments/sm120_schedule/check_cfg.py --seed 1024 --cases 96 \
    --length 128 --tensor-rate 0.08 --batch-size 16 --reps 4
python3 experiments/sm120_schedule/check_cfg.py --seed 1120 --cases 64 \
    --length 128 --tensor-rate 0.08 --batch-size 16 --reps 4
python3 experiments/sm120_schedule/check_cfg.py --seed 1184 --cases 96 \
    --length 128 --tensor-rate 0.08 --batch-size 16 --reps 4
```

## 直接 LLVM 对照

先构建 `build/llvm-sass/sass-llc` 或设置 `SASS_LLC`，然后执行

```sh
python3 experiments/sm120_schedule/compare_llvm.py --verify-only
python3 experiments/sm120_schedule/compare_llvm.py --pairs 11 --batch 12 --seed 317 \
    --dump-dir /tmp/llvm-controls --json /tmp/sm120-direct.json
```

[compare_llvm.py](compare_llvm.py) 读取 [vadd.ll](../../llvm-sass/examples/vadd.ll)
并生成两个相同 ABI、各有 96 次乘加的 LLVM 直线链。使用 `sassllvm.compile_ir`
分别产生 `llvm_default` 和 `llvm_tuned` 两组独立 cubin，逐指令确认它们只在
控制位上不同。另用 nvcc 编译 [direct.cu](direct.cu) 中计算相同结果的三个
CUDA 内核。保留其原始控制码的组仍为 `native`，`auto` 与 `tuned` 在这组
CUDA 物理指令上重新调度。LLVM 与 CUDA 之间的耗时差异包含选指、排序、
寄存器分配和控制码等所有因素。比较同一编译器的两种调度策略可以只看控制码。

三个内核均取 `out, x, y, n` 四个参数，每个线程只处理一个元素。
`imad96` 在模 2³² 下重复 `a = a * b + i`，`ffma96` 重复单精度融合乘加
`a = fmaf(a, b, 0.0625f)`。验证使用 512 个线程，分别处理 0、1、127、128、
195、511 和 512 个元素。每个计时形状也保留 37 个未写元素，逐字检查尾部。
`--dump-dir` 导出 LLVM 输入、直接生成的两份 SASS 和 CUDA 的控制码对照表。

### Warp 与共享内存

```sh
python3 experiments/sm120_schedule/compare_llvm.py --suite collectives --verify-only
python3 experiments/sm120_schedule/compare_llvm.py --suite collectives --pairs 17 \
    --batch 12 --seed 317 --json /tmp/sm120-collectives.json
```

这一组使用两个指针参数 `out, src`，所有 CTA 必须恰有 128 个线程。
[collectives.py](collectives.py) 按 [warp_sum.ll](../../llvm-sass/examples/warp_sum.ll)
的蝶形树生成跨 CTA 不重叠的 LLVM 输入。每个 warp 做 5 次 SHFL.BFLY 与
FADD，所有成员保留总和。`warp_chain` 在入口块展开 64 轮。每 8 轮乘以
2⁻⁴⁰ 抵消 40 次加法的累计放大，再加回原始逐 lane 输入。CPU 逐级按
float32 舍入后核对。`reverse_block` 则直接编译
[shared.ll](../../llvm-sass/examples/shared.ll)，每块用一个 512 字节共享
数组和一次 CTA 屏障反转元素。CUDA 对照在 [collectives.cu](collectives.cu)。
CPU 验证覆盖 1、3、17 个 CTA，计时使用更大规模。

### BF16 Tensor Core

```sh
python3 experiments/sm120_schedule/compare_llvm.py --suite tensor --verify-only
python3 experiments/sm120_schedule/compare_llvm.py --suite tensor --pairs 17 \
    --batch 12 --seed 317 --json /tmp/sm120-tensor.json
```

[tensor.py](tensor.py) 构造 1 次或 64 次连续
`llvm.nvvm.mma.m16n8k16.row.col.bf16` 调用。每个 CTA 恰好 128 个线程，
每个 warp 计算一个 16 × 8 输出矩阵。参数为 `out, a, b, c`。每个 lane
加载四个 32 位字的 A、两个字的 B、四个 float 的 C，存储四个 float 的 D。
A 和 B 每字打包两个 BF16。第 j 次乘加使用前一次输出作为 FP32 累加器。
这些相邻指令也覆盖直出后端为长延迟插入 NOP 的逻辑。
在这组比较中，两种 LLVM 策略允许生成不同数量的填充指令。比较时只移除
后端明确标注且无条件执行的 NOP，再严格核对其余指令的标识、顺序和非控制位。
`generated_nops` 记录各自填充数量，`changed` 记录其余指令控制码变化数。
固定物理序列的两组对照仍逐指令检查，保留所有填充。

[tensor.cu](tensor.cu) 使用 CUDA WMMA 的 16 × 16 × 16 接口。B 和 C
复制前八列至后八列，只写回 D 的前八列。这里的寄存器内布局针对 sm_120
实测，升级编译器后需要重新验证。1、3、17 个 CTA 的验证形状使用小整数
矩阵，对每个输出元素独立计算 `D = C + N * (A × B)`，整个运算可用 FP32
精确表示。计时形状使用随机有限正数，各组结果与 CUDA 原始控制码逐位比较。

### 向量与窄数据

```sh
python3 experiments/sm120_schedule/compare_llvm.py --suite packed --verify-only
python3 experiments/sm120_schedule/compare_llvm.py --suite packed --pairs 17 \
    --batch 12 --seed 317 --json /tmp/sm120-packed.json
```

[packed.py](packed.py) 和 [packed.cu](packed.cu) 的六个负载使用
`out, x, y` 三个指针，每个 CTA 恰好 128 个线程。CPU 对照覆盖 1、3、
17 个 CTA。16 位乘加链每一步只舍入一次，乘数接近并小于 1，使结果
有限。两个转换样例先执行 FP32 加法、舍入到 FP32，再转换目标格式。

| 负载 | 每个线程的计算 |
| --- | --- |
| half2_chain、bf16_chain | 两个 FP16 或 BF16 元素各执行 96 次 `v = fma(v,y,x)` |
| float4_chain | 四个独立的 FP32 元素各执行 32 次融合乘加 |
| short_mix | 8 对带常量偏移的有符号 16 位、无符号 8 位加载，再做整数乘加链 |
| half_convert、bf16_convert | 两个 FP32 元素分别相加，再打包为 FP16 或 BF16 |

相邻普通 `HFMA2.BF16_V2` 的 `Rd → Ra` 采用 4 周期。限定纯寄存器形式、
无条件、无修饰和默认输入排列。读同一字的其他槽位仍施加各自的约束。
[test_bf16_gap_profile.py](../../tests/asm_construct/test_bf16_gap_profile.py)
用 192 个 CTA、32 或 128 个线程、四种奇偶与重叠分配、不同起始位置和
两种 reuse 策略核对 33 条指令的链。每个相邻位置都检查编码间隙和
消费端没有等待位，所有数据逐字与 BF16 舍入结果比较。

### 窄类型加载与整数乘加

`short_mix` 直接从 LLVM 编译后，连续加载 8 个有符号半字和 8 个无符号
字节，用 8 次整数乘加合并。以下探针固定 37 条机器指令，在 11 种网格下
分别测试记分牌分配、LDG 的发射间隙以及 IMAD 的计算间隙。

```sh
e=experiments/sm120_schedule
python3 "$e/compare_llvm.py" --suite narrow_loads --replicas --verify-only
python3 "$e/compare_llvm.py" --suite narrow_loads --replicas --pairs 13 --batch 16 \
    --seed 317 --json /tmp/narrow.json --dump-dir /tmp/narrow
python3 "$e/summarize.py" --relative-to llvm_default /tmp/narrow.json
```

| 记分牌布局 | LDG 间隙 | 原 IMAD 间隙 | 缩短 IMAD 间隙 |
| --- | --- | --- | --- |
| 默认 | 默认 | llvm_default | base_short |
| grouped | 默认 | waits_long | waits_short |
| grouped | 缩短 | grouped_long | llvm_tuned |

在每行内只改变 IMAD 的 stall。第一行和第二行之间只改变等待与读写屏障，
第二行和第三行之间只改变 LDG 的 stall。默认布局中有些指令必须在声明
屏障后等待两个周期，因此不构造默认记分牌搭配缩短 LDG 间隙的版本。
每种版本都通过 [独立时序检查及机器码比对](narrow.py)。
默认版和调优版分别与编译器的原始 cubin 逐字节核对。
[11 个网格的对照](narrow-results.md) 显示，512 个 CTA 时的差距
主要来自记分牌布局，4096 个 CTA 时各方案的时间比接近 1。

### 循环和尾块归约

```sh
python3 experiments/sm120_schedule/compare_llvm.py --suite flow --verify-only
python3 experiments/sm120_schedule/compare_llvm.py --suite flow --pairs 17 \
    --batch 12 --seed 317 --json /tmp/sm120-flow.json
```

[flow.py](flow.py) 与 [flow.cu](flow.cu) 中的循环使用 `out, input, rounds`
三个参数。每个线程开始时读一个 32 位元素，结束时写一个。LLVM IR 使用
入口条件分支、循环计数器与累加器 PHI、条件回边和出口 PHI。
`rounds = 0` 时直接返回输入。CPU 在四个 CTA 上分别核对 0、1、7 和
16 轮，整数运算按模 2³² 计算。

| 负载 | 每轮计算 | 64 CTA 轮数 | 1024 CTA 轮数 |
| --- | --- | ---: | ---: |
| imad_loop | 32 次 `x = x * (input[i] \| 1) + i` | 512 | 256 |
| ffma_loop | 32 次 `x = fma(x,0.9999f,1.0f)` | 512 | 256 |
| warp_loop | 依次用掩码 1、2、4、8、16 做蝶形交换，将交换结果的两倍加上当前值和全局线程号 | 256 | 128 |

[reduce_tail](../../llvm-sass/examples/reduce_tail.ll) 使用参数
`out, input, n`，每个 CTA 的 128 个线程先把越界值置零，做 warp 归约，
再经共享内存和 CTA barrier 合并四个部分和。每个 CTA 只输出一个 32 位字，
其余输出空间必须保持未写状态。CPU 对照覆盖四个 CTA、空输入、只含一个
有效元素、整 warp、整 CTA 和部分尾块。计时用 512、8192、65536 个 CTA。
每个网格最后 37 个线程越界。

### 原子操作

```sh
python3 experiments/sm120_schedule/compare_llvm.py --suite atomics --verify-only
python3 experiments/sm120_schedule/compare_llvm.py --suite atomics --pairs 17 --batch 12 \
    --seed 317 --json /tmp/sm120-atomics.json
```

[atomics.py](atomics.py) 与 [atomics.cu](atomics.cu) 使用 128 个线程的
完整 CTA。所有操作均为 32 位无符号整数。小规模验证为每个映像分配独立的
全局工作区，每次执行后检查输出、工作区和保护字节。计时形状默认采用
`--counter-layout shared`，把全局计数器放在同一地址，并在同一 CUDA
stream 中逐个执行候选。计时前逐个检查原值恢复，计时后再次读取。
`--counter-layout private` 可复现每个候选使用不同全局地址的旧测法。
两种模式始终使用独立的输出区。这里的 shared 专指多个实现复用同一块
全局工作区，核函数内共享内存的分配保持不变。

所有直接 LLVM 对照均可使用 `--replicas`，重复加载原始 CUDA 和 LLVM 调优版
的相同 cubin，另外报告 `native_copy` 和 `llvm_tuned_copy`。
观察这两组与各自原组的差异，有助于识别布局、顺序和短时计时噪声。

| 负载 | 每个线程的计算 | 预期输出 |
| --- | --- | --- |
| add_pair | 对独有的随机初值 x 先加再减全局线程号加一 | 两个旧值之和 `2x + i + 1` |
| cas_pair | 对独有的零初值做两次 CAS，先换成 `i + 1` 再换回零 | 两个旧值之和 `i + 1` |
| warp_tickets | 每个 warp 共用一个 CTA 共享计数器，每个线程原子加一四次 | 全 warp 取到的旧值之和 8128 |
| global_tickets | 改用每个 warp 独有的全局计数器，最后由 lane 0 减去 128 | 全 warp 取到的旧值之和 8128 |

竞争顺序会改变单线程取到的数值。对全 warp 求和可消除顺序差异，
同时保持对每次原子操作返回值的依赖。共享计数器初始化使用一次 CTA barrier。
全局计数器在读取四次返回值后做 warp 归约，再进入单线程清零分支。

### 向量点积、共享转置和矩阵乘法

```sh
python3 experiments/sm120_schedule/compare_llvm.py --suite tiles --verify-only
python3 experiments/sm120_schedule/compare_llvm.py --suite tiles --replicas \
    --pairs 17 --batch 12 --seed 317 --json /tmp/sm120-tiles.json
```

[tiles.py](tiles.py) 与 [tiles.cu](tiles.cu) 使用固定的 128 线程 CTA。
见 [RTX 5090 上的三版对照和逐项实测](tiles-results.md)。
每个 CTA 处理独立数据，所有矩阵采用行主序。CPU 验证使用 1、3、17 个
CTA，浮点输入为 1 至 8 的整数，乘积和各级累加均可精确表示。计时输入
使用 0.5 到 2 之间的随机有限正数，要求与 CUDA 逐位一致。转置核使用
任意 32 位字。包含多条输出存储的内核对每条存储都验证 `RZ` 替换范围。

| 负载 | 每个 CTA 的计算 |
| --- | --- |
| warp_dot | 每线程加载两组 float4，用乘法和三次 FMA 做局部点积。每个 warp 再通过五级蝶形交换完成一个长度 128 的 FP32 点积 |
| block_dot | 把四个 warp 结果写入共享内存，CTA 同步后再归约，输出一个长度 512 的 FP32 点积 |
| transpose16、transpose32 | 分别转置一个 16 × 16 或 32 × 32 矩阵，共享内存每行补一个字。每线程分别加载和保存 2 或 8 个字 |
| gemm16k8 | 把 16 × 8 和 8 × 16 两个 FP32 矩阵加载到共享内存，同步后每线程用两条长为 8 的 FMA 链算出两个结果 |

### 分离转置中的两段访存

```bash
python3 experiments/sm120_schedule/compare_llvm.py --suite transpose_order \
    --pairs 13 --batch 8 --seed 317 --dump-dir /tmp/tile-orders --json /tmp/tile-orders.json
```

对生成的转置 IR，分别改变 CTA 屏障两侧的存储分组。在累积足够多的读取后，
按原有顺序执行对应的存储。最后一组允许不足指定大小。屏障前读取全局内存
并写共享内存，屏障后读取共享内存并写全局内存。分组不会跨越屏障。
所有 IR 都经同一个 `tuned` 模式编译，允许后端再次调序。查看
`--dump-dir` 的 SASS 和 JSON 中的 cubin 哈希，可确认最终分组是否有区别。

| IR 变体 | 屏障前一组的存储数 | 屏障后一组的存储数 |
| --- | ---: | ---: |
| initial | 1 | 1 |
| loads | 8 | 1 |
| reads | 1 | 8 |
| both | 8 | 8 |
| two | 2 | 2 |
| four | 4 | 4 |

### 比较 GEMM 的共享内存读取宽度

```bash
python3 experiments/sm120_schedule/compare_llvm.py --suite gemm_width \
    --pairs 17 --batch 12 --seed 317 --dump-dir /tmp/gemm-width --json /tmp/gemm-width.json
```

固定 `gemm16k8` 的乘加顺序和共享布局，仅改变左矩阵两行的加载类型。
左矩阵基址 16 字节对齐，每行 32 字节。三个版本 `scalar`、`pair` 和
`quad` 分别以单浮点、双元素和四元素向量读取，再提取标量供各级 FMA 使用。
右矩阵的列访问间距为 64 字节，维持标量读取。向量化会同时改变调序、
寄存器分配和等待位置，可在 `--dump-dir` 检查各份 IR 与 SASS。
当前后端可以自动合并符合条件的标量加载，因此 `scalar` 和 `quad`
描述的是输入 IR 的加载宽度，最终机器码可能相同。

## FP32 除法和平方根

```bash
python3 experiments/sm120_schedule/compare_llvm.py --suite refine --verify-only
python3 experiments/sm120_schedule/compare_llvm.py --suite refine --replicas \
    --pairs 11 --batch 6 --seed 317 --json /tmp/sm120-refine.json
```

[refine.py](refine.py) 并排测量 LLVM 的 `fdiv` 和 `llvm.sqrt.f32` 与
[refine.cu](refine.cu) 的 `__fdiv_rn` 和 `__fsqrt_rn`。每个线程做一次运算
或串行做八次，每次把上一步的 FP32 结果作为输入。每个 CTA 有 128 个线程，
计时网格为 64、2048、32768 个 CTA。随机输入在 [0.5, 2) 内，较大的计时网格
也要求与 CUDA 逐位一致。小网格另加入正负零、次正规数、最小正规数、
最大有限数、负数除法、上溢和下溢，用 CPU 逐步舍入的商及 libm 的
`sqrtf` 作独立参照。样本未穷尽所有舍入边界和 NaN 情况。

CUDA 代码在入口 `EXIT` 之后可能仍有被调用的辅助函数。此组保留整段 CUDA
代码，逐字校验往返汇编，通过独立的零输出版本核对实际执行映像。
`entry_words` 统计到第一个 `EXIT` 为止，`instructions` 包括辅助函数与填充。
计时比较原始 CUDA 和两种直接 LLVM 编译结果，跳过 CUDA 控制码重排。
见 [三版时间对照、连除范围条件及原始样本](refine-results.md)。

## 异步搬运和矩阵加载

```sh
python3 experiments/sm120_schedule/compare_llvm.py --suite staged --replicas --verify-only
python3 experiments/sm120_schedule/compare_llvm.py --suite staged --replicas \
    --pairs 17 --batch 12 --seed 317 --dump-dir /tmp/staged --json /tmp/staged.json
```

[staged.py](staged.py) 和 [staged.cu](staged.cu) 每个 CTA 有一个 warp，
共同完成两个 16 × 16 行主序 BF16 矩阵的乘法，输出完整的 FP32 矩阵。
每线程分别异步搬运两个 16 字节片段，两次单独提交，先等待第一组并读取
左矩阵，再等第二组并读取右矩阵。LLVM 版本在两次等候后分别用 warp 同步
和 `LDSM.16.M88.4`、`LDSM.16.MT88.4` 获取四个 8 × 8 子块。
两条独立的 HMMA 链计算左、右半幅结果。CUDA 版本使用
`__pipeline_memcpy_async` 和 WMMA。

`staged_mma`、`staged_mma8` 和 `staged_mma32` 的同一对输入分别累加
1、8、32 遍，数据只搬运一次。小网格使用 −8 至 8 的整数，独立 CPU 逐元素
核验全部输出。大网格使用 [0.5, 2) 的 BF16 输入，与 CUDA 逐位比较。
对每条 `STG.E.64` 的零结果见证仍逐字核对，只有数据寄存器字段可以改变。
[GB202 实测](staged-results.md) 给出 9 个形状的配对结果和原始样本。

## 128 元素行归约与 softmax

```sh
python3 experiments/sm120_schedule/compare_llvm.py --suite rows --verify-only
python3 experiments/sm120_schedule/compare_llvm.py --suite rows --replicas \
    --pairs 17 --batch 12 --seed 317 --json /tmp/rows.json
python3 experiments/sm120_schedule/summarize.py /tmp/rows.json
```

[LLVM 例程](../../llvm-sass/examples/softmax128.ll)、
[两项单独归约](rows.py) 与 [CUDA 参考](rows.cu) 每个 warp 处理一行。
每个线程一次载入相邻 4 个 FP32 元素，按相邻配对树归约，再做五次
`SHFL.BFLY`，异或距离依次为 1、2、4、8、16。
`rowmax128` 与 `rowsum128` 每线程回写一个相同的行结果。
`softmax128` 减去行最大值，求近似指数，按行求和并乘近似倒数，
回写全部 128 个概率。CUDA 对照单独启用 `--ftz=true`。

小网格数据包括正负有限值、极端量级、相等和交替的输入。
CPU 对行最大值和逐级舍入的行求和做逐位检查。对 softmax，CPU 用双精度
和独立的数学库计算参考值，要求每个概率位于 [0, 1]，最大绝对误差和每行
概率和相对 1 的误差均小于 5 × 10⁻⁷。所有 GPU 版本还需与 CUDA 结果
逐位一致。计时输入的绝对值在 [2, 8) 内，符号和尾数随机。
每个网格使用 128 线程的 CTA，分别启动 64、2048、32768 个 CTA。

以下独立检查使用单 warp 的设备时间戳。每次迭代先求和或取最大值，
再读异或距离为 1、2、4、8、16 之一的另一个线程的值，距离循环变化。
初始输入包含线程号，CPU 用相同的配对关系逐级核对 32 个结果。
直接 LLVM 生成的 W5 映像重新组装后必须逐字节相同。第二份映像只将
两个时间戳之间每条紧邻 `SHFL.BFLY` 的算术生产者改为 W8。
每个 SHFL 单独检查无等待位，结果使用者仍按原调度等待。
[RTX 5090 实测](rows-results.md) 给出两次独立测量的表格及配对样本。

```sh
python3 experiments/sm120_schedule/check_math_clocks.py --family exchange \
    --lengths 1 5 20 --json /tmp/exchange-clocks.json.gz
python3 experiments/sm120_schedule/check_math_clocks.py --summarize /tmp/exchange-clocks.json.gz
```

## 多网格检查相邻依赖

```sh
python3 experiments/sm120_schedule/check_pairs.py --family core \
    --grids 1 1024 1536 --json /tmp/core-grid.json
python3 experiments/sm120_schedule/check_pairs.py --family math \
    --grids 1 1024 1536 --json /tmp/math-grid.json
python3 experiments/sm120_schedule/check_pairs.py --family folded \
    --grids 1 1024 1536 --json /tmp/folded-grid.json
python3 experiments/sm120_schedule/check_pairs.py --family exchange \
    --grids 1 1024 1536 --json /tmp/exchange-grid.json
python3 tests/asm_construct/test_math_gap_profile.py --gpu
```

[check_pairs.py](check_pairs.py) 把待检验的生产者与使用者放到物理寄存器
确定的相邻位置。输出地址、访存描述符和控制流不依赖任何被测数据。
每个 CTA 的输入相同，输出区域独立。参考映像把每个被测生产者置为 W8，
其余控制码和指令完全一致。实际调度、强制组末 0 和强制组末 1 三组分别与
参考结果逐位比较。验证时另将各个被测生产者改为 NOP，要求每组输出至少
发生一次变化。每份映像和 profile 的 SHA256 及各个网格的错误数记录在 JSON。
`--static-only` 只做构建、调度验证和逐字核对。

[RTX 5090 原始结果](pair-grid-5090.json.gz) 含 `core` 与 `math` 两份报告。
2026-12-28 测试使用数据寄存器起点 R8、R40、0 至 7 条前缀 NOP 以及每 CTA
128 线程。`core` 覆盖 31 组已有规则，`math` 覆盖 10 组新的相邻 W5 规则及
6 组表值对照。三种组末策略、三种网格合计比较 739,534,848 个线程输出，
全部通过。这些输出重复使用相同输入。大网格用于检查同一物理序列在不同
并发度下的表现。

[负号折叠后的检查](pair-folded-5090.json.gz) 另外覆盖七组 `FFMA`
第一源操作数取负的相邻间隙。前四组涉及浮点运算结果直接参与乘加，
取 W4。其余三组把乘加结果送入位运算或浮点比较，取 W5。
采用相同的寄存器、位置、网格与组末策略，比较的 110,143,488 个线程输出
全部通过。检查这些形式没有更改间隙规则。

[浮点归约检查](pair-exchange-5090.json.gz) 将 `FADD.FTZ` 或
`FMNMX.FTZ`（`!PT`）的结果送入全宽 `SHFL.BFLY`。遍历 0 至 31 的所有
异或距离，三种组末策略、8 个位置、两组寄存器和三种网格下 W5 与 W8
的 1,007,026,176 个线程输出相同。另用
[串联归约测试](../../tests/asm_construct/test_kernel_gap_profile.py)
覆盖与输入重叠的目的寄存器和每个 CTA 32、96、128 线程的情形。控制规则只接受显式指定的
数据谓词取反，`PT`、`!P1`、不同舍入模式和不同的分段宽度均沿用表值。

`math` 另有一个专门收集错误的 `diagnostic_w4` 映像，将所有被测间隙设为
W4。比如 `IADD → FADD` 单 CTA 下未见错误，1024 与 1536 CTA 下分别
出现 10 和 45 个错误线程输出。`SEL → IADD` 同样由零错变成 546 和
741 个错误输出。错误数量会随运行条件变化。这两个间隙在
[math-pairs](../../assembler/latencies/sm120.math-pairs.json) 中均取 W5。
规则只匹配相邻、同一基本块、无执行谓词的特定形式。
`modifiers.predicate_not` 约束指定数据谓词的逻辑取反位，包括 `!PT`。

### 在同一份物理 LLVM 代码上比较算术间隙

```sh
python3 experiments/sm120_schedule/compare_llvm.py --suite math_pairs --verify-only
python3 experiments/sm120_schedule/compare_llvm.py --suite math_pairs --replicas \
    --pairs 17 --batch 12 --seed 317 --json /tmp/math-pairs.json
python3 experiments/sm120_schedule/summarize.py --relative-to llvm_prior /tmp/math-pairs.json
```

复用 `refine` 的四个负载。每个内核只生成一次物理指令，去除原控制码，
在相同的指令和寄存器上用三份基础 profile（`llvm_prior`）或额外加入
算术规则（`llvm_tuned`）重建。检查非控制码位、汇编往返和完整 cubin。
`--verify-only` 另在两个 1024 CTA 的网格检查常规量级和混合量级，
后者包含极大与极小有限数、负数除法和需要慢路径的样本。

### 通过内联 SASS 读取单个 warp 的时钟

```sh
python3 experiments/sm120_schedule/check_math_clocks.py --json /tmp/math-clocks.json.gz
python3 experiments/sm120_schedule/check_math_clocks.py --summarize /tmp/math-clocks.json.gz
```

[check_math_clocks.py](check_math_clocks.py) 在 LLVM 中将 1、8、16 级
`fdiv` 或 `llvm.sqrt.f32` 串行展开，用两条 `CS2R` 读取 64 位时钟。
开头的内联 `IADD` 会读取两个输入，末端用 `MOV` 消费结果。
同一物理序列用两套 RAW 规则重建。逐条核对只有两个时间戳之间的
W6 变为 W5，其他控制字段和指令均保持不变。
每个样本用单个 32 线程 CTA，核对 32 个时间戳相同，输出逐位等于 CPU 结果。
前缀使用 0 至 7 条 NOP 遍历不同取指位置。每个位置预热两轮之后，
按随机正反顺序测量 17 轮，汇总配对时钟比中位数。
分子在 [0.7, 1.3]、分母在 [0.985, 1.015]，让除法始终走普通输入路径。
此实验用于观察单链延迟，大网格吞吐量另看 `--suite math_pairs`。
[GB202 实测](math-results.md) 分别保存单链时钟和整核的配对结果。

## 双精度除法、平方根和纯乘加链

```sh
python3 experiments/sm120_schedule/compare_llvm.py --suite fp64 --verify-only
python3 experiments/sm120_schedule/compare_llvm.py --suite fp64 --replicas \
    --pairs 13 --batch 6 --seed 317 --json /tmp/double.json
python3 experiments/sm120_schedule/compare_llvm.py --suite fp64 --cases fma64x32 \
    --replicas --pairs 13 --batch 6 --seed 317 --json /tmp/dfma.json
```

[LLVM 输入](fp64.py) 和 [CUDA 对照](fp64.cu) 逐元素做单次或四次
双精度除法、平方根，以及 32 次连续的融合乘加。
带除法或平方根的对照保留完整 CUDA 入口、辅助函数和尾部填充。
单独指定 `--cases fma64x32` 时还会重建 CUDA 的控制码。
这两个实验的候选集合不同，应分别汇总。

小网格使用 CPU 双精度除法、`sqrt` 和 `libm.fma` 逐位核对。
另用 `--verify-only` 检查 128 个 CTA 的特殊输入，
覆盖所有 2047 个有限指数、除法的正负号和非负平方根输入。
有意排除多种 NaN 位型均有效的情况。计时输入均在 [0.5, 2) 内。
每个 CTA 含 128 个线程，依次启动 64、512、4096 个 CTA。

### 在同一次配对计时中比较不同的编译器版本

常规 LLVM 套件接受 `--save-tuned`。生成的 gzip JSON 只包含直接 LLVM
实现的显式 SASS、寄存器统计、输入及编译结果散列。可在另一版编译器中
用 `--prior-tuned` 带入旧映像作为 `llvm_prior`，同样参与输出验证。
只使用可信来源的快照。比较要求 LLVM 输入相同且旧 SASS 逐字节重建
原始 cubin。哈希核对用于发现误差，无法证明来源可信。

```sh
python3 experiments/sm120_schedule/compare_llvm.py --suite fp64 --static-only \
    --save-tuned /tmp/double-snapshot.json.gz
python3 experiments/sm120_schedule/compare_llvm.py --suite fp64 --replicas \
    --prior-tuned experiments/sm120_schedule/fp64-77f2caba.json.gz \
    --pairs 13 --batch 6 --seed 317 --json /tmp/compare-double.json
python3 experiments/sm120_schedule/summarize.py --relative-to llvm_prior /tmp/compare-double.json
```

[旧版快照](fp64-77f2caba.json.gz) 由提交 `77f2caba` 的后端和本套件生成，
采用固定 53 次迭代的整数回退路径。其五个 cubin 均已在 RTX 5090 上
完成独立 CPU 和 CUDA 验证。
[最初两版的比较](fp64-results.md) 额外测量了纯 DFMA 链。
在[后续对照](fp64-residual-results.md) 中使用 `--prior-tuned`
加载 [707d8b14 的快照](fp64-707d8b14.json.gz)，直接衡量减少 DP 运算的效果。
12 个除法与平方根形状中，新 LLVM 调优版与 CUDA 的时间比几何均值为 0.941，
与 `707d8b14` 的比值为 0.589。

## 同地址原子操作的并发度

[RTX 5090 的 18 个网格和争用组合](ticket-results.md) 分别测量额外等待的代价。
1024 个 CTA、每组 32 个线程共用一个地址时，逐条等待比相同 stall 下
不等待少用 37.5% 的时间。每个线程独享地址、64 个 CTA 时则多用 35.9%。

```sh
python3 experiments/sm120_schedule/check_ticket_waits.py --verify-only
python3 experiments/sm120_schedule/check_ticket_waits.py --pairs 13 --batch 6 \
    --seed 317 --json /tmp/ticket-waits.json --dump-dir /tmp/tickets
python3 experiments/sm120_schedule/summarize.py /tmp/ticket-waits.json \
    --relative-to spaced --focus serial
```

[单独探针](check_ticket_waits.py) 中每组 1、2、4、8、16 或 32 个线程
共享一个全局计数器。组大小作为运行时参数传入，同一个版本在不同争用
程度下的代码完全相同。[LLVM 输入](ticket_overlap.ll) 与
[CUDA 参考](ticket_overlap.cu) 中每线程连续执行四次原子加一。
每组的返回值应为从 0 至 `4 × 组大小 − 1` 的一个排列。
全 warp 归约后，每个线程都写出这 32 个线程取得的所有旧值之和。
每组再由一名线程把计数器复原。

| 映像 | 与原始 LLVM tuned 相比 |
| --- | --- |
| llvm_tuned | 编译器直接生成 |
| spaced | 前三条 ATOMG 的 stall 至少为 2，使下一条指令可等待结果 |
| paired | 在 spaced 上让第三条 ATOMG 等待第二条写屏障 |
| serial | 在 spaced 上让后面三条 ATOMG 各等待前一条写屏障 |

所有变体均通过完整时序验证。逐字检查仅允许前三条 stall 和后三条
等待位变化。计时期间所有组使用同一个全局计数器缓冲区，检查输入复原、
逐线程输出和两侧保护区。等待策略只在该实验中启用。
共用地址的程度、活跃 warp 数和其他资源压力都可能改变结果。

## 边界

固定物理代码的实验单独衡量控制码差异。静态循环统计中的 `stalls` 是
stall 字段之和，`req` 是等待位数之和，实际执行时间还受依赖完成、发射、
驻留和缓存影响。固定物理序列基准覆盖八种工作负载，绝对耗时受频率和并行任务影响。
测试只断言正确性，性能比值供分析使用。更换工具链后如指令结构发生变化，
往返、保护或执行映像检查会报错，需要先核对新反汇编。
