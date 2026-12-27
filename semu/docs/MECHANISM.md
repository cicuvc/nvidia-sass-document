# SM90、SM100、SM120 机制模式

机制模式用离散事件调度 warp，跟踪指令发射、源寄存器释放、旁路可读、结果写回和异步传输完成。
时间单位为模拟 SM 时钟。结果适合定位缺失等待和构造调度反例。真实内存延迟、取指和物理
寄存器冲突还会改变执行顺序，因此不能从这些时钟数直接推导真机吞吐或安全的最短填充。

参见[取指、跳转目标与指令缓存](INSTRUCTION_FETCH.md)，了解三种架构的共享范围、
`CCTL.I.IVALL` 失效行为和可选的 `--icache-miss-cycles`。

```sh
semu run --mechanism --hazards=report --issue-trace --summary kernel.cubin kernel 1 128
semu run --mechanism --hazards=trap --shared-size=8192 kernel.cubin kernel 1 128
semu run --mechanism --hazards=stale --sm-count=2 kernel.cubin kernel 4 128
```

参数、全局内存窗口和 cluster 形状沿用 `run` 的 `--param-hex`、`--global-file` 和
`--cluster`。目标架构取自 cubin。默认启用数据竞争检测。

| 策略 | 发现未满足的依赖时 |
| --- | --- |
| `report`，默认 | 记录风险。寄存器和内存仍使用按指令顺序计算的值 |
| `trap` | 对触发的指令返回 `kIllegalState`，附 PC、执行掩码、寄存器和就绪时刻 |
| `stale` | 按完成顺序写回寄存器和异步复制到共享内存的字节。过早读取可以取得旧值，较早发射的慢操作可以覆盖较新的结果 |

三种策略都按模拟时钟推进异步 mbarrier。因此提前轮询可能失败，即使 `report` 中数据已经写入。
`stale` 给出一种可复现的错误执行。它不会生成启动残留的随机比特，也不会保证触发硬件上的每种故障。
异步传输与屏障约束详见 [ASYNC.md](ASYNC.md)。

## 如何读报告

`mechanism.hazards` 的 `source_pc` 是先前操作，`pc` 是后续操作，`mask` 表示受影响的线程。
`file` 和 `index` 标识寄存器、计分板或共享内存首个重叠字节。RAW 表示源尚不可读。
WAR 和 WAW 分别比较新结果的预计写回时刻与先前的源释放、目的写回时刻。
`cycle` 是后续指令发射时刻，`ready` 是先前依赖满足时刻。
计分板字段为 7 表示无声明。非法编号及容量溢出另计。

加 `--issue-trace` 后，`issues` 逐项给出 SM、子核心、CTA、warp、PC、执行掩码、发射时刻、
`read_release` 和 `completion`。旁路可读时刻取决于消费者，可能早于 `completion`。
`scoreboard_wait` 与 `pipe_wait` 仅计入当前选择时额外等待的时钟，已被其他 warp 覆盖的周期
不会重复计费。`cycles` 是此次运行所建模事件的最晚完成时刻。`missed_waits` 计入过早采样的
普通 req 和 SM90 SR BGMMA 错过的 ARRIVE。详细风险默认至多保留 1024 条，
发射记录默认至多 65536 条，计数器继续累加。
CLI 的 `races` 和 C++ 的 `race_reports` 依据向量时钟分析内存访问。调度恰好串行、数值恰好正确都不能建立同步边。

SM100 和 SM120 另有 [CTA 命名屏障的发射等待](NAMED_BARRIERS.md)。`barrier_wait` 记录该 warp
从本地发射间隔结束且等待生效起，到屏障释放响应的模拟时钟数，归在被挡住的后继 PC 上。
`barrier_wait_cycles` 累加各 warp 的等待，可与其他 warp 的执行重叠。因而不能把这个计数
与 `cycles` 相加。尚未释放就发生死锁时，后继指令没有发射记录。

### SM90 SR BGMMA 提前读取 B

[H100 和 H200 的对照](../../notes/sm90/data/bgmma_sr/README.md)表明，
`WARPGROUP.ARRIVE` 到紧邻的 SR BGMMA 需要 6 拍。若调度字只留 5 拍，
该组首个 warp 可能在其他 warp 写完寄存器 B 前读取它们。手写内核可将
`WARPGROUP.ARRIVE;[7:7:{3}:5:1]` 改成 `WARPGROUP.ARRIVE;[7:7:{3}:6:1]`。
保留 `{3}` 对本 warp 载入结果的等待，以及计算后的组等待。

机制模式允许短 ARRIVE 与紧邻的无条件 SR BGMMA 重叠，仍在同一 BGMMA PC
收齐四个完整 warp 才计算。以组首 warp 实际发射的时间判定 6 拍间隔，
计入其他计分板等待和发射延迟。每次过早读取报告一条 `RAW GMMA_SCOREBOARD`，
`index` 是 CTA 内的 warpgroup 编号。即使所有输入碰巧已经就绪，`report`
也会标出依赖风险，`trap` 在执行前停止。`stale` 用当时其他 warp 可见的 B
计算，保留各 warp 随后的寄存器写入。该采样点可复现对照，物理读端口的
逐拍行为仍未知。其他 GMMA 形式保留原有的栅栏等待。

使用 `--ldg-delay=CTA,WARP,CYCLES` 可在同一 cubin 上确定性地改变进度差。
三个参数用十进制，CTA 是网格线性编号，warp 在 CTA 内从 0 开始。
同一个 warp 只指定一次，其他 warp 可以重复传参。C++ 使用
`MechanismOptions::ldg_delays`。每次符合条件的 LDG 在正常返回上增加指定的
SM 时钟数，同时推迟结果写回和 wr 释放。地址采样及读计分板释放时刻不变。
默认不加延迟。例如 `--mechanism --hazards=stale --ldg-delay=0,2,5`
能在原始 `functional/sr64w8_key16` 中复现 warp 2 最后一个 B 字仍为原始 key
的读回。拟合出的延迟只用于重放，未测量该次硬件启动的访存延迟。

### 强访问与栅栏

