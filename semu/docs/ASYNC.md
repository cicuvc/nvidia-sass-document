# 异步内存和事务屏障

[派发表](../src/interpreter/common/async_ops.inc) 连接 SM90、SM100 和 SM120 上各自可解码的变体。
本页描述 CPU 执行器的行为，以及模型保留的假设。
按 [semu 的验证约束](../AGENTS.md)，UTMALDG、UTMASTG、UTMAREDG 在冻结的能力表中
仍为 `decode-only`。下面可执行的 TMA 路径属于实验实现，本次没有新增 GPU 数值验证。

## 屏障状态

[状态编码](../include/semu/tensor/mbarrier.hpp) 采用 64 位共享字，低位保留，
位 1–20 是下一阶段期望到达次数的补码，位 21–41 是待完成事务量的补码，
位 42 是锁定位，位 43–62 是当前阶段待到达次数的补码，位 63 是阶段奇偶位。
只有待到达次数和事务量都归零时才翻转阶段并重装计数。
[状态探针](../../tests/asm_construct/test_mbarrier_state.py) 和
[SYNCS 探针](../../tests/asm_construct/test_syncs_variants.py) 给出了共享字与谓词的真机样本。

- `SYNCS.EXCH.64`、`CAS.64` 和统一形式的 `LD.64` 在 warp 内执行一次。
  CAS 比较 URb 对，命中才写入 URc 对。所有位都保留，包括非屏障用途的普通交换字。
  也可以用 STS 放入初始化字，第一次屏障操作时读入屏障缓存。
- `SYNCS.ARRIVE` 对每个活跃线程执行，同址并发按 lane 序处理。A1TR、A1T0、A0T1、
  A0TR、A0TX 和 ART0 分别处理单次到达加预期事务、单次到达、单一事务、指定事务量、
  完成事务和指定到达次数。OPTOUT 同时减少后续阶段的期望到达数。TMASK 返回活动掩码，
  其他令牌只依赖高字，未规定的低字取零。RED 和 TCNT 不写令牌。
- `PHASECHK` 比较当前奇偶位和输入位 31。成功时只对相应 lane 建立 acquire。
  WAIT 和 TRYWAIT 的超时及硬件休眠细节尚未建模。LD.WATCH 的监视副作用也未建模。
- `SYNCS.LD` 读缓存中的活动字。普通 LDS 读共享内存后备字。CCTL.WB 和 WBALL 写回，
  IV 和 IVALL 同时驱逐。FLUSH 本身不把缓存写回普通共享内存。
