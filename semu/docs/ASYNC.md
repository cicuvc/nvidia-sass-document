# 异步内存和事务屏障

[派发表](../src/interpreter/common/async_ops.inc) 连接 SM90、SM100 和 SM120 上各自可解码的变体。
本页描述 CPU 执行器的行为，以及模型保留的假设。
按 [semu 的验证约束](../AGENTS.md)，UTMALDG、UTMASTG、UTMAREDG 在冻结的能力表中
仍为 `decode-only`。下面可执行的 TMA 路径属于实验实现，单项硬件探针的覆盖范围见下文。

## 启动依赖和共享内存窗口

[启动控制执行器](../src/interpreter/common/async_control.cpp) 用每 CTA 的
`dependents_released` 记录 PREEXIT。重复发射仍继续执行本 CTA 的后续指令。
ACQBULK 对应 [PTX 的前置网格等待](https://docs.nvidia.com/cuda/parallel-thread-execution/index.html#parallel-synchronization-and-communication-instructions-griddepcontrol)。
当前启动接口串行运行网格，发射时前置网格已完成。这个等待不会排空本地异步复制。
尚未建模两个网格的并发执行或跨网格的同步时钟。

[USETSHMSZ](../../notes/sm90/instr/usetshmsz.md) 在 warp 内共享当前上界。
立即数和 UR 形式设置 128 字节对齐的绝对上界，允许等值、继续收缩和零，扩大窗口会报错。
即使只有部分线程到达，后续同一 warp 的共享地址检查也应用新上界。默认窗口含
0x400 字节保留区。显式指定的 `MemoryConfig::shared_size` 是包含保留区的整个后备区长度。
nvcc 的 `.nv.shared.<kernel>` 已包含这段前缀。只声明 `extern __shared__` 的
[三架构用例](../tests/context_mixed.cu) 的 ELF 段大小恰为 0x400，静态用量为零。
`LaunchConfig::extra_shared` 只传动态部分。回放时请勿再加一次前缀。
FLUSH 记录当前上界，暂不反馈到其他 CTA 的准入。此规则在 GB202 有实测，其他目标沿用。

Blackwell 的 [UMEMSETS.64](../../notes/sm120/instr/umemsets.md) 将
`[URa + 位移, URa + 位移 + 8 × URc)` 置零。模型在本 warp 发射时写入并记录共享访问。
[ACQSHMINIT](../../notes/sm100/instr/acqshminit.md) 等待的启动初始化已在首条指令前完成。
普通 UMEMSETS 的队列压力和其他 warp 看到写入的精确时刻尚未建模。

## Blackwell 待启动任务

[UGETNEXTWORKID](../../notes/sm120/instr/ugetnextworkid.md) 通过与 CPU worker 共享的
[原子分配器](../src/interpreter/common/host_workers.hpp) 取走一个尚未启动的任务。
保留完整 CTA 状态或开启机制模式时，网格已全部分派，返回无任务句柄。
在 `--summary` 的按需分派路径中，[取消请求](https://docs.nvidia.com/cuda/parallel-thread-execution/index.html#parallel-synchronization-and-communication-instructions-clusterlaunchcontrol-query-cancel)
可取得整个未启动集群，返回其 rank 0 CTA 在原网格中的三维坐标。
无集群时每次取一个 CTA。具体取消结果取决于 worker 的进度。

| 结果 | 响应的四个 32 位字 |
| --- | --- |
| 无任务 | `2, 0, 0, 0` |
| 成功 | `x, y + (z << 16), 1, 0` |

上表依据 GB202 的一维网格样本和 ptxas 13.1.115 对 SM100a、SM120a 的
`clusterlaunchcontrol.query_cancel` 降低结果。编译器用字 2 的位 0 判断成功，
用字 0 和字 1 的高低半字提取三个坐标。调用者应将句柄视为不透明值。
SELFCAST 写本 CTA，BROADCAST 向同集群相同偏移写同一个响应，每个接收方完成 16 字节
事务。机制模式暂用 32 拍完成延迟，只有成功等待屏障的线程获得完成时钟。
跨 CTA 广播及二维、三维坐标布局仍需真机验证。

## 集群分派

SM120 和兼容入口默认每集群最多 8 个 CTA。SM90 和 SM100 的启动显式指定集群
尺寸时接受最多 16 个，包含 Gluon 的 4×4 多播。参见 CUDA 的
[Hopper](https://docs.nvidia.com/cuda/hopper-tuning-guide/index.html) 和
[Blackwell](https://docs.nvidia.com/cuda/blackwell-tuning-guide/index.html) 调优指南。
此上限用于验证拓扑，实际硬件仍受设备资源、分区和非可移植尺寸选项约束。

在精确和性能模式下，`--workers=N` 可以并行调度独立集群。每个 worker 负责完整的
集群，按 rank 定位远端共享内存、跨 CTA 屏障和成对 TMEM。保留快照时按原网格编号
合并 CTA。无观测的 `--summary` 路径只保留每个 worker 正在运行的集群，所有 rank
退出后才能领取下一组。寄存器、共享内存、屏障和矩阵状态逐组重置。
机制模式、协同网格以及观察跨 CTA 竞态或跟踪集群指令时保留单一发射顺序。
三维映射与跨 Z 轴读写见[编译器回放](../tests/cluster_abi.py)，多 worker 的
地址、快照顺序和全局指令预算见[集群单测](../tests/test_cluster_ops.cpp)。

[SM90 设备对照](H800.md)在 4×2×2 网格上检查了 1×1×1、2×1×1、2×2×1 和
1×1×2 的坐标字段。另三个两 CTA 集群在两次集群同步之间读取对方的共享字。
集群沿 X、Y、Z 排列时，相邻 rank 的线性 CTA 编号分别异或 1、4、8。

## 屏障状态

[状态编码](../include/semu/tensor/mbarrier.hpp) 采用 64 位共享字，低位保留，
位 1–20 是下一阶段期望到达次数的补码，位 21–41 是待完成事务量的补码，
位 42 是锁定位，位 43–62 是当前阶段待到达次数的补码，位 63 是阶段奇偶位。
只有待到达次数和事务量都归零时才翻转阶段并重装计数。
[状态探针](../../tests/asm_construct/test_mbarrier_state.py) 和
[SYNCS 探针](../../tests/asm_construct/test_syncs_variants.py) 给出了共享字与谓词的真机样本。

事务量取期望字节数减去已完成字节数。按 [PTX ISA 9.5 §9.7.15.16.3 表 43](https://docs.nvidia.com/cuda/parallel-thread-execution/index.html)
的 v0 规定，其范围是 −1048575 至 1048575。集群内一次多播可能先于接收 CTA
的 `arrive.expect_tx` 完成，此时逻辑事务量为负。RTX 5090 上用一个活跃线程执行
`init(1)` 后直接 `A0TX(64)`，`SYNCS.LD.64` 返回 `0x7ffff800081ffffe`。
位 21–41 的原始值为 64，对应逻辑事务量 −64。此时查询阶段 0 返回假，
随后一次 `A1TR(64)` 使查询返回真。[离线测试](../tests/test_mbarrier.cpp)
检查了这个共享字、阶段变化和两个计数边界。

- `SYNCS.EXCH.64`、`CAS.64` 和统一形式的 `LD.64` 在 warp 内执行一次。
  CAS 比较 URb 对，命中才写入 URc 对。所有位都保留，包括非屏障用途的普通交换字。
  也可以用 STS 放入初始化字，第一次屏障操作时读入屏障缓存。
- `SYNCS.ARRIVE` 对每个活跃线程执行，同址并发按 lane 序处理。A1TR、A1T0、A0T1、
  A0TR、A0TX 和 ART0 分别处理单次到达加预期事务、单次到达、单一事务、指定事务量、
  完成事务和指定到达次数。OPTOUT 同时减少后续阶段的期望到达数。TMASK 返回活动掩码，
  其他令牌只依赖高字，未规定的低字取零。RED 和 TCNT 不写令牌。
- `PHASECHK` 比较当前奇偶位和输入位 31。成功时只对相应 lane 建立 acquire。
  失败的 TRYWAIT 记录本 lane 所查的屏障和阶段。后续 `NANOSLEEP.SYNCS` 在阶段完成
  或休眠到期时恢复执行。调用者仍需再次检查谓词以获取完成时钟。参见
  [Hopper 的三指令序列](../../notes/sm90/instr/syncs.md) 和
  [PTX 的超时约定](https://docs.nvidia.com/cuda/parallel-thread-execution/index.html#parallel-synchronization-and-communication-instructions-mbarrier-test-wait-mbarrier-try-wait)。
  LD.WATCH 的监视副作用尚未建模。
- `SYNCS.LD` 读缓存中的活动字。普通 LDS 读共享内存后备字。CCTL.WB 和 WBALL 写回，
  IV 和 IVALL 同时驱逐。FLUSH 本身不把缓存写回普通共享内存。
- `LDGSTS` 的[复制目的地是本 CTA 的共享内存](https://docs.nvidia.com/cuda/parallel-thread-execution/index.html#data-movement-and-conversion-instructions-cp-async)。
  集群内可用裸偏移，也可带本 CTA 的 rank 高字节。外部 rank 和越界偏移仍报错。
- `ARRIVES.LDGSTSBAR` 按活跃线程数完成。普通 `cp.async.mbarrier.arrive` 对应
  A0T1 之后的 TRANSCNT，`.noinc` 对应直接消耗已有到达数的 ARVCNT。
  参见 [NVIDIA PTX 的异步到达规则](https://docs.nvidia.com/cuda/parallel-thread-execution/index.html#data-movement-and-conversion-instructions-cp-async-mbarrier-arrive)
  和 [Hopper ARRIVES 记录](../../notes/sm90/instr/arrives.md)。

越界、未对齐、未初始化、过量到达等情况会返回结构化故障。
[非法参数探针](../../tests/asm_construct/test_mbarrier.py) 在 `A0TR(64)` 后传入
`A0TX(0xffffffc0)`，下一次操作才报告错误。模型对超出范围的完成请求保留这一处理。
已驱逐的活动屏障应重新初始化后再用。

## 集群同步和远端共享内存

在三代目标的离线 ptxas 输出中，`mapa.shared::cluster` 用
`PRMT Rdst, Rrank, 0x654, Raddr` 合成地址。高 8 位为集群内 CTA rank，低 24 位为字节偏移。
显式映射地址的 rank 0 指向集群的首个 CTA。普通本地地址仍可直接用共享偏移。
`SYNCS.ARRIVE.RED` 允许显式映射，编译器为集群内的本地屏障也可带上当前 CTA 的 rank。

[集群执行器](../src/interpreter/common/cluster.cpp) 按
[PTX 集群屏障](https://docs.nvidia.com/cuda/parallel-thread-execution/index.html#parallel-synchronization-and-communication-instructions-barrier-cluster)
等待本 warp 中尚未退出的线程。UCGABAR_ARV 汇合后即可继续执行，UCGABAR_WAIT 等待
同一集群全部参与 warp 到达。最后一个到达者推进阶段，已退出的 lane 不再阻塞同伴。
上一阶段完成后，各 warp 可独立通过 WAIT。GET 和 SET 的硬件令牌布局未知，模型只保留
每个 warp 可读写的 32 位令牌，每个完成阶段加一。SYNCALL 暂时沿用普通到达行为。

ptxas 13.1.115 在默认到达前发射 MEMBAR、ERRBAR 和 CGAERRBAR，relaxed 到达时省略这组指令。
模型以 CGAERRBAR 标记下一次到达的 release，WAIT 获取到达时的快照。到达与等待之间的
写入，以及未另行等待的异步传输，不受这个同步点保护。

[STAS](../../notes/sm90/instr/stas.md) 和 [REDAS](../../notes/sm90/instr/redas.md)
按 lane 取地址对。低字指向共享数据，高字指向同一 CTA 的事务屏障。STAS 写入 4、8 或 16 字节。
REDAS 使用 U32、S32 或 U64 整数原子归约，64 位只支持加法。两者完成时按字节数通知屏障。
SM90、SM100、SM120 的 ptxas 都能生成 Ra 寄存器对。Ra32 加统一基址对和位移的组合
按操作数宽度推断，仍需真机验证。目标范围依据
[PTX 异步存储](https://docs.nvidia.com/cuda/parallel-thread-execution/index.html#data-movement-and-conversion-instructions-st-async)
与[异步归约](https://docs.nvidia.com/cuda/parallel-thread-execution/index.html#parallel-synchronization-and-communication-instructions-red-async)
限制，REDAS 要求目标位于另一 CTA。

## 批量引擎

[执行器](../src/interpreter/common/tma.cpp) 将线性和张量命令展开成字节范围，
先检查窗口和目标屏障，再通过 MemoryService 执行。统一命令由第一个活跃 lane 代表发射。

竞态检测按同一命令、同一拥有者、同一方向连续提交的字节区间记账。掩码空洞、
步幅和地址回绕会切断区间。原子归约保留操作数的完整边界，DSM 复制保留源和
目的的访问顺序。调试器和缓存事件仍按元素记录。单 CTA 非协作网格可以在提交时
直接更新竞态检测器，无需保留整个 kernel 的访问历史。跨 CTA 访问按发射或确定的
CTA 顺序重放，保证同步事件和对应的数据访问一起参与检测。

| 形式 | 模型行为 |
| --- | --- |
| UBLKCP.S.G | 从全局内存向共享内存传输。URb 和 URb+1 分别提供共享基址和屏障地址，屏障位于偏移零也有效 |
| UBLKCP.S.S | 从本 CTA 的共享内存复制到同一集群内另一个 CTA，目标屏障按字节完成事务。普通写入会和无序的读写冲突 |
| UBLKCP.G.S | 从共享内存写回全局内存。掩码形式的 URc 高 16 位按每 16 字节重复，禁用的字节不修改，也不记入竞态范围 |
| UBLKRED.G.S | 共享源逐元素归约到全局内存。整数和浮点类型保留到内存服务和互联接口 |
| UBLKRED.S.S | 本 CTA 的共享源归约到目标 CTA 共享内存，按目标屏障完成事务 |
| UTMALDG、UTMASTG、UTMAREDG | 通过描述符和坐标块展开载入、写回或归约。载入共享块后完成相应字节数的屏障事务 |
| UTMACMDFLUSH | 按 warp 提交存储组，使用 rd 计分板。由普通 req 或 DEPBAR 等待 |
| UBLKPF、UTMAPF、UTMACCTL | 作为预取和缓存提示处理。当前每次重新读取描述符，未模拟缓存命中变化 |

线性命令的 URc 低 16 位以 16 字节为单位，源、目的都需对齐到 16 字节。多播使用非空 CTA
rank 掩码，越界 rank 和非驻留目标会返回错误。通过 `global_mapped` 对传输范围和
描述符预检，连续段优先整体查询，跨映射边界时退回逐个元素检查。
[PTX 批量复制](https://docs.nvidia.com/cuda/parallel-thread-execution/index.html#data-movement-and-conversion-instructions-cp-async-bulk)
规定了字节掩码行为。SASS 侧可对照 [UBLKCP](../../tests/asm_construct/test_ublkcp.py)
和 [UBLKRED](../../tests/asm_construct/test_ublkred.py) 的硬件探针。

共享到共享复制遵循 [PTX 的目标 CTA 和完成约束](https://docs.nvidia.com/cuda/parallel-thread-execution/index.html#data-movement-and-conversion-instructions-cp-async-bulk)。
三代 `ptxas` 均把本地源放在 URa，映射后的目标与完成屏障分别放在 URb 和 URb+1。
URc 以 16 字节为单位。该传输只通过目标屏障完成，`UTMACMDFLUSH` 不提交它。
可用 [memory_order.py](../tests/memory_order.py) 的 `peer_copy` 对照两端各发 32 字节的
编译结果。测试比较等待后读取和提前读取的竞争范围。此处的证据是 PTX、编译器产物与
CPU 回放。

对 UBLKRED.S.S，较早的 [Hopper 笔记](../../notes/sm90/instr/ublkred.md) 把 URc 标成屏障。
当前模型按 SM100a 的 ptxas 输出使用 URb+1 作为屏障、URc 作为长度。
可用下列 PTX 核分别传入目标、源和屏障，再以 `ptxas -arch=sm_100a probe.ptx -o probe.cubin`
及 `cuobjdump -sass probe.cubin` 检查三个参数的寄存器去向。向 SM90 外推仍待硬件确认。

```ptx
.version 8.8
.target sm_100a
.address_size 64
.visible .entry bulk_ss(.param .u32 dst, .param .u32 src, .param .u32 bar) {
    .reg .u32 %r<3>;
    ld.param.u32 %r0, [dst];
    ld.param.u32 %r1, [src];
    ld.param.u32 %r2, [bar];
    cp.reduce.async.bulk.shared::cluster.shared::cta.mbarrier::complete_tx::bytes.add.u32
        [%r0], [%r1], 192, [%r2];
    ret;
}
```

[归约操作](../src/interpreter/common/tma_reduce.hpp) 对 U32 支持加、最小、最大、带边界的
增减、按位与或异或，对 S32、U64 去掉增减，对 S64 支持最小和最大。F16、BF16 支持加、
最小和最大，F32、F32.FTZ 和 F64 支持加。
[SM90 的单源对照](../tools/h800/transfers.py)用一条 `UBLKRED.G.S` 把 128 字节
共享块归约到单独的全局初值，提交并等待后比较完整结果。U32 ADD、B32 XOR、S32 MIN、
F16/BF16/F32/F64 ADD、F16 MIN 和 BF16 MAX 共九项均匹配。未覆盖 F32.FTZ、
全部 NaN 载荷、特殊舍入或并发贡献者间的顺序。

### 多播复制

[PTX 批量复制](https://docs.nvidia.com/cuda/parallel-thread-execution/index.html#data-movement-and-conversion-instructions-cp-async-bulk)
以掩码位选择集群内的目标 CTA。每个目标在相同的共享内存偏移接收数据，
各自在本地的同一屏障偏移完成字节事务。发送方可以不在掩码中。模拟器对所有目标
先检查 rank、地址和屏障，再发出传输。空掩码按参数错误处理。

SM90 和 SM100 的 ptxas 会发出 `UBLKCP.S.G.MULTICAST` 或
`UTMALDG.*.MULTICAST`。SM120 上的
[GB202 原生 UBLKCP 探针](../../notes/sm120/instr/ublkcp.md) 记录到非法指令。
模拟器仍拒绝 SM120 上手写的两类原生多播变体。其中 `UTMALDG` 这一限制
尚待单独实测。SM120 上的 CUDA 13.1 和 13.4 对单 CTA 且掩码为 1 的情形
可走普通复制分支，其他情形通过 `CALL.ABS.NOINC` 调用设备辅助函数。
`-pic=true` 的样本经 c[4] 取地址，`-pic=false` 用 ABS55 直接调用。

| SM120 外部符号 | 参数位置 |
| --- | --- |
| `__cuda_syscall_cp_async_bulk_multicast` | R4:R5 为共享目的，R6:R7 为全局源，R8 为字节数，R9 为掩码，R10:R11 为屏障 |
| `__cuda_syscall_cp_async_bulk_tensor_Nd_tile_multicast` | N 为 1 到 5。R4:R5 为共享目的，R6:R7 为描述符地址，R8 起为 N 个坐标，R13 为掩码，R14:R15 为屏障 |
| `__cuda_syscall_cp_async_bulk_tensor_Nd_im2col_multicast` | N 为 3 到 5。另从 R1 指向的本线程栈帧读取 N−2 个连续 u16 空间偏移，按 16、8 或 5 位重新打包 |

以上是编译器样本的调用约定。共享地址按零扩展的 32 位处理，缓存策略参数
不影响复制数值。每个调用 lane 发出独立命令，复用原生的描述符、内存和同步逻辑。
错误仍指向调用处的 `CALL`。竞态报告用 `CALL.BULK` 标记批量引擎的访问，
返回后仍需等待 mbarrier。其余 `CALL` 保留同步语义。
[机制说明](MECHANISM.md) 中的传输时间为模型估计。未对硬件辅助函数内部的代码、
异常和延迟做真机测量。

```sh
python3 semu/tests/ptx_multicast.py --cli semu/build/cli/semu \
  --ptxas /usr/local/cuda-13.4/bin/ptxas --keep /tmp/semu-multicast
```

[离线测试](../tests/ptx_multicast.py) 覆盖单 CTA、远端单目标、稀疏掩码、
三维集群和 L2 提示，并检查未选目标完整保留各自的哨兵值。SM90 和 SM100
测至 16 个 CTA，SM120 测至 8 个并检查超过上限的诊断。两套 ptxas 各生成
207 个正向用例、26 个拒绝用例，三模式分别核对。另由
[memory_order.py](../tests/memory_order.py) 检查缺少跨 CTA 同步时的竞态报告。

## 张量映射

[解析器](../src/tensor/tensor_map.cpp) 按 [驱动描述符布局](../../notes/sm90/arch/cutensormap.md)
读取 128 字节对象，要求描述符地址对齐到 64 字节。物理路径 `expand_tma_tile` 使用驱动维序，
第 0 维连续。其余维使用以字节计的全局步长。每维按元素步长遍历 box，越界读取默认补零，
越界写回跳过，地址溢出和共享范围错误单独报告。旧分析接口 `expand_tile` 保留最外维优先的约定。

当前支持 1–5 维非交织 tiled 描述符及标准 16 字节原子的 32/64/128 字节
swizzle。swizzle 计算包含共享基址，启用时要求 128 字节对齐。
GATHER4 与 SCATTER4 使用 2D 单行 box，坐标依次为列和四个行号。
参见 [NVIDIA PTX 的 Tensor Memory Access 规则](https://docs.nvidia.com/cuda/parallel-thread-execution/index.html#tensor-memory-access)
和 [Hopper TMA 屏障记录](../../notes/sm90/arch/tma_mbarrier.md)。

标准 IM2COL 和写回用的 IM2COL_NO_OFFS 支持 3–5 维。第 0 维为通道，接着是 W、H、D 中
适用的维度，最后一维为批次。每次读取描述符指定的通道数和像素数。沿 W 优先推进滤波器基址，
越过像素框的上界后回绕并向下一维进位。URc 的低 16 位按维数分别拆成 16、8 或 5 位无符号
偏移，只作用于采样坐标。像素框使用 w14 的有符号偏移。布局依据
[CUDA 驱动接口](https://docs.nvidia.com/cuda/cuda-driver-api/group__CUDA__TENSOR__MEMORY.html)
和 [PTX 的 im2col 描述](https://docs.nvidia.com/cuda/parallel-thread-execution/index.html#im2col-mode)。

UTMALDG 的多播掩码位于 URc 高 16 位。普通多播在每个接收者的共享内存上分别通知屏障。
SM100 的 2CTA 允许配对的另一 CTA 接收屏障通知。多播时目标 CTA 的 rank 与屏障 rank
奇偶性决定每份数据的接收者和通知者。实现先发布数据，再更新屏障阶段。参见
[PTX 张量批量复制](https://docs.nvidia.com/cuda/parallel-thread-execution/index.html#data-movement-and-conversion-instructions-cp-async-bulk-tensor)。

### 宽 IM2COL

SM100、SM120 可执行 `UTMALDG.W`，SM100 还可执行 `UTMALDG.W128`。
驱动为两种模式设置相同的 IM2COL 标记，解释器依靠指令选择布局。
5 维描述符的 w14 仍然是两个有符号 16 位 W 边界。URc 的低 11 位给出
`wHalo`，接着 5 位为 `wOffset`。像素按 W、批次推进，H 和 D 保持不变。
宽模式要求无交织，使用 64B、128B 或 128B_ATOM_32B 置换。每个像素占一行，
仅搬运指定的通道。未写入区域保持原值，也不计入屏障完成字节数。

[回放用例](../tests/tma_im2col.py) 包括 GB202 上 7 组单 CTA 读回，覆盖左侧越界、
步长 2、批次切换以及补充像素。另按
[PTX 的 W128 规则](https://docs.nvidia.com/cuda/parallel-thread-execution/index.html#im2col-w-im2col-no-offs-w-and-im2col-w-128-modes)
测试 SM100 的 4 组 32 像素及各组的重叠区。W128 尚无真机比对。
CUDA 13.1 的 ptxas 不接受 `.im2col_no_offs::w` 写回，未推定其 SASS 编码。

### 交织布局

[PTX 的交织布局](https://docs.nvidia.com/cuda/parallel-thread-execution/index.html#interleave-layout)
把连续通道分成 16 或 32 字节的切片。3–5 维 tiled 和标准 IM2COL 都支持这种布局。
在驱动维序 `W[,H[,D]],C/slice,N` 中，第 0 维按切片推进，允许非单位步长。
一次命令固定在倒数第二维指定的切片，IM2COL 也只在遍历空间维后推进到下一批次。
32 字节切片采用 32 字节 swizzle 时仍以 16 字节为单位重排。

GB202 测量覆盖三到五维 tiled、三维 IM2COL、非零坐标和宽度方向步长 2。
[回归测试](../tests/test_tensor_map.cpp) 保留了测得的起始字序列。三种目标均按这些布局
回放，SM90 和 SM100 的交织路径尚未在真机独立核对。

### Blackwell 的亚字节格式与扩展 swizzle

[PTX 的亚字节格式](https://docs.nvidia.com/cuda/parallel-thread-execution/index.html#tensor-data-type)
按方向解释每次传输。下表的字节数均对应 16 个逻辑元素。全局内存字节数决定屏障的事务计数，
共享内存的布局决定数据和空隙的位置。

| 描述符代码 | PTX 类型 | 全局字节 | 共享字节 | 方向及处理 |
| --- | --- | ---: | ---: | --- |
| 11 | `b4x16` | 8 | 8 | 双向，按字节复制 |
| 12 | `b4x16_p64` | 8 | 16 | 加载，保留尾部 8 字节 |
| 13 | `b6x16_p32` | 12 | 16 | 加载，保留尾部 4 字节 |
| 13 | `b6p2x16` | 12 | 16 | 写回，每个源字节取低 6 位并连续打包 |

PTX 没有规定填充区的值。GB202 预填 `0xdd` 后这些位置保持不变。8 行、每行 128
个元素的 U4 和 U6 分别在期望 512 和 768 字节时完成，期望 1024 字节的负例没有完成。
`128B_ATOM_32B` 以 32 字节为单位重排，`FLIP_8B` 在奇数行交换相邻的 8 字节，
只支持加载。GB202 的 `128B_ATOM_64B` 写回按 64 字节重排，加载实测出错 715。
SM100 的扩展布局按 [PTX 的 swizzle 规则](https://docs.nvidia.com/cuda/parallel-thread-execution/index.html#swizzling-modes)
模拟，尚无 B200 真机证据。[离线布局回归](../tests/tma_layout.py) 检查两个目标的
加载、写回、填充和端到端屏障等待。

### 浮点载入和越界填充

[CUDA 张量映射 API](https://docs.nvidia.com/cuda/cuda-driver-api/cuda_driver_api/group__CUDA__TENSOR__MEMORY.html)
的 `NAN_REQUEST_ZERO_FMA` 在共享内存产生重复的 `0x7ff7` 半字，包含 FP32 和 FP64。
TFLOAT32 和 TFLOAT32_FTZ 只转换有效的载入元素，采用最近偶数舍入，NaN 转为
`0x7fffe000`。TFLOAT32_FTZ 载入仍保留舍入后的次正规数。普通写回保留原位。

[原始字回归](../tests/tma_float.py) 使用 128 字节的有效行和越界行。GB202 和
[B200](../../notes/sm100/data/b200/README.md) 均实测了 7 种浮点类型的加载和写回。
[SM90 诊断通道](H800.md)也核对了同组 14 项，全部匹配。检测前使用驱动
`cuTensorMapEncodeTiled` 对重定位后的 128 字节描述符逐字节复核。
H100 单独复测了 FP16、FP64 和 TFLOAT32_FTZ 的加载，完整内存映像一致。可按需执行
`python -m modal run semu/tests/h100_smoke.py --out /tmp/new-tma-run --tma` 复测三次
H100 加载。普通 CTest 只调用离线编译器和模拟器。

## 时间和同步

精确及性能模式在发射中完成传输和屏障通知。[机制模式](MECHANISM.md) 为每个目标 CTA
分别维护[完成队列](../src/exec/mechanism_shared.hpp)，完成时先写共享字节再通知屏障。
`stale` 策略延迟复制结果，远端共享归约对
完成时刻的值执行原子更新。
全局存储和归约仍在发射时更新目的，源范围保持在途直至模拟释放。
提前读取、覆写共享范围和重用忙屏障都可触发诊断。传输时间是可替换的估计值。

[竞态检测器](../src/memory/race_detector.cpp) 按屏障所属 CTA 和字节偏移维护每个阶段的
时钟快照。成功等待只能观察已完成阶段。重新初始化和驱逐会清除旧快照。跨 CTA 访问将
发射者与共享内存所属者分开记账。LDGSTS、批量存储和绑定屏障的批量载入各有独立的
完成时钟。ARRIVES 只发布之前的 LDGSTS，不能顺带发布同一线程的普通 STS。
LDGDEPBAR 和 UTMACMDFLUSH 在提交时记录快照，部分等待逐个取回对应的完成组。
同一 lane 自己发起的异步操作也需要等待。普通读取与未完成的异步源读取分开记录，
以便识别过早覆盖源地址的写操作。
设备代理、异步副作用的完整顺序规则和多机互联尚未实现。

相同值的并发写仍属于 WAW。以四 warp 的 Triton histogram 为例，各 warp 的 lane i
都用 STS 清零第 i 个桶。后续 BAR.SYNC 可以保护下一轮读取，无法为此前的各次清零
建立先后关系。检测器按上一次写入记录冲突，两个 CTA 各 32 个桶，每桶记录 3 次，
共 192 次。将地址索引从 lane 号换为块内线程号后，写入互不重叠，报告数为零。

[异步解释器测试](../tests/test_async.cpp)、[集群指令测试](../tests/test_cluster_ops.cpp)
和[竞态测试](../tests/test_race.cpp)
覆盖三代架构的控制字、活动掩码、失败轮询、晚到事务、早读、源覆盖、重用冲突和目标域隔离。
这些 CPU 回归验证实现内部的一致性。后续真机差分仍需覆盖描述符变体、跨 CTA 传输和归约位模式。