依据 [PTX ISA §8.7–8.9](https://docs.nvidia.com/cuda/parallel-thread-execution/index.html#memory-consistency-model)
与[仓库中的编译器映射](../../notes/sm90/arch/ptx_memory_model_to_sass.md)，
`SEM=STRONG` 表示有作用域的强访问，单独出现时没有 acquire 或 release 效果。
同一代理内，两个强访问只有在覆盖相同字节且双方的作用域互相包含时才免于竞态。
部分重叠、普通弱读和作用域外的冲突仍会报告。

- 执行 `MEMBAR` 的每个线程保存当前时钟。后续强写可在相应作用域发布这份快照。
  栅栏与写标志之间对其他地址的写入不会随这份快照发布。
- 强读记录该地址最后一次匹配写入的发布者。相容的原子读改写可以转发原发布者，
  普通覆盖或部分覆盖会截断旧的观察链。归约操作不能作为 acquire 读。
- 读后执行 `MEMBAR` 可以接收已观察到的发布。对 `.STRONG.SM` 读，本地同步在
  等到该读完整响应时生效。普通 req 在发射时检查，即使指令本身被谓词屏蔽。
  `DEPBAR` 的完整等待也有同样作用。跨 SM 通信还需相应的栅栏，或等待匹配
  计分板的 `CCTL.IVALL`。指令缓存失效和 `FENCE.VIEW` 不充当通用数据栅栏。

[本地标志的编译映射](../../notes/sm90/arch/memory_order_cta.md) 有两个需要注意的地方。
首先，`ld.acquire.cta` 常用后续的 `NOP` 等待读响应。在三代架构的轮询测试中，
`ld.relaxed.cta` 后的 `ISETP` 也可以带相同的 req。两者都能让等待之后才发射的
访问看到本地发布，等待之前已经发射的访问仍可能冲突。
其次，共享内存标志编译为普通 `STS` 和 `LDS`。模型在同一 CTA 内将
`MEMBAR` 后的标量写入与自然对齐、完整覆盖相同地址的读取配对。
缺少发布栅栏、部分覆盖和两个线程写同一标志的冲突仍然报告。
SASS 无法区分具有相同机器码的 PTX 意图，尤其是栅栏之后无关的共享写入。

写入相同的值不能证明存在同步。Gluon 的 warp 分工代码会让多个线程向同一共享地址
写入相同的角色编号，然后再同步。后续读取可以安全地看到该值，但先前的并发写仍是 WAW。
[离线对照](../tests/memory_order.py)中，128 个线程写入同一字产生 127 组写冲突，
改成只有线程 0 写入后降为零。两种情况下，所有线程都读到相同的字。

Triton 3.7.1 的 `test_reduce[1-min-float32-shape61-1-False]` 也会出现这类写入。
SM90 上四个 warp 在蝶形归约后执行同一条 `STS [R4], R9`，写入地址只区分
线程号的第 5 位。128 个线程共写两个字，模型记录 126 个冲突，随后的
`BAR.SYNC.DEFER_BLOCKING` 发生在这些写入之后。

[SM90 采集清单](H800.md)也排除了 `triton/histogram`。该版本在偏移
`0x980` 处用 `STS [R5], RZ` 从多个 warp 初始化同一个槽，第一次 BAR 在
`0x9b0`。共享原子加一的设备对照采用[独立的 CUDA 初始化](../tools/h800/operators.py)，
让不同线程分别设置槽的初值，再同步后开始累加。

对于同时含有强访问和 `MEMBAR` 或 `CCTL` 的跨 CTA 程序，开启竞态检查时由同一个
调度器交错执行所有 CTA，保留真实的读写先后关系。[离线消息传递测试](../tests/memory_order.py)
让 CTA 1 先发布数据、CTA 0 轮询，覆盖普通标志、原子标志和缺少栅栏的反例。
该模型检查模拟执行中实际观察到的顺序。它不枚举弱内存的全部允许结果。
手排 SASS 若分开发射宽作用域等待和缓存失效，可能无法识别完整 acquire 序列。

### 异步组与 warp 内的可见性

每次动态执行 `LDGDEPBAR` 都向本 warp 的相应计分板加入一个标记，包括空提交。
标记记录在它之前发出的各 lane 的 `LDGSTS`。整 warp 一起发射 `DEPBAR.LE`
或通过 req 等到该标记时，所有仍在执行的 lane 都能看到这批复制。更年轻的组、
其他 warp 和普通存储的时钟保持独立。发散路径的等待仅保留各发起者自身的完成信息。

当提交指令只停顿 1 拍且不让出调度时，紧随其后的普通 req 可能漏采最新标记。
发射时若它仍未完成，模型只保留最近一组，正常发布已等到的旧组。同样，漏采的
强读不能通过这次等待获取发布者的时钟。若等待另一块计分板已经覆盖了漏采窗口，
发射时则按实际已完成的状态处理。显式 `DEPBAR.LE` 仍按自身阈值判断。

这里模拟的是 SASS 层的 warp 队列。依据包括 [GB202 跨半 warp 绑定与不同计分板的
实验](../../notes/sm120/instr/ldgdepbar.md) 和三代 ptxas 的完整 warp 排程，
后者常在 `DEPBAR.LE` 后省去显式 `WARPSYNC`。
[SM90 的功能对照](H800.md)中，`async/copy-groups` 的 PTX 在每次等待后请求
`bar.warp.sync`，ptxas 12.9 生成两次 LDGSTS 和 LDGDEPBAR、阈值 1 和 0 的
DEPBAR.LE，省去了 WARPSYNC。每个 lane 都读到了 lane 号异或 16 的两个值。
这里只检查按序等待后的数据，未观察提早读取的可见性。SM100 仍按编译序列推断。
PTX 源码仍应明确同步不同线程间的通信。

SM120 的多播 TMA 辅助函数由 `CALL.ABS.NOINC` 直接或间接进入。寄存器时序沿用原
CALL，数据和 mbarrier 另行排队。每次 `external_gprs` 注册一个 helper 的活跃
lane，首个数据片段或完成通知才申请一次 TMA 服务。同次多播的各目标共用完成时间，不同
lane 发出的独立复制依次占用发射槽。时钟估计沿用原生 TMA 命令的 8 拍发射间隔、
350 拍延迟。调用目标内部的逐条开销还没有实测。

对于共享 mbarrier，ptxas 13.1.115 在三代上将同一轮询样例的
`mbarrier.arrive.{release,relaxed}.cta` 与 `mbarrier.try_wait.parity.{acquire,relaxed}.cta`
四种组合分别编译为目标架构内完全相同的 SASS。模型按实际发出的 `SYNCS` 处理，
在等待成功时获取该阶段发布的时钟，无法反推出源码的内存序声明。

显式 `WARPSYNC` 在成员全部到达后合并其时钟，同一 PC 的不相交掩码互不影响。
`BSSY`、`BSYNC` 和普通 `NOP` 不会合并时钟。成员掩码由 `SEL` 产生时，
三代 ptxas 均可在第 4 拍把结果交给 `MATCH.ANY`。

### 集群屏障和共享内存的异步代理

[PTX 集群屏障](https://docs.nvidia.com/cuda/parallel-thread-execution/index.html#parallel-synchronization-and-communication-instructions-barrier-cluster)
的 relaxed 到达只负责会合。标准 release 到达含 `CGAERRBAR`，在集群等待完成后
才能看到其他 CTA 发布的普通访存。若使用
[受限的代理栅栏](https://docs.nvidia.com/cuda/parallel-thread-execution/index.html#parallel-synchronization-and-communication-instructions-membar)，
发生在本地 CTA 的普通共享内存读写也能单独发布给集群内的 TMA 和批量异步拷贝。
此路径不影响普通远端读写、全局内存或异步操作本身的完成条件。

[离线双 CTA 多播测试](../tests/memory_order.py) 对照四种 release 和 acquire 组合。
SM90a 和 SM100a 上，ptxas 13.1.115 将受限 release 编译为
`MEMBAR.ALL.CTA` 加 `FENCE.VIEW.ASYNC.S`。有无对应 acquire 的集群等待机器码相同，
模型按等待成功后可用处理，无法据此验证上层 PTX 的 acquire 声明。只有初始化
mbarrier 时也可能出现单独的 `FENCE.VIEW.ASYNC.S`，该指令不发布普通共享数据。
因此 Gluon 的 16 CTA 多播样例若仅执行 `fence.mbarrier_init.release.cluster` 和
relaxed 到达，随即复用其他 CTA 的共享临时区，仍会报告原有读写与多播写入的冲突。
这表明缺少已知的跨 CTA 发布路径，硬件是否出现数据差异取决于实际调度。

### 协作网格同步

启用 `--cooperative` 时，CUDA `grid.sync()` 的每个 CTA 先在本地同步，
再由选出的线程对启动私有计数器执行一次 `ATOM.E.ADD.STRONG.GPU`。
重放器保留这些事件的实际顺序，记录原子操作返回的旧阶段和每个 CTA 已发布的向量时钟。
只有全部 CTA 都已到达且 `LD.E.STRONG.GPU` 观察到计数器最高位翻转时，
等待线程才取得这一阶段的时钟。后续 CTA 屏障把它传给同一 CTA 的其他线程。
早到者可在慢线程读取上一阶段时进入下一阶段，两个阶段的时钟相互独立。

该处理限于合作启动的私有 32 位计数器（屏障基址加 4）及上述指令序列。
用户缓冲区沿用普通竞态检查。[双阶段回归](../tests/cooperative.py) 还检查一个
没有同步的同值写冲突，即使开启合作启动也必须报告。

## 调度和依赖

1. [调度器](../src/interpreter/common/scheduler.cpp) 对可运行线程组调用 `ready_cycle`，
   选最早能发射的组。并列时默认轮转，同一子核心内还会考虑下述让出与连续发射偏好。
   每 SM 的四个子核心按线性 warp 编号取模分配。
   [发射与服务模型](../src/exec/mechanism_schedule.cpp) 根据本地端口、有限在途请求、
   SM 共享服务和 warp 自身控制字确定候选时刻。
2. [机制模型](../src/exec/mechanism.cpp) 在 `begin` 退休到期结果并为守卫谓词选择旁路。
   计算执行掩码后，`issue` 处理指令的显式输入和输出。即使守卫为假仍然读取守卫本身。
   [寄存器模型](../src/exec/mechanism_registers.cpp) 按 lane 跟踪 R 和 P，UR 和 UP
   在整个 warp 内共享。RZ、URZ、PT、UPT 不占物理位置。
   [解码计划](../src/exec/mechanism_decode.cpp) 读取 ISA 的宽度表达式，覆盖寄存器组、
   描述符、PR 掩码和 `R[URn]` 的动态索引。
3. 执行器只执行一次指令。`finish` 保存未来的结果和在途读取，恢复临时旁路。
   HGMMA 等四 warp 汇合时才写出所有累加器，前三个到达的 warp 保留转发源直到第四个完成计算。
   `drain` 在返回运行结果前退休所有已发射的写回。
4. 六个普通计分板按 warp 持有多个未完成请求。rd 在读完源后释放，wr 在结果完成后释放。
   req 等待指定板的所有已采样请求。DEPBAR 的列表、计数阈值和 UR 阈值分别处理，同板请求
   允许乱序完成。LDGDEPBAR 和 DEPBAR 对全屏蔽的已发射组仍有效。
   [Hopper 的 GMMA](../../notes/sm90/arch/wgmma.md) 使用单独的累加器栅栏和组计数，
   普通 DEPBAR 不会排空 GMMA 组。
5. 同一 warp 的普通 LDS、LDSM 和 SHFL 在 `$VQ_AGU` 上按序返回。
   例如 Triton `test_scan2d` 在 SM90 和 SM100 的部分归约中发射无写计分板的
   LDS.128，再用 SHFL.UP 声明 SB0。等 SB0 就可以读取前面的 LDS 结果。
   打乱返回次序会让较新的 SHFL 结果被较早的 LDS 覆写。这个模型依据
   [SHFL](../../notes/sm90/instr/shfl.md)、[LDS](../../notes/sm90/instr/lds.md)
   的队列属性和编译器排程，不保证普通共享写入对异步代理的可见性。
   [LDG](../../notes/sm90/instr/ldg.md) 的 `$VQ_AGU_UNORDERED_WR` 返回不参与该顺序。
6. GB202 的共享访问和 SHFL 即使执行掩码为零，也会为已发射的指令保留计分板标记，
   并分别继承同一 warp 上较早的读释放与写完成时间。零掩码不会引起实际读写。
   5090 的 `probe_shared_queue.py` 分支对照中，全假谓词的后发指令仍能用 WR
   保护早先的结果，589824 行全部正确。分支绕过这条指令后，等待同一板的全部
   589824 行出错。该规则不跨 warp，其他架构暂缺同样的全假对照。
   这也解释了 Triton `test_scan2d[cummax-int32]` 中带谓词的 LDS.64 保护更早的
   无条件 LDS。

### SM90 和 SM100 的固定流水线

[H100 计数屏障实验](../../notes/sm90/arch/h100_fixed_admission_depth.md) 与
[B200 独立测量](../../notes/sm100/arch/b200_fixed_admission_depth.md) 都显示出每个
子核心约 12 个在途请求的慢速服务域。每域每两拍处理一条 warp 指令，独立域可以
并行工作。模型按域分配名额，积压时推迟发射。名额数是由吞吐曲线推断的近似，
不限定实际 FIFO 的物理结构。

| 服务域 | SM90 | SM100 |
| --- | --- | --- |
| ALU | IADD3、LOP3、MOV、ISETP 共用 | 同 SM90。未拆成 GB202 的独立轻重服务 |
| FMA Heavy | IMAD、普通 HFMA2 等 | IMAD、普通 HFMA2 和 FFMA2 等 |
| 标量 FMA Lite | FFMA、FADD、FMUL 每拍一条 | 同 SM90 |
| 子核心 FP64 | DADD、DFMA 和 HFMA2.MMA | 固定 FP64 运算 |

普通 HFMA2 和 SM100 上的 FFMA2 共享 Heavy 的在途名额，同时阻止标量 FMA 插入。
同一 warp 再发一条这样的打包运算至少隔两拍，空出的一拍允许其他 warp 发射，
或让本 warp 发射独立的 ALU 操作。谓词为假的请求仍占名额。最后一条打包运算
完成服务后，转到标量 FMA 多用一拍，反向切换没有额外开销。B200 的测量直接
支持这个方向，H100 根据交替流总耗时采用相同估计。普通 IMAD 与标量 FMA 仍能
独立推进。B200 在同子核心发生 warp 切换时还会失去上一个 warp 的寄存器重用命中。

共享服务不等于共享旁路。[H100 的输入与结果可见性](../../notes/sm90/arch/h100_fixed_pipeline.md)
将普通 HFMA2、IMAD 分在不同转发组。HFMA2.MMA 单独使用本地 FP64 服务。
它在两种间隔探针上的结果都与 DADD 一致，输入和结果可用间隔暂用 FP64 的 6 拍
与 8 拍估计。Triton `test_scan2d[roll-bfloat16]` 在 HFMA2.MMA.BF16_V2 后 7 拍
就用 STS.128 保存结果。[内存序测试](../tests/memory_order.py) 中的 `fences` 也在
HFMA2.MMA 产生常量后 7 拍就发射 STG。模型据此对 32 至 128 位 STS、STG
的数据输入使用 7 拍，存储地址仍取 8 拍。
[CUDA 数组样例](../tests/nvcc_arrays.py) 使用同样的常量生成形式，在 7 拍后
作为 TEX 或 SULD 坐标，连续 SURED 的坐标输入还出现 6 拍间隔。这里将 6 拍
作为 SURED 的坐标估计值，尚未分离相邻 SURED 排队的影响。数据输入不采用
这个估计。这不改变指令的半精度计算方式。

PyTorch 2.13/cu130 的 Hopper softmax 和 masked softmax 用 HFMA2.MMA 生成
`RET.REL` 目标地址的高字。相邻排程序列的累计停顿最短为 6 拍，也存在完全不等
计分板的 6 拍序列。模型仅对相对返回的高字采用该间隔，低字及绝对返回仍取 8 拍。
同一套 PyTorch 的 layer norm 在 ULDC 读取计数 2 拍后用 `I2FP.F32.S32` 转为浮点数，
所以 `i2fp__RUR` 采用和 IADD3 相同的 2 拍间隔。两项来自编译器排程，尚未实测
更短间隔在真机上能否得到正确结果。

H100 的 `CS2R SR_CLOCKLO` 经过整数服务域。若前面已有整数队列，模型等到该端口
空闲时再采样，B200 沿用该规则。标量 IMAD 队列不会单独推迟这个读数。
[单 warp 探针](../../tests/asm_construct/probe_sm90_packed_clamp.py) 交替发射 HFMA2
和 FFMA 时，模型和实测的稳态斜率都约为每条两拍。将 FFMA 换成 IADD3 时斜率约为
一拍。短序列的端点仍可能相差一拍。双 warp 测试中，CTA 屏障以及分支到达时间的
误差还会改变观察到的起始延迟和饱和位置。

### SM90 和 SM100 的 CBU 状态读取

[H800](../../notes/sm90/arch/h800_mio_queue_topology.md) 和
[B200](../../notes/sm100/arch/b200_mio_admission_depth.md) 都测过 W1EG 的
`BMOV.32 Rd, MACTIVE`。单个 warp 最初每两拍发射一条，连续读取后降到每四拍
一条。不同 warp 可以重叠，但一个 SM 总共每拍只处理一次状态读取。GB202 从第一条
起就按四拍间隔处理同一 warp 的相邻读取。

| 同时读取的 warp | 每 warp 保持两拍间隔的条数，实测和模型一致 | 每轮稳态拍数 |
| --- | ---: | ---: |
| 1 | 12 | 4 |
| 2，分属不同子核心 | 10 | 4 |
| 4，分属不同子核心 | 8 | 4 |
| 8，每子核心两个 | 3 | 8 |

模型给每个子核心六个本地名额。开始服务两拍后归还一个名额，多个子核心重叠时
额外等待一轮仲裁，每个参与的子核心占一拍。这是拟合突发窗口的近似，无法由测量
唯一确定硬件 FIFO 的深度或仲裁规则。使用
[`mechanism_mio_probe.py`](../tools/mechanism_mio_probe.py) 的 `--mode cbu`
以及 `--actors one`、`diff2`、`diff4` 或 `all8` 可以复核。B200 单 warp
发射 12、13 条时，模型与测量均为 29、33 拍。四个 warp 各发射 8 条时模型 21 拍，
实测 22 拍。八个 warp 各发射 4 条时模型 21 拍，实测 22 拍。其他读入 GPR 的状态槽
沿用相同估计，写状态形式暂缺同等测量。

### SM90 和 SM120 的混合访存反压

[H800 和 H20](../../notes/sm90/arch/h800_mio_queue_topology.md) 及
[RTX 5090](../../notes/sm120/mio_lsu_xu_topology.md) 有一个共同现象。在一次 32 路
bank 冲突的 LDS 后插入 M 条零源 SHFL，再继续发射高冲突 LDS，首次受阻的 LDS 恰好
提早 M 条。跨子核心实验也观测到分散 LDG 与高冲突 LDS 之间的相互影响。因此，这两个
目标在每个 SM 上让 LDS、LDG 和 SHFL 共同占用下游名额。各子核心的本地名额独立。
一个指令请求占一个名额，无论数据阶段要经过多少次 bank 访问。

| 发射流 | H800 和 H20 实测 | RTX 5090 实测 | CPU 复算 |
|---|---|---|---|
| 单 warp 的 32 路 LDS 首次受阻 | 第 31 条 | 第 18 条 | 31、18 |
| 插入 4 条 SHFL 后首次受阻的 LDS | 第 27 条 | 第 14 条 | 27、14 |
| 插入 8 条 SHFL 后首次受阻的 LDS | 第 23 条 | 第 10 条 | 23、10 |
| 单 warp 高冲突 LDS 稳态代价 | 每条 64 拍 | 每条 64 拍 | 各 64 拍 |
| 四个子核心各发一条高冲突 LDS | 每轮 128 拍 | 每轮 128 拍 | 各 128 拍 |

模型让每个子核心按序使用两个虚拟服务槽之一，以近似单流每两拍一次、多流合计每拍
一次的 bank 服务速率。多个子核心错开发射时，若 LDS 已在入口排队，各子核心
仍可用各自的本地名额接收 LDS，名额在下游接收后归还。这样可以避免第一个出现
积压的子核心独占后续请求。多流仲裁权重仍是近似。
这套估计不确定硬件中 FIFO 的物理位置或数量。当前覆盖 32 位 LDG、LDS、SHFL
和自然对齐的 LDS.64 与 LDS.128。

* SM90 取共享数据路径 29 个等待名额，分散全局读取取 27 个，SM120 取 16 个。
  加上已开始服务的请求后，出现上表中的首次受阻位置。全局路径按不同行数估算
  服务开销，首个名额的在途时间暂取每个额外的 128 字节行 4 拍，拟合 H800 第 36 条
  32 行 LDG 首次受阻的现象。SM120 沿用该估计。各缓存层的命中和仲裁仍会改变结果。
* RTX 5090 的冲突 LDS 首次归还取 25 拍，用于拟合冲突度为 2、4、8 时第 21、19、
  18 条首次受阻的观测。Hopper 暂用 B200 的 21 拍。多子核心的首次阻塞可能相差
  一次发射。详情可用下面的 MIO 探针复算。
* [GB202 的宽 LDS](../../notes/sm90/arch/shared_bank_conflicts.md) 分半 warp 或四分之一
  warp 统计 bank 访问。满 warp 的广播、相邻连续分组和 XOR 2 配对符合跨组合并条件时，
  64 位加载可以只用一次，128 位加载仍需两次。未识别的路由图样按各组分别服务。
  顺序和双倍步进的 LDS.128 分别需要 4 和 8 次，单流稳态代价分别为 8 和 16 拍。
* GB202 的 MUFU、窄 F2F、F2I 和 I2F 共用 XU 的两个本地名额。第 9 拍首次归还，
  后续每 8 拍归还一个。MUFU 的 GPR 源在获准进入时收集，排队等待 XU 服务不会
  进一步延长它的 WAR 窗口。这对应先发 0 到 6 条零源 MUFU 再紧邻覆写源寄存器的控制。

### SM100 加载反压

[B200 准入实验](../../notes/sm100/arch/b200_mio_admission_depth.md)观察到每个子核心
约 8 个本地 LSU 名额，MIOC 下游每个 SM 约 28 至 30 个名额。两者描述发射到数据服务
之间的积压量，实验没有测出每个 warp 可同时等待多少次访存返回。

[下游模型](../src/exec/mechanism_lsu.hpp) 针对 SM100 的 32 至 128 位 LDS 和 32 位 LDG
使用实际有效 lane 的地址。同一个 SM 上各子核心共享服务进度，其他 SM 不受影响。两种请求各自排队，
尚无充分证据判断是否共用一个物理 FIFO。名额在开始服务时归还，数据随后才写回寄存器。

* LDS 取 28 个下游名额。同字读取广播，按 32 个 bank 分别统计不同字，取最大冲突度。
  无冲突服务用 1 拍，其他暂取冲突度的两倍。32 路冲突的实验在第 30 条由前端间隔
  转入反压，耗时 92 拍。减去时间戳开销 5 拍、末条间隔 2 拍和 64 拍服务后，模型用
  剩余 21 拍拟合首次归还时间。这是对整段时序的估计，尚未测出各级流水的实际延迟。
* LDG 取 30 个下游名额，首次归还参考双寄存器地址收集的 4 拍间隔。服务时长取不同
  128 字节行数。连续读取一个对齐行只占 1 拍，32 个 lane 分散到 32 行时占 32 拍。
  哪些请求会命中缓存仍未建模。
* 下游排队与服务增加的时间会推迟写计分板释放。显式覆盖 `result_latency` 可独立
  指定加载完成时间。显式改变 `issue_interval` 会停用此下游估计。宽全局加载、原子、
  存储和通用地址加载继续使用各自原有的端口和时序。

[B200 共享数据吞吐实验](../../notes/sm100/arch/b200_lsu_exchange_topology.md) 与
H800、H20 的测量一致。连续地址的 LDS.128 在满 warp 下要分 4 组处理，每组 128 字节。
单流约每两拍服务一组，来自多个子核心的请求合计约每拍一组。模型使用上节的两个
虚拟服务槽，64 位加载按同一分组方式推算。没有证据证明这些架构能像 GB202 一样
合并不同组的广播，暂时独立计数。部分 warp 只计有实际访问的分组。

| B200 发射流 | 实测拍数 | 模拟拍数 |
| --- | --- | --- |
| 单 warp 发射 512 条 LDS.128 | 3892 | 3892 |
| 四个子核心各发射 512 条 LDS.128 | 8113 | 8111 |
| 四个子核心交替分配 LDS 或 SHFL，每个 1024 条 | 4145 | 4106 |

同一子核心的宽加载可以连续预约同一服务槽。两个槽都能按时开始时，优先取已经
使用得较晚的槽，让另一个子核心填补空隙。已发射请求的名额仍按先后归还。
B200 每三条 `LDS.128` 用不同写计分板等待一次的实测约束了返回时间。
模型对这一宽度使用与 SHFL 相同的 26 拍基础时延，再加实际服务拍数减一。
满 warp 连续地址的首条结果因此在 33 拍后可见。该估计取自成组负载的总时间，
不代表单条加载的延迟已独立测出。

同一组发射实验也约束子核心对名额的回收。SM100 的双 GPR 地址 LDG 开始收集 3 拍后
归还本地名额，第 16 条首次受阻。MUFU 以每 8 拍一条的速率服务，首次归还取第 12 拍，
对应时间戳读数 `5, 7, 9, 19, 27`。八个 warp 以 W1EG 发送 LDS 广播或 SHFL 时，
每 warp 在前五次发射中仍保持两拍间隔。对这些路径，模型允许同一子核心的另一 warp
使用中间一拍。多 warp 进入测量区的先后顺序可能使转折点相差一条指令。

[B200 的 SHFL 与 FP64 干扰实验](../../tests/asm_construct/probe_sm100_fp64_shfl_queue.py)
让三个子核心先发射 256 条 SHFL，再由第四个子核心测量 64 条独立 SHFL。
把本地名额一直扣留到 SM 按全局发射顺序开始服务，会让后加入的流额外等待最多
24 条旧请求。模型让 SHFL 在一轮子核心仲裁内得到本地名额的归还机会，并保留
SM 端每拍一次的结果服务。谓词全假仍参加队列仲裁。起始延迟为 0、16、32、64 拍时，
有背景流的模拟读数分别是 230、232、232、232 拍，硬件活动流 230 拍，屏蔽流
230 到 232 拍。任一方向把 SHFL 换成 DADD 后均回到 135 拍。实际仲裁顺序仍未知。

Gluon 教程在 SM100 上会让 64 条或更多 LDL 或 LDG.E.U8 使用同一个写计分板，期间
没有完整等待。若所有请求都按冷加载 350 拍计算，每 4 拍发射一条，第 64 条会在首个
返回前 98 拍发射。为避免这种固定时延引起的计数溢出，模型暂取每 warp 63 个待返回
加载作为保守估计。该数值与当前计数溢出阈值相同，均未实测。LD、LDG 和 LDL 共享这个
窗口，包括未声明计分板的加载。任意一条完成即可归还名额，等待计入 `pipe_wait`。
全屏蔽指令参与发射预览，实际不占名额。其余指令和目标默认关闭此限制。

可通过 `IMechanismTiming` 分别调整 `return_credits` 和 `result_latency`。将前者设为 0
可旁路窗口，普通计分板仍会检查计数溢出。测试覆盖了同板、异板、未声明和乱序返回。

### SM120 统一寄存器读服务

[RTX 5090 测量](../../notes/sm120/udp_urf_topology.md) 表明，同一子核心的固定 UDP、
整数、浮点和访存指令共用一个每拍可读 128 位的 UR 读端口。模型按 `UR 编号 >> 2`
把 UR0 到 UR79 分成 20 行。同一条指令使用的同一行只计一次，URZ 和 UP 不占行。
例如 `ULOP3` 读取 UR8、UR9、UR10 时下一条同类指令可以紧邻发射，换成 UR8、
UR12、UR16 则要隔三拍。`UIMAD.WIDE` 的成对输入和 LDG 的描述符按实际字数计行。
写回不占读端口，现有测量支持同一拍至少两个独立行的 64 位写回。

固定 UDP 的 W1EG 在单 warp 时仍占两拍，另一 warp 可以填补空拍。
同一子核心上，整数、浮点或访存等指令使用 UR 时也需等待读端口可用。
即使有效谓词为假，硬件也会为源 UR 预留端口。其他子核心和 SM 的资源独立。
若多行 UDP 与不读 UR 的指令同时就绪而后者先行，模型允许前者在这拍占用一行。
这是对两条流重叠带宽的近似，只影响读端口占用，操作数取值和冒险检查仍在发射时完成。
MIO 的真实 UR 收集点位于入队之后，模型暂将占用折算到发射时。因此跨管线的
重叠时间是估计值，无法精确复现访存排队导致的相位波动。SM90 和 SM100 没有
套用 GB202 的行数或调度规则。

### 索引寄存器

`R[URn]` 在发射时从 UR 文件取已写回的选择器，随后的 UR 覆写不会改变选中的 GPR。
[GB202 探针](../../notes/sm120/indexed_rf_topology.md) 在 `UMOV` 与索引 MOV 或 HMMA 之间
分别插入 0、1、2 条 W1EG NOP。按 [单 warp 的 W1EG 实测](../../notes/sm120/cublas_end_group_zh.md)
折算，间隔 2、4 拍时仍访问旧组，间隔 6 拍观察到新组。
另在 RTX 5090 单 warp 复测，去掉 NOP，直接调整 `UMOV UR4, 0x2c` 的停顿并令
yield 为 0。原来的 UR4 为 40。停顿 4 拍时 MOV 读到 R40 的 `0x11111111`，
HMMA 把 R40 至 R43 更新到 26 至 29。停顿 5 或 6 拍时 MOV 读到 R44 的
`0x22222222`，HMMA 仅更新 R44 至 R47 到 36 至 39。
[离线回归](../tests/test_mechanism_registers.cpp) 在 stale 策略下检查了这个 5 拍边界。
普通 `IADD3` 把 UR 用作数据时在第 1 拍就能收到转发值。
SM90、SM100 暂时按各自估计的 UR 写回时间取选择器，未校准这个边界。

### 休眠与让出调度

[NANOSLEEP](https://docs.nvidia.com/cuda/parallel-thread-execution/index.html#miscellaneous-instructions-nanosleep)
为参与的 lane 单独记录最早唤醒时刻。同 PC 上先醒的 lane 可以独立执行。
模型取请求的纳秒数，最大 1 毫秒，按 `MechanismOptions::clock_khz` 向上取整为拍数，
默认使用 1 GHz。硬件休眠时长允许浮动。这里使用可重现的固定换算。
在失败的 TRYWAIT 之后，`NANOSLEEP.SYNCS` 还会观察对应的[事务屏障](ASYNC.md)。
模型用屏障副本试算已排队的完成通知，取阶段完成时间和休眠截止时间中较早的一个。
试算不会发布共享字节，也不会改变真实屏障和时钟。其他 warp 到达时重新计算。

[YIELD](../../notes/sm120/instr/yield.md) 和零时长 NANOSLEEP 让出一次调度机会。
最早可发射时间相同时，优先选同一子核心上其他就绪组。下一次该子核心发射后清除让出标志。
若没有其他就绪组，原组可以立即再次执行。该语义与控制字中的 yield 位分开处理。

[B200 的同子核心实验](../../notes/sm100/arch/b200_fixed_admission_depth.md)
显示，连续执行 96 个不让出的 NOP 时，另一个 warp 的 NOP 约在第 106 拍才被观测到。
改用交替的 FFMA2 和 FFMA 后，后继受阻，另一个 warp 约在第 28 拍就能推进。
因此 SM100 的默认策略在同一子核心有多个 warp 同时就绪时，
优先选择上一拍执行了 `stall=1, yield=0` 的 warp。偏好只维持一拍，
显式让出、计分板等待、发射资源阻塞都会让其他就绪 warp 获得机会。
该规则不保证绝对时钟值或公平性。SM90、SM120 及非默认策略保留 warp 间轮转。

`MechanismOptions::group_schedule` 控制同一 warp 中不同 PC 之间的选择。
CLI 可用 `--group-schedule=target|round-robin|run-to-yield` 和 `--clock-khz=N`
分别覆盖策略和模拟时钟频率。

| 策略 | 行为 |
| --- | --- |
| `GroupScheduling::kTarget` | 默认。SM90、SM100、SM120 均采用下述连续执行策略 |
| `kRoundRobin` | 每次比较所有可运行组的发射时间，并列时轮转 |
| `kRunToYield` | 分支分歧后优先执行顺序路径。当前组会保持执行权，直到显式让出、休眠、退出或在同步点阻塞 |

SM90 和 SM100 的选择依据是 ptxas 在同一 warp 的分支间复用 UR 的代码生成行为。
例如 Triton `libdevice.j1`、`y0`、`y1` 的双精度分支会将同一对 UR 分别用作多项式
系数和查表地址。逐条轮转可破坏这些常量。两架构的精确切换时机仍待真机标定。
连续执行策略可复现 [GB202 双向自旋探针](../../tests/asm_construct/test_yield.py) 的饥饿现象。
等待 LDG 的计分板和控制字中的 yield 位都不会自动把执行权交还给同 warp 的另一组。
只有显式交接后轮询方才有机会看到对方的更新。未明确让出的循环可能达到模拟指令上限。
分支优先级、多个候选组的选择和不同 PC 到同址后的重新汇合仍是近似。

### CUDA 纹理与表面访存

[`TEX`](../../notes/sm120/instr/tex.md)、`TLD`、`TLD4`、`TXD`、`TXQ` 和 `TMML`
能把两段返回值放到互不相邻的寄存器。机制模式分别追踪 `Rd` 和 `Rd2`。
第二段的宽度优先用 `IDEST2_SIZE`，Blackwell 部分形式缺失该项，按通道掩码和 16 位打包方式补齐。
例如四个 32 位分量各占一字，四个 16 位分量在两段各占一字。
Hopper 的坐标和导数从 `ISRC_A_SIZE` 和 `ISRC_B_SIZE` 取得跨度，Blackwell 直接用操作数标注。
[`TXD.2D`](../../notes/sm120/instr/txd.md) 的 `Rb` 连续读取四字。
[`SULD`](../../notes/sm120/instr/suld.md) 和 [`SUST`](../../notes/sm120/instr/sust.md)
跟踪地址、句柄及实际宽度的数据组。

[采样器寄存器测试](../tests/test_mechanism_registers.cpp) 使用 CUDA 13.4 的
`texmode_independent` 编码。三代架构的 `TEX`、`TLD4`、`TXD` 和 SM90、SM100 的
`TLD` 都读取 `URc` 开始的两个寄存器，独立模式分别放纹理与采样器。SM120 的
`TLD` 在 `ILABEL_URc_SIZE`、`ISRC_C_SIZE` 都只标出 32 位。即使编译器填入
相邻寄存器，机制模式也按此指令的宽度检查。

3D 和立方体梯度采样的外部 `CALL` 由主机函数执行。间接目标可随 lane
变化，解析目标后逐 lane 注册隐式 ABI 操作数。输入包括栈指针 R1、纹理句柄 R4:R5、
独立采样器 R6:R7、坐标 R8:R10 和导数 R12:R14。分层采样的额外坐标会用到 R11，
R15 是填充。根据结果格式写入 R5:R6 或 R5:R8，返回驻留状态时再写 R4。同步调用
返回前会等到 CALL 的建模结果时刻。此处检查调用边界的寄存器依赖，尚未展开驱动内部
采样指令的执行时间。

取样和表面读取共用 `$VQ_TEX`，表面写入和原子指令各有独立队列。
模型按 warp 保留取样队列的返回顺序。后续带 wr 的短查询会等在较早的长读取之后，
因此对应 req 可以覆盖之前没设置 wr 的结果。部分等待 `DEPBAR.LE` 仍按实际声明数扣减。
排队会延后 GPR 的释放。CUDA 13.1 和 13.4 上的 Hopper 静态纹理引用在 `TEX` 或
`TXQ` 后仅隔一拍就用 `UMOV` 改写地址寄存器，部分 `TEX` 还持有读计分板。
据此在发射时采样这两种指令的 UR 句柄，其余图像指令仍按发射后固定窗口采样。
静态引用还给出了 `HFMA2.MMA` 结果作为 `TEX.LL` 的 Rb 首字时所用的 7 拍距离。

[回归样本](../tests/test_mechanism_queues.cpp) 来自 CUDA 13.1 的[离线编译调度](../tests/nvcc_arrays.py)。
`R2UR` 到图像句柄取 13 拍，`FADD` 到 `TEX` 和 `MOV` 到 `SULD` 坐标取 4 拍。
Hopper `ULDC` 到 `STG` 和 `SULD` 的 UR 描述符取 2 拍，到 `TEX` 取 3 拍。
SM100 立方体贴图坐标归一化的 `FMNMX3` 到 `MUFU.RCP` 取 4 拍。
各 lane 的句柄不同时，编译器用 [`R2UR`](../../notes/sm120/instr/r2ur.md)
比较低字后覆盖 `Pu`，再用 `R2UR.OR` 合并高字的比较结果。
只有 `.OR` 形式读取旧 `Pu`，从 `PLOP3` 转发到该输入取 2 拍，守卫仍按独立依赖处理。
三个队列暂取 8 个准入槽、4 拍服务间隔和 6 拍读延迟，读取和原子操作取 350 拍，写入取 32 拍。
这些参数仍需真机标定，可通过 `IMechanismTiming` 调整时延。

### SM120 局部内存基址

[GB202 的 SETLMEMBASE 实验](../../notes/sm120/arch/local_memory_backing_va.md)
记录了短间隔 LDL 读到不同 lane 上的新旧映射，插入四条 stall 15 的 NOP 后仍有失败。
模拟器在每个 warp 改变基址后保留旧映射，对窗口内的 LDL、STL 及实际解析到 local
空间的通用访存报告 `LMB` RAW。默认 **96 拍为启发式压力测试窗口**，真机的传播时延、
分布和可靠的安全间隔尚未测定。可用 `IMechanismTiming` 覆盖 SETLMEMBASE 的
`result_latency`，SM90 和 SM100 暂不启用该模型。

`stale` 固定复现一种现象，lane 0 使用新映射，其余 lane 使用上一个映射。
新旧映射分别经过原有地址检查，越界时仍会报告访存错误。模型不会主动随机触发错误。
GETLMEMBASE 返回当前架构值。窗口结束后所有 lane 都使用新映射。

### SM100 张量内存

[张量内存依赖模型](../src/exec/mechanism_tensor.hpp) 按目标 CTA 和实际读写的
TMEM 字地址追踪在途事务。诊断中的 `TMEM+` 后面是行号左移 16 位再加列号。
双 CTA 指令为每个目标登记访问，仍由原发射 warp 负责提交。一次冲突报告首个重叠字。

模型采用 [PTX 的同 warp 流水配对](https://docs.nvidia.com/cuda/parallel-thread-execution/index.html#tcgen05-pipelined-instructions)。
例如 STTM 可以直接转发到 LDTM，UMMA 的 D 到 C 累加要求同一 CTA 组宽度、地址和形状。
形状以有效地址集合近似，TMEM A、稀疏元数据、尺度都归入输入。UTCSHIFT 在每组 32 行
内只写首行、只读末行，其余行读写。另一个 warp 访问相同数据需要独立的完成和同步依据。

Gluon 的 N256 缩放矩阵乘法将 B 的尺度拆成两组，每组 128 个值。两条
`UTCCP.T.S.4x32dp128bit` 分别写入基址和偏移 4 列处，之后由同一条 UMMA 消费。
模型依据这段编译器排程分别匹配两个块的首地址。这个推断只用于尺度操作数，普通
TMEM 输入的地址规则保持不变。UMMA 的累加谓词在排队服务前采样，描述符的读取仍可能
被队列延迟，因此后续 VOTEU 重写谓词和 UMOV 重写描述符的 WAR 窗口不同。

UTCBAR 跟踪本 warp 之前的同组 UMMA、UTCCP 和 UTCSHIFT，在最后一项完成时通知屏障。
`FENCE.VIEW.ASYNC.T` 的完成时间覆盖此前的 STTM，LDTM 的 GPR 结果走普通写计分板。
在 `stale` 下，非流水消费者提前读取时暂时看到最早未完成写入前的值。WAR 和 WAW 会生成
诊断，数值写回仍按指令顺序执行。迟到的无同步访问即使没有物理时间重叠也可能不安全。

#### UTCCP 的共享内存源

[B200 裸指令及重新标定的广播复制实验](../../notes/sm100/instr/utccp.md)给出
全尺寸 `128dp256bit` 单个生产 warp 每 128 拍读取 4096 B，多个生产 warp
合计约 64 B/拍。模型按物理源字节数计算每个 SM 的服务时间，广播的额外目标
行不增加读取量。每个 warp 的两次复制之间至少相隔两段服务时间，后发的其他
warp 可以使用空档。普通 LDTM 和 STTM 继续走各子核心的独立通路。

| 生产 warp × 每 warp 复制次数 | 形式 | B200 拍数 | CPU 模型拍数 |
|---|---|---|---|
| 1 × 4 / 8 / 16 / 32 | 128dp256bit | 641 / 1153 / 2177 / 4225 | 584 / 1096 / 2120 / 4168 |
| 4 × 512 | 4x32dp128bit | 约 17012 | 16490–16501 |
| 4 × 1024 | 4x32dp128bit | 约 33388 | 32874–32885 |
| 8 × 1024 | 4x32dp128bit | 约 66677 | 65680 |

用 `python3 semu/tools/mechanism_exchange_probe.py --probe copy --protect-setup`
在 CPU 上重放。广播复制对比不用计分板、复用一个和轮换三个计分板。吞吐探针
反复覆盖同一目标，模型保留在途 TMEM 写冲突和手排指令的短间隔诊断，表格
只比较时钟。单 warp 的固定差值和多 warp 的启动及完成成本仍未标定。较早
512 次全尺寸探针的单 warp 结果更快，模型以 4–32 次裸指令的斜率为准。
4 个本地准入名额、最少 32 拍的完成时延以及其他尺寸和双 CTA 的外推均可修订。
`IMechanismTiming` 指定其他发射间隔时，模型也用它替换两倍的默认间隔。

[Gluon 教程 10 的累加器初始化](../tests/gluon_tutorials.py)在同一个 warp 连续
发射多条全尺寸 UTCCP，UTCBAR 用于通知另一执行者回收共享内存。这里的首条
UTCHMMA 读取 C、写入 D 时，可能在复制完成前就已发射。对同 warp、同 CTA 组
的这两类访问，模型比较矩阵开始服务与在途复制完成的时刻。若最早取数时仍有重叠，
则报告 RAW 或 WAW。`stale` 也按该时刻选择 C 的旧值或新值。不同 warp 继续独立
检查。[PTX 9.5 的流水保证](https://docs.nvidia.com/cuda/parallel-thread-execution/index.html#tcgen05-pipelined-instructions)
只列出复制到矩阵 A 和元数据的依赖，未覆盖 C 和 D。这里的时刻比较是 SASS
机制估计，不能作为省略 PTX 同步的依据。

#### UMMA 发射与共享计算单元

[B200 准入实验](../../notes/sm100/arch/b200_mio_admission_depth.md)中，单个子核心的前六条
UTCHMMA 维持 7 拍间隔，第七条所在间隔增长到 15 拍。模型在每个子核心允许 6 条请求，
按 `6 × 7 + (15 − 7) = 50` 拍估算首个名额的归还时间。所有子核心共用 SM 上的
矩阵计算服务，后续名额按各自请求开始服务的时刻推算。独立 LDTM 观察者可继续发射。
这个模型近似了排队反压，并未确定物理 FIFO 大小或不同 warp 间的真实仲裁次序。

服务间隔依据 [B200 手排 BF16 K16 的稳态吞吐](../../notes/sm100/arch/tcgen05_ws_sass_throughput.md)。
单 CTA 的基础间隔取 `max(M × N / 256, (A + B) / 4)`，其中 A、B 分别取需要从共享内存
获取的行数和列数。A 存在 TMEM 或命中收集器时，相应项为零。WS 的四个 B 收集器
独立计时，连续使用同一编号重填时施加实测间隔。以 M32N64、共享 A 为例，固定编号、
轮换编号和持续复用分别为 28、24 和 15 拍。稀疏、双 CTA 和其他输入格式沿用这个模型，
按每个 SM 的矩阵行数与载荷估算，尚未分别校准。

AS M128N256 的服务间隔为 128 拍，单指令完成轮询的观测上界为 225 拍。因此整条指令
的估算时长为服务间隔加 97 拍，包含探针尾部开销。各批次 UTCBAR 只覆盖更早的工作。
例如 Gluon 的缩放矩阵乘法连续提交两组 UTCQMMA 到同一屏障时，等待者有机会观察到
中间阶段。若轮询过迟，连续两次翻转仍会使原先的 parity 再次出现。时序扩展可独立
覆盖默认服务间隔和结果时延。

#### UTCHMMA 与饱和 LDS.128 的读端竞争

[B200 多 warp 测量](../../notes/sm100/instr/utchmma.md) 用四个子核心各发出
36 条独立的 `LDS.128`。同一 SM 并行执行四条 M128N128K16 的 BF16 矩阵乘法时，
每条从共享内存各取 4 KiB 的 A、B 数据。两个矩阵合计占用 64 个 128 字节的读取
机会。A 在 TMEM 或复用已填充的 A 收集器时，只需读取 B。

| 四个子核心的公共 LDS 窗口 | B200 | 模型 |
| --- | ---: | ---: |
| 仅发射 LDS | 643 | 654 |
| 同时发射四条 UTCHMMA | 906 | 888 |
| 增量 | 263 | 234 |

模型在矩阵服务期间预约共享读取机会。被授权的 LDS 和挂起的矩阵读取按序保留，
矩阵发射不会撤回已有加载的结果时刻。一个新 LDS 遇到正在进行的读取时最多等待
当前一条矩阵指令的读取窗口。实测单 LDS 流只受轻微干扰，所以仅在另一个子核心也有
未结束的共享数据服务时施加该竞争。当前覆盖单 CTA、非 WS、稠密 UTCHMMA 和
`LDS.128`。单流的微小影响、较窄 LDS、STS、稀疏或双 CTA 的竞争尚未加入。
矩阵运算的微小时延变化也未拟合。早期探针在矩阵路径中使用 PTX 兼容封装，
其矩阵总耗时不能作为裸指令吞吐的依据。

[`mechanism_exchange_probe.py`](../tools/mechanism_exchange_probe.py) 仅在 CPU
运行。上表使用 `--probe tensor --protect-setup`，在计时前把取得 TMEM 基址的
LDS 从 W1 改为 W2。默认保留原控制字，紧邻的 R2UR 会触发一次潜在漏等。
`--probe shuffle` 重放前文 SHFL 与 FP64 的 60 组对照。

#### UBLKCP 和矩阵读取

[B200 交叉实验](../../notes/sm100/instr/utchmma.md)反复使用同一段 4 KiB 缓冲区，
SM100 的无掩码线性 UBLKCP 据此分别模拟命令发射和数据传输。每个 SM 的共享读端
给 `G.S` 每拍 32 B，遇到稠密 UTCHMMA 读取时约减半。写端给 `S.G` 每拍 128 B，
与矩阵读取独立。其他 CTA 若在同一 SM，也在同一个方向上排队。

| 工作负载 | B200 复制时钟 | 模型复制时钟 |
|---|---:|---:|
| 64 × G.S | 8238 | 8202 |
| 64 × G.S 和 128 条 UTCHMMA | 12288–12349 | 12291 |
| 192 × S.G | 6541–6569 | 6545 |
| 192 × S.G 和 128 条 UTCHMMA | 6525–6561 | 6545 |

`--probe bulk --protect-setup` 复用上述 CPU 工具。矩阵流各需 8338 拍，实测
8321 拍。S.G 重复覆盖在途的同址写，运行时保留冲突诊断。G.S 的提交至少等到
共享读取完成，并保留原有 350 拍的短请求时延下界。S.G 到达时间计入排队服务后
的 350 拍全局访存估计。若后发的矩阵读取挤占已经排定的复制服务，模型将新增
延迟记在下一次复制，已公布的单次完成时刻不回退。单请求、顺序地址和不同尺寸
尚未独立校准。这组参数不能推断 DRAM 峰值。多播、掩码、归约、共享到共享复制、
张量描述符命令及其他架构沿用已有估计。

#### LDTM 与 STTM 共用的传输通路

[B200 的普通加载](../../notes/sm100/instr/ldtm.md) 和
[存储及双向并发实验](../../notes/sm100/instr/sttm.md) 给出每个子核心约
256 字节每拍的通路。同一子核心的读写共用服务时隙，不同子核心可以并发。
当前按发射子核心划分通路，尚未区分跨 CTA 分配时的物理 TMEM 分区。
UTCCP 和 UMMA 使用独立通路，极限双向负载下并发 UMMA 仍会造成约 3% 的
次级干扰，这里暂未建模。

普通布局每拍搬运一个对齐的两列区间。服务拍数等于
`ceil((列宽 + 起始列奇偶位) / 2)`，地址包含 UR 基址和指令内偏移。
`16dp256bit` 每个寄存器阶段只访问同一奇偶性的列，按实测改为每拍一列。
PACK16BIT 或 EXPAND16BIT 让列宽加倍，每个 lane 的寄存器数不变。
这些观测能区分同条指令内的列冲突，不能确定行号是否也参与物理 bank 选择。

`--probe tmem` 用原 [LDTM 裸指令循环](../../tests/asm_construct/probe_tcgen05_ldtm_bare_schedule.py)
测量。下表每项为 1536 条指令的时钟差，模型值和 B200 记录逐项相同。

| 32dp32bit | 偶数起始列 | 奇数起始列 |
| --- | ---: | ---: |
| x1 | 2534 | 2534 |
| x2 | 2534 | 3373 |
| x4 | 3373 | 4630 |
| x8 | 6166 | 7702 |
| x16 | 12310 | 13846 |

x16 在奇偶列间交替得到 13078 拍。每批四条 x16，各用一个计分板时，
128 批共 4118 拍。若每两个计分板各承担两条，同一批末尾的第二次声明推迟
下一批的发射，每次增加两拍，共 4372 拍。这些差异由普通的 req 规则产生。

模型在服务结束后 10 拍返回 LDTM 结果。服务结束即归还名额时，6 个名额是足以
遮住三拍宽加载循环开销的最小估计值。另一个约束来自窄加载循环，31 次跳转的
剩余时间为 155 拍。在 [16dp256bit 对照](../../tests/asm_construct/probe_sm100_tmem_layout_bank_timing.py)
中，63 次跳转的剩余时间为 315 拍。两者都用 W5 的 BRA。因此 SM100 上同一组
全部参与者执行 BRA 并跳回较低 PC 时，下一条发射距离下限暂取 10 拍。
该估计包含可能的前端影响，尚未单独测出其他 stall 设置的分支代价。
`IMechanismTiming` 可分别替换分支结果时延、传输服务间隔和传输结果时延。

`--probe banks --protect-setup` 重放此对照及 STTM 的同类循环。STTM 暂按
4 个名额、6 拍读源，完成时间取 32 拍和读源时延加服务拍数的较大值。
窄存储循环仍有未解释的发射与结束开销。

| 6144 条指令 | B200 | 模型 |
| --- | ---: | ---: |
| LDTM.16dp256bit | 50118 | 50118 |
| STTM.x2 | 8135 | 7961 |
| STTM.x4 | 14279 | 13657 |
| STTM.x8 | 26567 | 25433 |
| STTM.16dp32bit_t0_t15.x2 | 8135 | 7961 |
| STTM.16dp64bit.x2 | 13383 | 13657 |
| STTM.16dp128bit.x4 | 49116 | 49186 |
| STTM.16dp256bit | 49115 | 49186 |

#### 部分列的可见性

[B200 的按列采样](../../notes/sm100/arch/tcgen05_as_tmem_snapshot.md) 给出了一个
可以复现部分可见性的实例。单 CTA、A 来自 TMEM、AS M128N256K16 BF16×BF16→FP32
的 UTCHMMA 发射后，另一 warp 的标量 LDTM 可先读到低列的新值，完成等待后又读到
高列的旧值。对这一描述符，`stale` 以两列为一组推进。探针中生产者的时钟读数在
发射后 2 拍，观察者的时钟读数在 LDTM 前 5 拍。把两次读数的差记为 `phase`，
则标量读第 `c` 列的近似可见条件为 `phase >= 18 + floor(c / 2)`。该规则在
warp 1 的 7424 个样本中匹配 7422 个，末列存在偏差。

未打包的 32dp32bit LDTM x1、x2、x16 也按偶数列对依次采样。起始列为 25、
`phase = 30` 时，两次独立标量采样得到第 25 列新值和第 26 列旧值，一条 x2 可得到
两个新值。若更早的传输正在占用该子核心，首对列的采样时间随服务开始时间推迟，
风险检查仍按发射先后进行。没有排队时，含读时钟及等待 NOP 的间隔为 `24 + floor(((列号 % 2) + 宽度 - 1) / 2)`。
生产者以完成轮询的上界估算整条指令的在途时间，发射后 225 拍内的无同步读取仍报告
RAW。读写估计分别可被自定义结果时延覆盖。其他 UMMA 形状没有按列可见性的测量，
因此直到整条指令完成才看到新值。该模型未确定物理写回粒度或内存体组织。

### 矩阵共享输入的覆盖

WGMMA、UMMA 和 UTCCP 读取的共享内存源会保留到模拟完成。每次发射后按物理 CTA
和截止时间合并连续区间，互不相连的地址保留间隙。同一地址上继续读不触发冲突，
提前覆写会报告 WAR。双 CTA 指令分别记录两个来源，复用操作数收集器命中时不增加
共享内存读取。模型在发射时取得用于计算的值，未在提前覆盖后重新执行矩阵乘法。

对上一节的 AS 形状，B 输入的风险窗口采用 [B200 分组覆盖实验](../../notes/sm100/arch/tcgen05_as_b_staging.md)
的更短估计。令 `n` 为向下对齐到 8 的 N 维索引，`s` 为 STS 前的时钟读数减去
MMA 后的时钟读数，K0 至 K7 的敏感范围为 `s <= n/4 - 9`，K8 至 K15 为
`s <= n/4 - 8`。探针在 STS 前 5 拍读时钟。该估计包含写方服务和共享内存可见性
的影响，其他覆盖指令仍沿用同一近似。自定义计算结果时延会恢复整条指令的统一截止时间。

## 标定依据和边界

| 路径 | 已采用的数据和近似 |
| --- | --- |
| 标量 RAW | [H100](../../notes/sm90/arch/h100_fixed_pipeline.md) 的整数、FMA、半精度分组内为 4，组间为 5。[B200](../../notes/sm100/arch/b200_fixed_forwarding.md) 的半精度并入 FMA，[GB202](../../notes/sm120/scalar_gpr_raw_recheck_zh.md) 的 IADD 与 IADD3 分组不同。只有测过的代表指令有直接证据 |
| 宽乘 | [H100](../../notes/sm90/arch/h100_fixed_pipeline.md) 和 [B200](../../notes/sm100/arch/b200_fixed_forwarding.md) 的 IMAD.WIDE 低位到 FMA 和整数的间隔取 1 和 2，高位以及 IMAD.HI 取 2 和 3。[GB202](../../notes/sm120/fixed_pipeline_issue_to_use_zh.md) 取 1 和 3、4 和 5。B200 与 GB202 的 WIDE 低位回送下一条 WIDE.Ra 会延长发射间隔至 7。GB202 的 HI 结果回送 HI.Ra 时，名义间隔小于 4 可以出错，达到 4 后按稳态实测的 9 建模，送往 HI.Rc 高位则取 4 |
| 宽乘高字加数 | IMAD.WIDE 的 Rc 高字单独取数，LEA.HI.X 到此输入的间隔取 3 拍，普通 IMAD 取 2 拍。SM120 的 MOV、SHF、IADD、HFMA2 和 LOP3 也取 3 拍，依据 [cuBLAS 的相邻指令对](../../notes/sm120/cublas_fixed_raw_schedule_zh.md) 和 nvcc WMMA 地址计算。该间隔仅适用于 Rc 高字 |
| 晚读源和谓词 | [GB202 的延迟收集](../../notes/sm120/fixed_pipeline_forwarding_latency_zh.md) 允许 LDG 基址和 NANOSLEEP 输入取 1，MUFU 输入取 2。UIADD3 到 LDG 的 UR 偏移取 4，UMOV 到 DEPBAR 取 2。Hopper 和 B200 的 Triton 矩阵样本里，IMAD.WIDE.Rc 高位来自 LEA.HI.X 和 IMAD.X 时分别取 3 和 2。F2FP.UNPACK 到 F2F 在三代矩阵及转换样本里取 4。显式谓词、普通守卫、慢守卫和控制流间隔分别取 4、5、12、13。未测组合按相近消费者估算 |
| 选举 | [ELECT](../../notes/sm90/instr/elect.md) 通过 CBU 发射，结果走固定延迟路径。与整数单元写入同一谓词至少相隔 2 拍，取自 Hopper 的 `TABLE_OUTPUT(PRED)`，对 Blackwell 属外推。Triton 的 SM90 `test_cat_nd` 和 SM100 矩阵尾声均出现 ELECT 到 ISETP 显式谓词的 4 拍调度，守卫与分支读取仍分别取 5 和 13 |
| 统一谓词 | [Hopper 的 UPRED 表](../../sm_90_latencies.txt#L302) 区分显式输入、守卫、分支与写回。普通统一谓词到守卫、BRA 和显式 UDP 输入分别取 11、9、4 拍，VOTEU 分别取 5、2、1，USETMAXREG 均取 1。普通统一谓词写入后，VOTEU 和 USETMAXREG 覆写同一 UP 分别需等 7 和 8 拍。[SM100](../../sm100_latencies.txt#L418) 与 [SM120](../../sm120_latencies.txt#L420) 的普通统一谓词到 SYNCS 守卫取 6 拍，Hopper 取 11 拍。VOTEU 到 USETMAXREG 写同一 UP 在 Blackwell 为 8 拍，在 Hopper 为 1 拍。VOTEU 覆写上一条显式读取的 UP，或返回旧值的 SYNCS 所用守卫，需 2 拍。SYNCS.EXCH.64 URZ 不返回旧值，三代 Triton `test_cat_nd` 均有发射后 1 拍覆写守卫的实例。SM120 的 Triton 描述符存储已有 VOTEU 到 @UP0 UTMASTG 间隔 8 拍的编译样本 |
| 转换和计数 | Triton 整除样例中三代目标的 IABS 到 I2F.RP 相隔 4 拍。SM120 的 IADD 到 F2I、LOP3 到 POPC 和 SM90、SM100 的 SEL 到 I2F.U64.RP 输入高字也按编译器安排取 4。libdevice 的 Bessel 函数另有 SM120 的 MOV 到 FCHK 和 SM90 的 LOP3 到 I2F.F64.U32 相隔 4 拍，后一组也用于 SM100。SM90 和 SM100 的 erf 函数还在 FFMA 后第 4 拍发射 MUFU.EX2 |
| 整除与窄类型转换 | Triton `test_floordiv`、`test_cast` 中 Hopper 的 FMUL 到 MUFU.RCP，Hopper 和 B200 的 VIADD 到 F2I.U32、SEL 到 F2I.F16 均相隔 4 拍。GB202 的 SHF 到 I2F.F64.U16、HFMA2 清零 I2F.U64.RP 输入高字也为 4 拍。低字保留原有的 5 拍估计 |
| 混合类型运算 | Triton `test_bin_op` 中 SM90 和 SM100 的 HADD2.F32 到 MUFU.RCP、PRMT 到 I2F.F64.S16、I2FP 到 FCHK 均为 4 拍。MUFU.RCP 的输入还包括 SM90 的 I2FP 和 SM100 的 IMAD.U32。三代目标的 FMUL 到 F2F.F64.F32 和 FRND.TRUNC 都有 4 拍样本。SM90 和 SM100 的 FFMA、SM120 的 FADD 到 F2F.F64.F32 也采用 4 拍 |
| 统一寄存器 | [Hopper ULDC](../../notes/sm90/instr/uldc.md) 使用耦合路径，普通 UR、IADD3、LEA、ISETP 和 LDG/STG 描述符间隔取 2，DEPBAR 与 MOV.URb 取 3，其他标量 ALU 取 4。CUDA 13.1 和 13.4 的静态图像地址与 vprintf 线程索引分别给出 ULDC 到 IMAD.U32.URc 和 IMAD.URb 的 2 拍调度。若生产者为 ULDC.64，[纹理梯度辅助函数](../tests/nvcc_arrays.py) 对两个字都在第 2 拍用 MOV.URb 或 IMAD.U32.URc 复制指针。SM90 和 SM100 的 MOV 到间接读取 c[4] 调用表的 LDC.64，以及 SM120 的 MOV 到间接读取 c[3] 的 LDC，均为 4 拍。取值来自 nvcc 与 Triton 调度样本，仍需实测。Blackwell LDCU 采用异步写回 |
| Gluon 的操作数转发 | SM90 和 SM100 的 warp 分工通过 c[2] 跳转表选择角色。IMAD 到 LDC 的 Ra 及 SHF 到 BRX 的高字均为 4 拍。SM100 的 IMAD 到 SYNCS.ARRIVE 的 Rb 以及 VIADD 到 F2I 的 32 位 Rb 也观察到 4 拍。CUDA 13.4 的[双 CTA 独占分配](../../notes/sm100/arch/tcgen05_alloc_exclusive.md)还用 PRMT 在 4 拍后给 SYNCS.ARRIVE.TRANS64.RED 提供 Ra，数量操作数缺少相同的 ALU 旁路证据 |
| UR 转换 | SM100 Gluon 缩放矩阵乘法在 `R2UR` 后第 13 拍发射 `I2F.RP R0, UR9`。gather 和 scatter 在 `R2UR.FILL` 或 `R2UR.BROADCAST` 后第 13 拍使用 `MOV.SPILL`。这两项分别适用于 `i2f__UR_32b` 和 `mov_nonconformity__RU` |
| 簇维度寻址 | SM100 的 Triton 双 CTA 描述符读写在 R2UR 后第 14 拍通过 `LDCU UR7, c[0][UR7+0x2b4]` 访问维度表。SM100、SM120 的合作网格也以 14 拍读取 `c[0][UR4+0x258]`。此间隔仅用于 `ldcu_const_RCR_` 的索引输入 |
| Warp 选举和归约 | 三代目标的 nvcc `grid.sync()` 都在 VOTEU.ANY 后第 2 拍通过 FLO.U32 选出掩码最高置位的线程。SM100 的表面归约也在第 2 拍通过 POPC 统计掩码中的活跃线程。MOV 到 [CREDUX.MIN / MAX](../../notes/sm100/instr/credux.md) 的输入间隔为 4 拍，输出仍走耦合的统一寄存器通路 |
| LDG 描述符 | 三代目标上，Triton 的 `test_tensor_descriptor_store_nd` 用两条 R2UR 依次生成 LDG.E.128 的描述符低字和高字。两字到 LDG 的最短静态间隔分别为 15 和 13 拍。较窄 LDG 暂用同一组间隔 |
| 跨线程收集 | [R2UR](../../notes/sm120/instr/r2ur.md) 使用早期 GPR 采样，IADD3、FADD、HADD2 到它的间隔取 2、3、3。三代 `test_cat_nd` 都会在 13 拍处把 UR 送给 ISETP，Hopper 的 IMAD.URc 和 UTMALDG 地址也使用这个间隔。TMA gather 的 SM100 IMAD.URc 和 SM120 MOV.URb 取 13 拍，SM90、SM100 的 MOV.URb 仍取 15。Hopper 的 TF32 与 BF16 点积把 GPR 转为 gdesc 后，在 13 拍处消费。SM100 的 TMEM 基址间隔 13 来自[双 CTA 样本](../tests/tcgen05_pair.cu)中的 LDTM.x8。REDUX 使用写计分板，输入间隔暂取 4 |
| 同步 | SM90、SM100、SM120 上 ptxas 13.1.115 为 SYNCS.PHASECHK 的 LEA 地址输入和 SHF.L.U32 奇偶位输入各安排 4 拍。[集群到达](../../notes/sm120/instr/ucgabar_arv.md) 与 SET 更新内部资源，计划读该资源的操作至少相隔 6 拍 |
| 返回地址 | 整数矩阵乘的编译器辅助函数通过 IMAD.MOV 或 MOV 补齐返回地址高字，三代均有间隔 4 拍的 RET.REL 样本。整数求余辅助函数在 MOV R,R 后第 4 拍取返回地址低字，SM90 和 SM100 也有 IMAD.MOV 形式的 4 拍样本。SM120 的立即数 MOV 到低字仍取 5 拍 |
| Tensor Core | [Hopper HMMA.16816](../../notes/sm90/arch/hmma_pipeline.md) 的 Rc 累加旁路取 24，通用写回暂取 28。各代标量和矩阵消费路径见下表。GMMA 完成取 32，描述符 A 累加链间隔取 4。寄存器 A 使用 MX 点积中 HGMMA.64x32x16.BF16 相邻累加的 3 拍。其他尺寸、稀疏形式和 TMEM 时序仍需分别标定 |
| FP64 | Hopper 和 B200 标量双精度建模为本地耦合单元，普通结果取 8。[GB202](../../notes/sm120/fp64_redirect_latency.md) 采用 SM 共享服务、每子核心约 7 个在途请求，服务间隔取 18 或 19，端到端延迟暂取 48 或 56 |
| FP64 转换和特殊函数 | Triton 的 `test_bessel` 在 Hopper 和 B200 上为 DMUL 到 F2I.F64、DADD 到 MUFU.RCP64H 安排 6 拍。两者均无 req。erf 函数中 DFMA 到 F2F.F32.F64 同为 6 拍，RSQ64H 按同类估算 |
| FP64 存储与交换 | `test_math_fma_op` 中 DFMA 到 STG.64 的数据寄存器相隔 7 拍。`test_reduce1d` 和 `test_reduce` 的 FP64 求和也在 DADD 后 7 拍用 STS.64 保存两个字，或用带两个立即数的 SHFL.BFLY 交换低字。ATen 的 STG.128 在两代上同样可于 7 拍后无 req 读取数据，B200 的 `add_d` 在 DFMA 后 7 拍发出 STG.256，依赖其第二组 Rb2。第一组 Rb、存储地址和 SHFL 的高字缺少这个间隔的证据，仍按 8 拍。GB202 的对应 STG.256 依赖 DFMA 的计分板 |
| FP64 源操作数 | GB202 上 DFMA、DMUL、DADD、DSETP 的 UR 源可在紧邻的下一条指令中覆写，因此按发射时采样处理，排队中的 GPR 源仍由读计分板保护。这些都是编译器排程给出的上界，实际最小安全间隔还需实测 |
| 队列与寄存器端口 | 依据 [GB202 MIO](../../notes/sm120/mio_lsu_xu_topology.md)、[H800 队列](../../notes/sm90/arch/h800_mio_queue_topology.md)、[定长准入](../../notes/sm120/fixed_admission_depth.md) 和 [yield](../../notes/sm120/yield_dispatch_cost.md)。LSU 每 SM 的服务间隔取 1 或 2，局部容量取 8 或 4。XU 每子核心容量取 2，服务间隔取 8。两个奇偶 RF bank 与短期复用只近似估计争用 |
| GB202 控制流 | [CBU 流量探针](../../notes/sm120/cbu_topology.md) 的单 warp 稳态间隔折算为 WARPSYNC.ALL 5、寄存器掩码 WARPSYNC 37、YIELD 53、NANOSLEEP 0 约 94、W5 的 BSSY 和 BSYNC 成对 19。模型分别表示本地准入和 SM 共享服务。BMOV 与控制流分队列，服务间隔按状态读、写、交接分别取 1、2、4。真实仲裁优先级和单条指令的精确延迟仍待标定 |
| 普通计分板 | 依据 [计分板](../../notes/sm90/arch/scoreboards.md)、[DEPBAR](../../notes/sm120/instr/depbar.md) 和 [LDGDEPBAR](../../notes/sm120/instr/ldgdepbar.md)。GB202 每 warp 每板至多 54 个未完成的复制提交，普通计数到 63 后报告溢出。相邻 stall 1、无 yield 的 req 可能漏采新声明，这一规则在其他架构上属于外推 |
| 异步时序 | 冷全局加载和批量传输默认取 350，普通 LDS、LDC 等取 32，SHFL 和 SM100 LDS.128 取 26，SR_TID 取 24，SR_CTAID 取 100。这些是可替换的延迟假设。加载、共享 bank 冲突和部分传输尺寸按上文估计，缓存命中仍未反馈到这些延迟 |

### Tensor Core 消费间隔

用 `python3 semu/tools/mechanism_schedule_probe.py --short` 可在安装了 CUDA 工具链的主机上离线复算。
[探针](../tools/mechanism_schedule_probe.py) 生成两条具有数据依赖的 PTX 指令，调用
ptxas 和 cuobjdump，并累加两者之间的 SASS stall 字段。表中数据来自 ptxas 13.1.115 的
`-O3` 调度，体现编译器选择，硬件允许的最短间隔有待独立验证。

| 架构 | 生产者 | FADD、FFMA、FSEL | STG | 再次使用 Rc 累加 |
| --- | --- | --- | --- | --- |
| SM90 | IMMA.8816 | 13 | 12 | 14 |
| SM90 | HMMA.1688.F32、IMMA.16816、IMMA.SP.16832 | 16 | 15 | 16 |
| SM90 | HMMA.16816.F32、IMMA.16832 | 24 | 23 | 24 |
| SM100 | HMMA.1688.F32、HMMA.16816.F32、IMMA.16816、IMMA.16832、IMMA.SP.16832 | 19 | 19 | 20 |
| SM120 | HMMA.1688.F32、HMMA.16816.F32 | 28 | 28 | 29 |
| SM120 | IMMA.16816、IMMA.16832、IMMA.SP.16832 | 26 | 26 | 27 |

Hopper 按每线程的 A 寄存器位数区分上述三类。IMMA.SP.16832 的 A 经压缩后为 64 位，
与 IMMA.16816 相同。短指令的通用写回按累加间隔再加 4 拍估算。Blackwell 的 ptxas
把 PTX m8n8k16 提升到 IMMA.16816。稀疏探针采用有序元数据，避免在两条 MMA 之间引入
重排数据的辅助调用。探针会验证 SASS 形状，并拒绝跨越控制流的样本。

SM100 的 [LDTM](../../notes/sm100/instr/ldtm.md) 和 STTM 在 layout 4 或 5 时只传输一个
半 warp 的数据。两条互补的 LDTM 可以使用同一组 Rd，各自保留对应的 16 个 lane。
LDTM 的地址 URb 和 STTM 的地址 URc 都在发射时锁存。LDTM 目的寄存器仍等待写计分板。
STTM 的 GPR 数据保留读计分板，对 Rb 的标量 IMAD、IADD3 及向量末字 VIADD 采用 4 拍旁路。
这些间隔来自 SM100 编译器排程，未测量硬件极限。
UTCATOMSWS 的 UR 和 UP 结果在其写计分板释放时一起就绪。

当前模型对源寄存器晚读、批量存储源和写回冲突提供诊断。普通存储、归约和算术仍在发射时取源，
因此 WAR 诊断未必改变结果。缺少完整的寄存器分配、占用率、抢占、取指和逐周期仲裁模型。
命令成功且没有报告也不能证明所有硬件调度都安全。

## 扩展和测试

[公共接口](../include/semu/exec/mechanism.hpp) 的 `MechanismOptions::timing` 可安装
`IMechanismTiming`。实现接收架构、解码指令和默认时序，返回源释放延迟、结果延迟、
发射间隔和每 warp 访存返回名额。
同一候选可能被预览多次，时序查询必须无副作用。自定义结果延迟优先于默认旁路表。
后续可在相同发射接口下把固定资源服务时刻换成逐周期仲裁，并在物理完成事件上接入缓存和互联。

[机制集成测试](../tests/test_mechanism.cpp) 用真实控制字覆盖调度、乱序返回和部分计数等待。
[寄存器测试](../tests/test_mechanism_registers.cpp) 检查临界间隔、屏蔽和读写冲突，
[固定流水线测试](../tests/test_mechanism_fixed.cpp) 检查寄存器带宽和发射间隔，
[队列测试](../tests/test_mechanism_queues.cpp) 验证共享服务与反压，
[矩阵测试](../tests/test_mechanism_tensor.cpp) 验证异步可见性和四 warp 写回。
[异步测试](../tests/test_async.cpp)
和[竞态测试](../tests/test_race.cpp) 验证屏障和共享内存同步。构建后可在 CPU 上运行下列检查。

```sh
ctest --test-dir "$BUILD" -R '^(mechanism|async|cluster_ops|mbarrier|tensor_map|interp|race|fabric|array|matrix)$' --output-on-failure
```

[MIO 离线探针](../tools/mechanism_mio_probe.py) 直接复用[真机探针](../../tests/asm_construct/probe_mio_queue_depth.py)
的 SASS 生成函数，在 CPU 上读取模拟的 `SR_CLOCKLO`。时间跨度从所有参与 warp 中
最早的起始读数算到最晚的结束读数。在 SM100 的 32 路冲突下，第一条命令应得到
`61, 63, 92, 156` 拍。第二条比较 4 个子核心的广播吞吐。第三、四条分别复查
Hopper 的混合请求和 GB202 的双倍步进向量加载。最后三条使用
[B200 长发射流](../../tests/asm_construct/probe_sm100_lsu_exchange.py) 复算上表。

```sh
python3 semu/tools/mechanism_mio_probe.py --cli "$BUILD/cli/semu" --arch 100 --mode lsu --conflict 32 --counts 28-31
python3 semu/tools/mechanism_mio_probe.py --cli "$BUILD/cli/semu" --arch 100 --mode lsu --actors diff4 --counts 12-20
python3 semu/tools/mechanism_mio_probe.py --cli "$BUILD/cli/semu" --arch 90 --mode lsu_shfl_mix --conflict 32 --mix-shfl 4 --counts 24-29
python3 semu/tools/mechanism_mio_probe.py --cli "$BUILD/cli/semu" --arch 120 --mode lsu128 --conflict 2 --counts 15-21
python3 semu/tools/mechanism_mio_probe.py --cli "$BUILD/cli/semu" --arch 100 --stream lds128
python3 semu/tools/mechanism_mio_probe.py --cli "$BUILD/cli/semu" --arch 100 --stream lds128 --actors diff4
python3 semu/tools/mechanism_mio_probe.py --cli "$BUILD/cli/semu" --arch 100 --stream mixed --actors diff4 --counts 1024
```

[UR 离线探针](../tools/mechanism_urf_probe.py) 复用[行数实验](../../tests/asm_construct/probe_udp_urf.py)
和[跨管线实验](../../tests/asm_construct/probe_urf_cross_pipe.py) 的 SASS 生成器。多 warp 的
吞吐用所有参与者的指令数除以单个 warp 的最大计时间隔。跨管线实验只计 warp 0。
默认情况下 LDG 样例保留准备阶段原有的 W1 无 yield，LDCU 后紧接 UMOV 可能漏采
SB3，每个 warp 报一条 UR20 RAW。`--protect-setup` 将这次停顿改成 2 拍，
变化发生在 BAR.SYNC 之前。计时段内的指令与测量脚本一致。

```sh
python3 semu/tools/mechanism_urf_probe.py --cli "$BUILD/cli/semu" --protect-setup
python3 semu/tools/mechanism_urf_probe.py --cli "$BUILD/cli/semu" --family ldg
```

每组 128 条时，模型中单 warp 不让出调度的 ULOP3 一、二、三行分别用 133、260、387 拍。
三行 ULOP3 与同子核心的 F2I 并发时，如果 F2I 用 GPR，模型为 3.031 拍，实测 3.023。
若 F2I 用 UR，模型为 3.453，实测 3.406。带描述符的 LDG 偏差较大，模型为 3.977，
实测为 3.57 至 3.71。全局访存延迟和相位仍需单独标定。

要复查编译器安排的间隔，可以用 CUDA 13.1 和 Triton 3.7.1 离线编译
[CUDA 数组样例](../tests/nvcc_arrays.py) 和 [Triton 矩阵样例](../tests/matrix_precision.py)。
矩阵测试先检查 [H100 参考结果](../tests/h100_reference.py)，再在三个目标上运行
[多种布局、精度和 warp 数](../tests/triton_matrix.py)。首轮机制模式采用 `report`，
保存的样例可直接复用其他策略。以下命令只在 CPU 上运行模拟器。

```sh
cases=$(mktemp -d)
python3 semu/tests/nvcc_arrays.py --cli "$BUILD/cli/semu"
python3 semu/tests/matrix_precision.py --cli "$BUILD/cli/semu" --sweep --backend simd --keep "$cases"
for policy in stale trap; do
    python3 semu/tools/triton_replay.py --cli "$BUILD/cli/semu" --mode mechanism --hazards "$policy" "$cases"
done
```

还可用 [离线 pytest 插件](../tools/pytest_offline.py) 在 CPU 上验证 Triton 的混合类型运算、
类型转换、libdevice 帮助函数、扫描和归约。将 `TRITON_SRC` 指向 Triton 3.7.1 的源码根目录。
这些用例检查数值和发射间隔，某些用例会编译多个 kernel，另一些专门断言编译错误。
故 pytest 的用例数与模拟发射的 kernel 总数不同。

```sh
export CUDA_VISIBLE_DEVICES="" PYTHONHASHSEED=0
tests="$TRITON_SRC/python/test/unit/language"
math="test_libdevice or test_math_op or test_math_erf_op or test_math_fma_op or test_math_divide_op or test_precise_math"
arithmetic="test_floordiv or test_unsigned_name_mangling or test_unary_op or test_abs or test_shift_op or test_cast"
scan="test_scan2d or test_scan_1d or test_histogram or test_cumsum_dtype or test_side_effectful_scan"
reductions="test_chained_reductions or test_side_effectful_reduction or test_generic_reduction"
for arch in 90 100 120; do
    python3 -m pytest -p semu.tools.pytest_offline -q "$tests/test_libdevice.py" "$tests/test_core.py" \
        -k "$math or $arithmetic or (test_bin_op and not constexpr) or test_compare_op or test_reduce or test_sum_dtype or $scan or $reductions" \
        --device=cpu --semu-map-cuda \
        --semu-target="sm$arch" --semu-bin="$BUILD/cli/semu" --semu-workers=1 --semu-execution=mechanism --semu-trap
done
```