- `ARRIVES.LDGSTSBAR` 按活跃线程数完成。普通 `cp.async.mbarrier.arrive` 对应
  A0T1 之后的 TRANSCNT，`.noinc` 对应直接消耗已有到达数的 ARVCNT。
  参见 [NVIDIA PTX 的异步到达规则](https://docs.nvidia.com/cuda/parallel-thread-execution/index.html#data-movement-and-conversion-instructions-cp-async-mbarrier-arrive)
  和 [Hopper ARRIVES 记录](../../notes/sm90/instr/arrives.md)。

越界、未对齐、未初始化、过量到达等情况会返回结构化故障。完成事务量过多时先毒化屏障，
下一次操作才报告错误。异步完成时发生的非法计数也可能到下次访问才可见。
已驱逐的活动屏障应重新初始化后再用。

## 批量引擎

[执行器](../src/interpreter/common/tma.cpp) 将线性和张量命令展开成字节范围，
先检查窗口和目标屏障，再通过 MemoryService 执行。统一命令由第一个活跃 lane 代表发射。

| 形式 | 模型行为 |
| --- | --- |
| UBLKCP.S.G | 从全局内存向共享内存传输。URb 和 URb+1 分别提供共享基址和屏障地址，屏障位于偏移零也有效 |
| UBLKCP.G.S | 从共享内存写回全局内存。掩码形式的 URc 高 16 位按每 16 字节重复，禁用的字节不修改，也不记入竞态范围 |
| UBLKRED.G.S | 共享源逐元素归约到全局内存。整数走原子操作，浮点用相应位宽的 CAS 重试 |
| UBLKRED.S.S | 本 CTA 的共享源归约到目标 CTA 共享内存，按目标屏障完成事务。仅支持整数路径 |
| UTMALDG、UTMASTG、UTMAREDG | 通过描述符和坐标块展开载入、写回或归约。载入共享块后完成相应字节数的屏障事务 |
| UTMACMDFLUSH | 按 warp 提交存储组，使用 rd 计分板。由普通 req 或 DEPBAR 等待 |
| UBLKPF、UTMAPF、UTMACCTL | 作为预取和缓存提示处理。当前每次重新读取描述符，未模拟缓存命中变化 |

线性命令的 URc 低 16 位以 16 字节为单位，源、目的都需对齐到 16 字节。多播使用非空 CTA
rank 掩码，每个接收者的本地屏障分别完成。SM120 多播和非驻留目标会返回错误。
[PTX 批量复制](https://docs.nvidia.com/cuda/parallel-thread-execution/index.html#data-movement-and-conversion-instructions-cp-async-bulk)
规定了字节掩码行为。SASS 侧可对照 [UBLKCP](../../tests/asm_construct/test_ublkcp.py)
和 [UBLKRED](../../tests/asm_construct/test_ublkred.py) 的硬件探针。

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
最小和最大，F32、F32.FTZ 和 F64 支持加。浮点 NaN 载荷、特殊舍入和并发归约次序仍需差分验证。

## 张量映射

[解析器](../src/tensor/tensor_map.cpp) 按 [驱动描述符布局](../../notes/sm90/arch/cutensormap.md)
读取 128 字节对象，要求描述符地址对齐到 64 字节。物理路径 `expand_tma_tile` 使用驱动维序，
第 0 维连续。其余维使用以字节计的全局步长。每维按元素步长遍历 box，越界读取补零，
越界写回跳过，地址溢出和共享范围错误单独报告。旧分析接口 `expand_tile` 保留最外维优先的约定。

当前支持 1–5 维、非交织、逐字节寻址的 tiled 描述符及标准 16 字节原子的 32/64/128 字节
swizzle。swizzle 计算包含共享基址，启用时要求 128 字节对齐。
GATHER4 与 SCATTER4 使用 2D 单行 box，坐标依次为列和四个行号。
参见 [NVIDIA PTX 的 Tensor Memory Access 规则](https://docs.nvidia.com/cuda/parallel-thread-execution/index.html#tensor-memory-access)
和 [Hopper TMA 屏障记录](../../notes/sm90/arch/tma_mbarrier.md)。
im2col、交织、紧凑 U4/U6、扩展原子宽度 swizzle、特殊浮点越界填充值、TF32 转换和双 CTA
发射尚未支持。

## 时间和同步

精确及性能模式在发射中完成传输和屏障通知。[机制模式](MECHANISM.md) 为每个目标 CTA
分别排队，完成时先写共享字节再通知屏障。`stale` 策略延迟复制结果。
全局存储和归约仍在发射时更新目的，源范围保持在途直至模拟释放。
提前读取、覆写共享范围和重用忙屏障都可触发诊断。传输时间是可替换的估计值。

[竞态检测器](../src/memory/race_detector.cpp) 按屏障所属 CTA 和字节偏移维护每个阶段的
时钟快照。成功等待只能观察已完成阶段。重新初始化和驱逐会清除旧快照。跨 CTA 访问将
发射者与共享内存所属者分开记账。LDGSTS、批量存储和绑定屏障的批量载入各有独立的
完成时钟。ARRIVES 只发布之前的 LDGSTS，不能顺带发布同一线程的普通 STS。
LDGDEPBAR 和 UTMACMDFLUSH 在提交时记录快照，部分等待逐个取回对应的完成组。
设备代理、异步副作用的完整顺序规则和多机互联尚未实现。

[异步解释器测试](../tests/test_async.cpp) 和[竞态测试](../tests/test_race.cpp)
覆盖三代架构的控制字、活动掩码、失败轮询、晚到事务、早读、源覆盖、重用冲突和目标域隔离。
这些 CPU 回归验证实现内部的一致性。后续真机差分仍需覆盖描述符变体、跨 CTA 传输和归约位模式。
