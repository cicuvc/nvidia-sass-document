# semu 性能模式与 32 路向量后端

`--fast` 默认使用 SIMD。普通 CPU 构建无 LLVM 依赖。选择 `--fast-backend=scalar` 可在保留相同浮点策略的条件下对照逐指令解释器。启用 LLVM 后，`--fast-backend=llvm` 将支持的算术块编译为本机代码。常量和全局访存仍由 C++ 调用 `MemoryService`。只运行一次的小内核通常适合默认 SIMD，长循环或同进程重复 launch 才有机会摊薄编译时间。

## 执行边界

- `fast::Program` 在 launch 时从解码结果创建不可变执行计划，同一 launch 的 worker 共享。每个 CPU 执行线程在栈上使用自己的临时寄存器块，每个寄存器是 32 个 32 位元素，谓词是 32 位掩码。只读入先读后写的寄存器，每个改动的寄存器只写回一次。完整 warp 的直线块按寄存器顺序回写，一次调度内的 PC 在退出快速路径时统一更新。带条件写的目的寄存器保留未执行 lane 的原值。读高低寄存器对时先读完源，支持目的与源重叠。
- 最大块长为 128 条 SASS。直接分支的目标、控制流、访存以及不能安全合并的指令通常会分块。单条算术也可以独立成块。无条件执行的 ISETP、FSETP 和 LOP3.LUT 每条可产生一个谓词。块内直接传递 32 位掩码及其在活跃 lane 内的反码，多次覆盖同一谓词只写回最终值。LLVM 在浮点检查通过后才提交结果，以便失败时从原掩码重试。LLVM 的浮点计数使用块入口掩码，若浮点指令以块内新计算的谓词作为执行守卫，从该指令另起一块。ISETP 和 FSETP 分别支持 8 种与 16 种比较条件，先读取旧谓词再执行 AND、OR 或 XOR。LOP3.LUT 支持在保留 GPR 结果的同时，将非零测试结果与原来的输入谓词做 OR 或 PAND，再写回 Pu。部分 warp 只回写活跃 lane。如果同一 warp 的其他 PC 组也可运行，或剩余指令额度不足整个块，解释器逐条执行。单步、轨迹、L1TEX、L2 和 race 检查避免批量执行。单独开启热点采集时保留快速路径，按成功执行的连续指令或完整循环迭代还原各 PC 的动态次数。正确性模式和机制模式不走这些快速路径。
- 同一 warp 只有一个可运行 PC 时，相邻的常量读取、`S2R` 坐标读取、算术块、普通全局访存和本地访存可在一次调度中执行，合计最多 128 条。当整个 PC 组都未通过守卫谓词时，直接跳过该组的 EXIT 或 BRA。只要一条 lane 通过，仍由公共控制流处理器执行。遇到不能快速执行的操作时，保留此前已完成的写入并从该操作重新进入逐条解释。直接的 `S2R SR_TID.{X,Y,Z}`、`SR_CTAID.{X,Y,Z}`、`SR_LANEID` 和 `S2UR SR_CTAID.{X,Y,Z}` 从当前 launch 计算，支持跨行 warp 和 `SETCTAID` 覆写。无 cluster 时，`S2UR SR_CgaCtaId` 返回 0。实际 cluster 的 rank 始终由通用处理器计算。
- 常见的统一地址计算在生成执行计划时解析操作数，运行时每个 warp 只计算一次。支持无条件的 UMOV、UIADD3、UIADD3.64、UIMAD、UIMAD.WIDE、ULEA.LO、ULEA.HI.X 和立即数 USHF.L.LO/R.HI。ULEA 允许低字输出 UP 进位，高字消费 UP 或其反码。UIADD3、UIMAD 的进位输出以及输入修饰、隐式常量访存等变体保留逐条执行。64 位加数在写回前完整读出，允许寄存器对原地更新。CTA 已记录 mbarrier 时，上述统一地址指令和 `S2UR SR_CgaCtaId` 各占一次独立调度，让正在轮询的其他 warp 有机会执行。
- 无条件的 USGXT、丢弃 UP 输出的 ULOP3.LUT、丢弃 P 输出的 R2UR 和 REDUX.SUM 也可预解码。R2UR 读取参与执行的第一个 lane，REDUX.SUM 将参与 lane 的整数相加并保留低 32 位。这两条指令从 GPR 取数，会阻止跨 warp 复用单写入线程的计算。上述指令只写 UR，不增加向量指令计数。
- [ULOP3 探针](../../tests/asm_construct/test_ulop3.py) 的注释将其与 LOP3 的输入顺序描述为相反。按打印的 SASS 源操作数 A、B、C，两份探针的参考代码实际都使用 `(A << 2) | (B << 1) | C`。回归将 A、B、C 分别设为重复的字节 `f0`、`cc`、`aa`，遍历全部 256 个真值表，独立检查每个输出字节等于表值。
- LDL、LDL.LU 和 STL 支持 1、2、4、8、16 字节、寄存器与统一基址、R1 栈指针的正负位移和原始字节偏移。每个 lane 独立映射 24 位窗口，按映射后的偏移检查越界与对齐。整组地址全部有效后才分配尚未使用的 lane 存储。完整 warp 的 32 个栈指针相同且所有窗口均已分配、大小一致时，只需校验一次偏移。故障按原顺序重放，保留先前已成功的写入。SETLMEMBASE 重定向的条带、cluster 和 fabric 使用公共处理器。CTA 已记录 mbarrier 时，每条本地访存占一次调度。
- 普通 LDS、STS 各占一次独立调度，支持 1、2、4、8、16 字节访问、按 lane 缩放的地址、统一寄存器基址和有符号位移。整组活跃地址先通过对齐和共享窗口检查，遵守每个 warp 的 USETSHMSZ 上界。随后按 lane 顺序读取或写入，保留同地址广播与冲突写的处理顺序。任何地址无效时，逐条处理器从原状态执行并报告故障，保留出错 lane 之前的写入。
- `LDSM.16` 和 `STSM.16` 同样各占一次调度。完整 warp 可传送 1、2 或 4 个 8×8 矩阵，支持 M88 和 MT88。先从每组 8 个 lane 读取全部行地址并检查窗口及 16 字节对齐，再访问数据。目标寄存器可以覆盖地址，重复行的写入仍按矩阵、lane、半字顺序提交。共享访存遇到 cluster、fabric 回调、mbarrier、指令跟踪、L1TEX、L2 或竞争观察时走通用路径。
- 性能模式的 `LDGSTS` 立即写入共享内存。完整 warp 采用普通弱序访问、所有源谓词均为真时，可通过 `MemoryService::global_indexed_transfer` 读取 32 个元素。预检源数据范围、自然对齐和目标窗口后，按 lane 顺序写入共享内存并记录每个 lane 的复制宽度。目标地址重复时保留相同的写入顺序。部分活跃、源谓词补零、越界、非默认描述符、fabric、cluster、协作网格和开启观察的访问仍逐 lane 执行。
- `LDGDEPBAR` 封组后，数据已可读，等待计数仍然可见。每次调度至多执行一个不依赖当前组的直线块或一条独立指令。将整个块的 `req` 位与 CTA 中尚有复制组的 scoreboard 比较，包含 NOP 和被谓词关闭的指令。任何匹配都交给通用处理器逐 warp 等待。此时循环和普通 LDG、STG、LDL、STL 不进入批量执行，cluster、协作网格和 fabric 保留单条分派。已有 mbarrier 时只允许单条非共享操作，为轮询的 warp 保留调度机会。回归覆盖等待前后的指令额度耗尽、未封组和封组后未等待的复制。
- 如果直接回跳只包围可向量化的纯算术和有限的计数、比较操作，后端最多连续执行 64 次迭代再让出调度。支持 SM90 常见的 ISETP 加条件 BRA，以及 SM100 和 SM120 常见的 UIADD3、UISETP 加 BRA.U。每次迭代更新循环携带的谓词，首次分歧时按 lane 写回 PC。自动展开的循环可能在算术之间穿插计数和比较。只有在旧计数值没有提前被读、谓词未被后续算术使用、比较的源不会被覆写时才调整它们的执行顺序。
- 若统一计数器与算术体互不依赖，先确定这一批的迭代数。LLVM 用向量 PHI 节点传递每轮写入并在下一轮读取的寄存器。完全重复的展开序列也可合并成同一个循环体，最多匹配 16 条指令组成的周期。内建 AVX2 路径将单累加器的 FP32 加、乘、乘加保留在 YMM 寄存器中。浮点异常检查覆盖每轮中间结果，任何活跃 lane 触发回退都会从该批原始输入重算。
- SHFL 使用经过执行守卫过滤的源掩码。越过边界或源 lane 未参与时沿用通用路径的本 lane 值。全部源在写回前读取，允许原地洗牌。VOTE 直接将输入谓词与执行掩码按位与，按 lane 广播其位图。需要返回谓词、动态索引、分段或非标准边界时继续逐条解释。
- 性能模式只将操作数和副作用明确的指令转为向量代码。当前覆盖常见 MOV/MOV32I、IADD/IADD.64、IADD3、32 位无饱和 VIADD、32 位 IMNMX 和 VIMNMX、IMAD（含 .WIDE/.HI）、LEA.LO、LEA.HI 和 LEA.HI.X、IABS、LOP3.LUT、SEL、ISETP、FSETP、SHF.L.LO 和 SHF.R.HI 的常量移位、PRMT 的常量和逐 lane 动态字节选择与符号扩展、无分段 SHFL.IDX/UP/DOWN/BFLY 的立即数交换、只返回投票位图的 VOTE、常量宽度 SGXT、POPC、FSEL、FADD、FMUL、FFMA、成对寄存器的 DADD/DMUL/DFMA、I2F/I2FP 的 S32/U32 到 F32 近偶舍入、F2I.S32.F32.TRUNC（含 NTZ），以及 HADD2.F32 的半精度扩展、F2F.BF16.F32 和 F2FP.PACK_AB 的 FP16/BF16 舍入到最近偶数。64 位加法及 IMAD 的输出进位、受守卫控制的谓词写入和隐式常量内存引用等复杂变体交回公共处理器。
- 32 位 IADD、IADD3 及其 `.X` 形式先读取全部进位输入，再写回寄存器和谓词。普通减法把减数逐位取反后加一，即使减数为 0 也保留进位。IADD3 的两次加法只要有一次进位就置 Pu，两次都有进位才置 Pv。可移植实现用 64 位无符号和计算，AVX2 和 LLVM 按两次 32 位加法处理。低字 IMAD.X 先按指令选择是否逐位取反加数，再将乘积、加数和 Pp 输入相加，保留结果低 32 位。`.HI.X` 和 `.WIDE.X` 仍由通用处理器读取完整的寄存器对。
- 普通 LEA 先截断低字移位，再与基址相加。无守卫时可以同时写回目标寄存器和进位谓词。高字 LEA.HI.X 和 LEA.HI.X.SX32 可从该谓词或其反码取进位，分别使用显式高字或有符号扩展。不带 .X 的高字形式使用零进位。带源修饰、低字输入进位或高字输出进位时仍逐条解释。
- 32 位 IMNMX 和 VIMNMX 在 S32 和 U32 下按各 lane 的谓词选择最小值或最大值，常量 PT 和 !PT 分别选择最小和最大。带额外谓词输出、源修饰、RELU、64 位或打包子字的形式保留逐条执行。
- `F2FP.SATFINITE.E4M3.F32.PACK_AB_MERGE_C` 和对应的 E5M2 三寄存器形式使用整数运算一次舍入到最近偶数。次正规数先按最小量化单位对齐，保留正负零，溢出和无穷饱和到带符号的最大有限值，NaN 统一编码为 `0x7f`。H0 将 C 的低字移入结果高 16 位，H1 保留原高 16 位。RELU、无饱和与其他格式仍走公共处理器。
- `F2FP.F16.E4M3.UNPACK_B` 和对应 E5M2 形式支持 H0、H1 两对输入字节。E5M2 与 FP16 的指数范围相同。E4M3 需要调整指数偏置并将次正规数规格化。FP16 与 BF16 的 `F2F` 近偶互转先精确扩展至 FP32，写入时只舍入一次，目标寄存器高 16 位清零。以上指令统一将 NaN 转为 0x7fff。与逐条后端一致，F2F 互转计入 `precise_fallback_ops`，成对解包不计入标量浮点统计。
- 普通 `HMUL2` 和 `HMUL2.BF16_V2` 支持寄存器、统一寄存器、双立即数及选择单个半字广播的形式。双立即数的第一项编码在高半字，第二项在低半字，均按原始位型读取。两个有限 FP16 的乘积可以精确表示为 FP32，最后一次舍入到 FP16。BF16 的两个 8 位有效数相乘后至多为 65,025，借助精确的 FP32 整数转换规格化，只用整数位移和加法恢复指数并按最近偶数舍入。次正规数不会受宿主浮点冲零影响。带饱和、FMZ、FTZ 或符号修饰的形式仍通过公共路径。
- `PLOP3.LUT` 的三个谓词输入直接作用于 lane 掩码，允许取反与原地写回任一单独有效的谓词输出。读取 `SRZ` 的 CS2R 可清零一或两个 GPR，STS 也可从 RZ 写入零。编译器常用 `HFMA2[.MMA] Rd, -RZ, RZ, hi, lo` 装入常量。在普通 FP16 模式、不冲零且无饱和时，两项立即数保留原有位模式，包括正负零和非规格化数。任一项为 NaN 时通过公共处理器规范化。
- 普通 SIMD 保留可移植的固定长度循环。x86 上 GCC 和 Clang 构建在运行时检测 AVX2、FMA 和 F16C，同时具备时启用专用向量实现。每个 32 路 FP32 寄存器拆为四组 256 位向量。掩码混合、乘加、半精度转换、常量字节置换和跨 lane 蝶形交换分别使用专门的向量指令。默认模式下的动态 PRMT 只读控制字低 16 位，按每 4 位的低 3 位用两次 `VPSHUFB` 从两个输入中取字节，用第 4 位决定是否把字节的符号位复制到整个输出字节。
- LLVM ORC 将单个寄存器表示为 `<32 x i32>` 或 `<32 x float>`，以 `<32 x i1>` 表示掩码。宽乘加使用 `<32 x i64>`。含跨 lane 操作的块保持 32 路。其余单次执行的直线块每组八个元素，包含 FP64 时改为四个。重复执行的循环体通常保持 32 路，让宿主并行执行多条独立的累加链。循环内的 FP64、带进位加法、动态 PRMT、FP8 打包与解包、FP16 与 BF16 互转和成对乘法仍可分组。组内直接转发谓词，组间按 lane 位置拼接同一谓词的不同片段。存在异常检查或 FP32 转 S32 边界检查时，先暂存每组结果，直到最后一组成功才写回寄存器与谓词。JIT 无法访问模拟的全局内存。
- LLVM 在块内按首次访问顺序重命名寄存器对。数据依赖相同、寄存器编号不同的块可共享机器码。缓存键保留重命名后的完整操作数、修饰符、浮点检查策略和是否重复执行。每次向 LLVM 提交至多 16 个块，进程内缓存至多 64 个不同的块。单次 launch 的编译计划最多选取 64 个不同的块。编译预算为 1,024，普通向量操作按 1 计算，E4M3 和 E5M2 解包根据展开后的 IR 大小分别按 40 和 16 计算，对应打包均按 56 计算，FP16 转 BF16 按 16 计算，反向按 8 计算，成对 FP16 和 BF16 乘法分别按 48 和 80 计算，动态 PRMT 按 56 计算，带进位的 IADD 和 IADD3 按 80 计算。超限时优先保留循环，剩余块使用 SIMD，以免同一内核反复挤出自身缓存。缓存和活动计划共享机器码，缓存淘汰后 worker 仍可继续执行旧计划。编译失败或未启用 LLVM 时可退回 SIMD。
- [CLI](../cli/main.cpp) 中 `--fast` 默认采用 `--fast-fallback=none`。普通浮点快速路径按就近舍入运行，可忽略指定舍入模式、FTZ 和 FMZ，NaN 位型及次正规数结果也可能与 GPU 不同。需要保留修饰符时可选 `modifiers`。C++ [RunOptions](../include/semu/exec/execution.hpp) 中 `fast_fp_fallback` 默认为 `kExceptional`，对应显式指定 `--fast-fallback=exceptional`，在保留修饰符的基础上增加异常值检查。此时 LLVM 在提交任何写回前检查活跃 lane 的 FP32 和 FP64 算术输入和结果。遇到 NaN、Inf 或非零次正规数时，整个块从原始输入交给 SIMD，只有异常 lane 调用精确算术。所有策略都会在宿主 FP32 转 S32 前检查范围，保证超界和非数不触发未定义行为。`modifiers` 和 `exceptional` 下无法直接实现的舍入与刷新修饰符走公共处理器。性能模式不承诺与 GPU 逐位相同。
- 无动态地址的 LDC、LDCU、ULDC 每次只读取一次常量。普通 LDG.E/STG.E 支持每 lane 自然对齐的 1、2、4、8、16 字节。连续地址一次传输，带步长和离散地址只传输指定元素。离散地址与稀疏掩码先收集全部生效地址，再按 lane 顺序读写，同一 512 字节区间内相邻的请求可共享一次加锁。同址 LDG 只读取一个元素，再向所有生效 lane 广播。以上各类访问均计入合并全局访存。其余重复地址、强顺序、非默认描述符、特殊缓存策略、跨设备路由和越界访问走逐 lane 路径。
- 参数的只读地址映射支持连续 LDG 合并，STG 仍会触发只读访问错误。越界合并请求在写入前失败，随后公共处理器按 lane 顺序重试以保留此前可见的部分写入和首个故障。多 worker 通过同一个内存服务同步，快速路径不持有全局内存裸指针。
- 一次调度能完成多条指令，故障发生时其他 warp 的进度可能与逐条执行不同，即使只有一个 worker。例如 warp 1 等待失败的合并请求按 lane 重试时，warp 0 可能已经执行了最后的 EXIT。测试会检查故障 warp 的 PC、寄存器和已提交的内存，并验证其他 warp 仍需等待 BAR.SYNC。

CLI 的 `fast_stats` 中，`simd_instructions`、`jit_instructions`、`broadcast_instructions`、`coalesced_instructions` 均按动态 warp 指令计数。SIMD 包括向量化的 `S2R`，broadcast 仅统计直接常量读取。coalesced 统计合并的全局访存，包括成功合并的一次 `LDGSTS`。LLVM 拒绝提交并重跑时仅计入 SIMD。共享与本地访存、统一地址运算、`S2UR` 的 CTA 坐标读取、循环中的标量计数指令、统一比较和回跳只计入总动态指令数。编译器插入的 NOP 只计入 PC 跨度和动态指令额度，连续 NOP 也遵守 128 条的调度上限。浮点的 `fast_fp_ops`、`precise_fallback_ops`、`ignored_modifier_ops` 按 lane 计数。

## 多核执行与内存

- `--workers=0` 在性能模式选择 CPU 报告的硬件线程数，至多 256 且不超过独立 CTA 或 cluster 的数量。其他模式默认使用一个线程。显式的 `--workers=N` 也适用于正确性模式。线程池在同一进程内复用，提交线程也参加计算。每个 cluster 的全部 CTA 都由同一 worker 调度，独立 cluster 可并行。机制模拟、协作网格，以及开启指令跟踪或竞争观察的跨 CTA 集群使用单线程。详见[集群分派](ASYNC.md#集群分派)。
- C++ 的 `RunOptions::retain_cta_state` 默认为 `true`，返回按原始 grid 编号排列的全部 CTA 快照。若只需要全局输出、计数与故障，可设置为 `false`，等价于 CLI 的 `--summary`。此时 `result.ctas` 为空。非协作网格未开启轨迹、热点、L1TEX、L2、race 或机制模拟时，每个 worker 只保存当前 CTA 或完整 cluster。全部成员退出后，worker 从共享队列领取下一组，重新初始化集群的寄存器、共享内存、屏障与矩阵状态。上述观察模式仍需在运行期间保留全部 CTA。调试器始终保留活动状态。
- 普通正确性执行和开启指令跟踪、L1、L2 或竞争检测的性能执行，每个 warp 至多提供一个可发射的 PC 组。调度器用每 CTA 的位图维护就绪 warp，用树状数组按原有轮询序号选取下一个 warp。只检查刚发射的 warp 和同一 CTA 的等待者。发散、退出或屏障唤醒导致可发射数变化时，轮询仍按就绪集合中的序号取模。跨 CTA 集群、协作网格、机制模式和单步调试保留完整扫描。未开启上述观察功能的性能执行沿用按 warp 位置轮询的路径。
- 仅在开启相应观察时创建 L2 引擎和竞争检测器，机制模式始终启用竞争检测。每个 CTA 的提交记录有唯一的 worker 且已按发射次序排列。L2 回放及独立 CTA 的竞争检查通过稳定分组读取原日志，避免复制每次访存携带的字符串和地址信息。跨 CTA 同步和有序通信保留原始发射顺序。
- 每个 worker 从全新状态开始。在性能模式下复用独立 CTA 时，只有能确定上一 CTA 全部写入范围的程序才可局部重置。允许的指令包括成功的快速路径、已知直线算术块中拆开解释的指令、`BRA`、`BSSY`、`BSYNC`、`EXIT`、`BAR`，以及完全被谓词屏蔽的 `LDG/STG`、`LDS/STS`、`LDL/STL`。有活跃 lane 的访存一旦回退到通用路径，或遇到其他未覆盖的指令，下一 CTA 便完整重建。
- 局部重置恢复 PC、RPC、调用深度、汇合栈、线程状态、谓词、统一寄存器、命名屏障及归约结果。GPR 清零范围由程序可能写回的架构寄存器决定，覆盖 LLVM 重命名、成对结果、常量广播和各类加载，包括 `LDS.128` 以及多矩阵 `LDSM`，不依赖 cubin 声明的寄存器数。计划中有共享访存时清零共享窗口。有本地访存时清零 lane 0 的本地窗口，其他 lane 在首次使用时重新分配。
- 有些标量程序让一个 CTA 的所有线程先读取同一数据，再由唯一一个线程写回。若 `--summary` 下的独立 CTA 是由完整 warp 组成的一维 block，后端会检查从入口到首次条件退出之间的直线代码。要求全部运算输入在 CTA 内相同，只有 `SR_TID.X` 能给一次 ISETP 提供随线程变化的值。比较结果仅供紧接末尾写入之前的 EXIT 使用。静态计算必须能证明恰有一个线程继续执行，且后面只有一条普通 STG 和无条件 EXIT。
- 满足条件时，后端在包含写入线程的真实 warp 上执行向量代码及统一寄存器运算，检查实际谓词后才执行 STG。退出之前的每条指令和每次浮点运算按完整 warp 数累计，STG 和末尾 EXIT 只各计一次。实际内存传输通过 `MemoryService` 完成。任何读写失败或 CTA 指令额度不足，调度器从该 CTA 的初始状态逐 warp 重试。保留快照、协作网格、跨 CTA 的 cluster、fabric 回调、原子操作、轨迹和热点采集均禁止这项优化。
- 单写入线程的程序在成功和重试时都只清零执行计划覆盖的 GPR。多线程处理一维大网格时，若只有一条 LDG、读写地址相同且全网格额度充足，后端还会检查各 CTA 是否恰好各占一个连续元素。检查从常量实际值和 `CTAID.X` 出发，只接受单调仿射且未发生溢出的地址计算，逐项核对默认描述符、对齐和整个访问范围。满足条件的完整分组交错分派，使相邻的领取请求落在相隔 512 字节的区域，降低内存锁争用。每次仍只领取一个 CTA。最初每个 worker 的一份分配、不完整的尾组和无法证明安全的程序沿用原来的网格顺序。
- 不同 worker 并行执行时，CTA 之间的先后次序不固定。只在独立 CTA 上用吞吐数字做对比。需要观察竞争、跨 CTA 等待或依赖特定的执行顺序时，使用机制模式或保留快照的单线程执行。全局缓冲区通过同一个内存服务同步。
- `--instruction-limit` 是整个 launch 共享的动态 warp 指令额度，覆盖 JIT 和 SIMD 的每一次循环迭代。worker 分批申请额度并归还余量。fast 后端在剩余额度小于完整向量块的上限（128 条）时尝试补足，以免多个 warp 因同一次短缺退回逐条执行。仍持有额度时不会等待其他 worker 归还，只有剩余指令确实无法执行时才报告超限。精确用完额度并已退出全部线程视为成功。
- 未显式指定 `memory.shared_size` 时，CTA 分配 `align_up(0x400 + static_shared, 128)` 字节，与 CB0 和 `SR_SMEMSZ` 中的默认窗口一致。显式指定的非零值按总窗口大小处理。

## 构建与复测

以下命令从仓库根目录执行。没有 LLVM 时去掉 `SEMU_ENABLE_LLVM` 和 `LLVM_DIR` 两项，基准会省略 LLVM 组。`taskset` 的 CPU 编号对应本次实测机器，在其他主机上按可用 CPU 修改。

为定位宿主指令集差异，可在单独的构建目录传入 `-DSEMU_ENABLE_X86_SIMD=OFF -DSEMU_ENABLE_LLVM=OFF`。此时 `--fast-backend=simd` 使用普通 C++ 循环，编译器仍可自动向量化。缺少 AVX2、FMA 或 F16C 的 CPU 默认走同一实现。用 `--fast-backend=scalar` 可禁用整个 warp 快速执行计划。只关闭 x86 专用代码且保留 LLVM 时，JIT 生成的指令仍由 LLVM 根据宿主选择。

```bash
LLVM=/opt/LLVM-23.0.0git-Linux-X64
B=semu/build-rel
cmake -S semu -B "$B" -G Ninja -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_CXX_COMPILER="$LLVM/bin/clang++" -DCMAKE_C_COMPILER="$LLVM/bin/clang" \
    -DSEMU_ENABLE_LLVM=ON -DLLVM_DIR="$LLVM/lib/cmake/llvm"
cmake --build "$B" --target semu semu_test_simd semu_test_launch semu_bench_simd
ctest --test-dir "$B" -R '^(simd|launch)$' --output-on-failure
# 参数依次为 grid.x、block.x、worker 数、循环体长度和采样轮数
taskset -c 22 "$B/tests/semu_bench_simd" 8 128 1 512 21
taskset -c 22 "$B/tests/semu_bench_simd" --checked 8 128 1 512 15
```

已有 `triton_replay.py` 的离线样例可直接作为 `bench_simd.py` 的位置参数。生成样例使用 Triton 3.7.1，重放只需 Python 标准库。可选的 `--saxpy` 用 nvcc 编译固定的 `out[i] = 2*a[i]+b[i]`。`--loop` 和 `--unrolled` 编译同一内核，执行 255 次 `x = fma(x, -1, y)`。前者禁用循环展开，后者保留 nvcc 的默认策略。`--half-loop` 和 `--bf16-loop` 每轮先将运算结果舍入到 FP16 或 BF16，再扩展回 FP32。整个流程不运行 GPU 代码。

```bash
D=$(mktemp -d)
python3 semu/tools/triton_check.py --compile-only --keep "$D" --arch 120 \
    --case add509_0 --case affine --case integer --case fp16_fp32 --case fp32_fp16 \
    --case fp32_i32 --case i32_fp32 --case reduce_fp32 --case reduce_i32
python3 semu/tools/triton_check.py --compile-only --keep "$D" --arch 120 \
    --case sort --case histogram --case scan --case scan_reverse --case argmax --case transpose
taskset -c 22 python3 semu/tests/bench_simd.py --build "$B" --samples 51 --checked \
    "$D"/sm120/{sort,histogram,scan,scan_reverse,argmax,reduce_fp32,reduce_i32,transpose}
for n in 1 8; do
    cpu=22
    if [ "$n" = 8 ]; then cpu=16-23; fi
    taskset -c "$cpu" python3 semu/tests/bench_simd.py --build "$B" --checked \
        --summary --rows 1024 --workers "$n" --samples 7 --cli-samples 5 \
        "$D"/sm120/{sort,histogram,scan,scan_reverse,argmax,reduce_fp32,reduce_i32}
done
python3 semu/tools/triton_check.py --compile-only --keep "$D" --case dot_fp64_16x16x32
python3 semu/tools/triton_check.py --compile-only --keep "$D" --arch 100 --case dot_fp16_64
taskset -c 22 python3 semu/tests/bench_simd.py --build "$B" --samples 15 \
    --workers 1 --checked --allow-polling "$D"/sm100/dot_fp16_64
taskset -c 22 python3 semu/tests/bench_simd.py --build "$B" --samples 51 \
    --workers 1 --saxpy 120 "$D"/sm120/{add509_0,affine,integer,fp16_fp32,fp32_fp16,fp32_i32,i32_fp32}
taskset -c 22 python3 semu/tests/bench_simd.py --build "$B" --samples 21 \
    --workers 1 --loop 90 --loop 100 --loop 120 \
    --unrolled 90 --unrolled 100 --unrolled 120
taskset -c 22 python3 semu/tests/bench_simd.py --build "$B" --samples 15 \
    --workers 1 --checked --loop 120 --half-loop 120 --bf16-loop 120 \
    "$D"/sm120/{integer,fp16_fp32,fp32_fp16,reduce_fp32,reduce_i32}
taskset -c 22 python3 semu/tests/bench_simd.py --build "$B" --samples 15 \
    --workers 1 --checked "$D"/sm{90,100,120}/dot_fp64_16x16x32
# 对指定的逐元素样例复制输入和逐元素参考输出，保留末尾越界保护区
taskset -c 20-23 python3 semu/tests/bench_simd.py --build "$B" --samples 11 \
    --workers 4 --size 16381 --saxpy 120 "$D"/sm120/{add509_0,affine,integer}
taskset -c 20-23 python3 semu/tests/bench_simd.py --build "$B" --samples 11 \
    --workers 4 --summary --size 16381 --saxpy 120 "$D"/sm120/{add509_0,affine,integer}
for elements in 509 2045 16381; do
    for workers in 1 2 4 8; do
        taskset -c 16-23 python3 semu/tests/bench_simd.py --build "$B" --samples 51 \
            --workers "$workers" --summary --size "$elements" "$D"/sm120/add509_0
    done
done
for n in 1 4 8; do
    taskset -c 16-23 python3 semu/tests/bench_simd.py --build "$B" --samples 7 \
        --workers "$n" --summary --size 262141 --saxpy 120 "$D"/sm120/add509_0
done
```

基准先用保存的 `expected.bin`、输入和保护区验证 scalar，再逐次比较各后端的动态指令数、浮点统计和全局内存。默认还比较 GPR、谓词、uniform 寄存器、PC、退出和等待状态、本地与共享内存、CTA 与 cluster 屏障、逻辑 mbarrier、汇合栈、异步拷贝队列、TMEM、warpgroup 和保留的矩阵数据。`--summary` 省略 CTA 快照及其比较。该基准适用于确定性内核。预验和计时均使用 `1 << 40` 条 warp 指令上限，支持超过 65,535 个 CTA 的一维网格。JSON 中的 `workers` 为请求值，`actual_workers` 为后端实际使用值。每轮轮换运行顺序，前 3 轮作为预热。计时包括 `Interpreter::run_result` 构建执行计划、初始化 CTA、调度和执行，排除 cubin 加载、解码、输入复制和结果核对。基准默认使用 `--fast-fallback=none`，添加 `--checked` 后改用 C++ 库默认的 `exceptional` 策略。`first_ms` 包含该组首次执行的开销，LLVM 首次编译包括为相应批次创建 ORC 实例。`median_ms`、`p10_ms`、`p90_ms` 使用同一进程的后续样本。CLI 每次作为独立进程启动时不共享 JIT 缓存。

`--rows` 只适用于上面逐行独立的 Triton 用例。工具按原顺序重复完整输入行及其参考结果，按行截断尾部，重建缓冲区、保护区、指针参数和一维网格。每个 CTA 处理一行，机器码、列数和 block 大小不变。`--cli-samples` 需要 `--summary`，额外轮换后端运行独立进程。其 `cli_median_ms` 包含启动 CLI、加载与解码 cubin、输入输出、模拟、可能的 JIT 冷编译及完整参考结果核对，另有 `cli_min_ms`、`cli_max_ms`。每次新进程的动态指令数还要与进程内基准一致。

矩阵内核等待异步完成时，warp 间调度顺序可改变同步轮询次数。默认基准仍要求所有后端动态指令数相等。使用 `--allow-polling` 时需要单 worker 和完整快照，每个后端在所有样本中的总数必须稳定。计时结束后再为每个后端采集一次逐 PC 计数，仅允许 `SYNCS.PHASECHK.TRANS64.TRYWAIT Pn` 和紧随的 `@!Pn BRA` 回跳到该轮询的次数共同变化。同一对指令在同一后端必须执行相同次数。任何其他 PC 次数差异、浮点统计、内存或上述 CTA 快照检查不符仍会报错。JSON 的 `polling_differences` 会列出轮询 PC 与两边的访问次数，`warp_instructions` 和 `ns_per_issue` 使用各后端自己的动态计数。

## 本地实测

Intel Core Ultra 9 285K，Linux x86-64，Clang/LLVM 23.0.0git，Release。为避免与并行编译争用性能核，本次把进程固定到能效核。以下各行使用同一构建、同一浮点策略的 fast scalar 作基线。数据反映 CPU 模拟吞吐，不能换算为 GPU 周期。

### 509 个元素的短内核

SM120 离线 cubin，单线程固定 CPU 22，保留所有 CTA 快照，预热后采样 51 次。LLVM 首次执行包含即时编译和该次 launch 的其他工作。

| 内核 | scalar 中位 μs | SIMD 中位 μs | SIMD P10–P90 μs | LLVM 首次 ms | LLVM 热态中位 μs | SIMD 加速比 |
|---|---:|---:|---:|---:|---:|---:|
| Triton masked_add | 268.7 | 41.0 | 40.7–41.5 | 11.34 | 39.5 | 6.55× |
| Triton affine | 285.7 | 42.8 | 42.4–43.2 | 12.95 | 40.8 | 6.68× |
| Triton integer | 269.8 | 47.3 | 47.0–47.7 | 10.76 | 45.9 | 5.70× |
| nvcc SAXPY | 221.6 | 39.5 | 39.2–39.9 | 9.61 | 38.3 | 5.62× |
| Triton FP16 → FP32 | 166.9 | 27.8 | 27.5–28.3 | 15.06 | 26.5 | 6.00× |
| Triton FP32 → FP16 | 157.7 | 29.9 | 29.5–30.3 | 14.36 | 28.6 | 5.26× |
| Triton FP32 → I32 | 154.7 | 27.1 | 26.8–27.5 | 13.26 | 26.3 | 5.71× |
| Triton I32 → FP32 | 161.4 | 26.6 | 26.4–27.2 | 10.99 | 25.7 | 6.06× |

masked_add 的 352 条动态 warp 指令中有 176 条 SIMD 指令、96 条直接常量读取和 48 条合并全局访存。FP16 → FP32 和反向转换分别合并了 32 条和 32 条带步长的访存。短内核首次使用 LLVM 的成本显著高于直接运行 SIMD。

### 255 次迭代的 nvcc 循环

同样处理 509 个元素，单线程固定 CPU 22，保留快照，预热后采样 21 次。禁用展开和默认展开生成的指令数不同，各自与相同 cubin 的 scalar 比较。

| 架构 | nvcc 展开 | scalar 中位 μs | SIMD 中位 μs | LLVM 首次 ms | LLVM 热态中位 μs | SIMD 加速比 | LLVM 热态加速比 |
|---|---|---:|---:|---:|---:|---:|---:|
| SM90 | 禁用 | 7,505.1 | 205.2 | 9.71 | 115.2 | 36.57× | 65.15× |
| SM100 | 禁用 | 6,696.6 | 94.2 | 8.35 | 86.2 | 71.10× | 77.64× |
| SM120 | 禁用 | 6,789.8 | 95.5 | 8.05 | 87.2 | 71.11× | 77.87× |
| SM90 | 默认 | 2,643.7 | 154.1 | 21.64 | 113.7 | 17.16× | 23.26× |
| SM100 | 默认 | 2,317.8 | 207.2 | 8.69 | 199.7 | 11.19× | 11.61× |
| SM120 | 默认 | 2,312.1 | 207.4 | 8.75 | 199.8 | 11.15× | 11.57× |

512 条 FFMA 合成基准每次执行 16,608 条 warp 指令。热态中位数分别为 scalar 7.135 ms、SIMD 0.160 ms、LLVM 0.105 ms，LLVM 首次为 8.96 ms。

### 异常值检查的开销

以同一构建对比 `none` 和 `exceptional`。固定 CPU 22，单线程，SM120，预热后采样 31 次。前三行使用 `--summary`，最后一行是保留完整快照的合成算术。表中箭头表示从 CLI 默认策略切换到 C++ 库默认策略。

| 内核 | SIMD 热态 μs | LLVM 热态 μs | LLVM 首次 ms |
|---|---:|---:|---:|
| add509_0 | 29.30 → 29.55 | 28.01 → 28.28 | 13.22 → 16.80 |
| reduce_fp32 | 60.18 → 61.02 | 56.84 → 57.98 | 31.76 → 50.72 |
| nvcc FP32 循环 | 99.30 → 122.26 | 89.32 → 152.81 | 9.72 → 12.89 |
| 合成 FFMA × 512 | 90.50 → 153.27 | 66.97 → 187.33 | 8.70 → 25.41 |

检查输入和每次运算结果需要额外的宿主 CPU 指令，模拟的 SASS 动态计数保持一致。对普通数组相加，SIMD 耗时增加约 1%。对连续 512 条 FFMA，SIMD 增加 69%，LLVM 热态增加 180%。数值异常还可能触发重跑。实际开销取决于算术密度、输入分布和后端。

```bash
for policy in none exceptional; do
    extra=()
    if [ "$policy" = exceptional ]; then extra=(--checked); fi
    taskset -c 22 python3 semu/tests/bench_simd.py --build "$B" "${extra[@]}" \
        --summary --workers 1 --samples 31 --loop 120 \
        "$D"/sm120/{add509_0,affine,reduce_fp32,fp32_fp16,integer}
    taskset -c 22 "$B/tests/semu_bench_simd" "${extra[@]}" 4 128 1 512 31
done
```

以下各组使用 `--checked`，单线程固定 CPU 22，保留快照，预热后采样 15 次。带有 FP16 或 BF16 舍入的循环均执行 255 轮。

| 样例 | 架构 | scalar 中位 μs | SIMD 中位 μs | LLVM 首次 ms | LLVM 热态中位 μs | SIMD 加速比 |
|---|---|---:|---:|---:|---:|---:|
| Triton FP32 归约 | SM120 | 396.0 | 62.2 | 54.25 | 58.8 | 6.37× |
| Triton I32 归约 | SM120 | 358.8 | 64.3 | 24.41 | 60.5 | 5.58× |
| nvcc FP32 循环 | SM120 | 6,986.7 | 116.1 | 12.84 | 150.0 | 60.18× |
| nvcc FP16 舍入循环 | SM120 | 14,522.0 | 291.4 | 12.87 | 194.2 | 49.84× |
| nvcc BF16 舍入循环 | SM120 | 11,048.9 | 274.8 | 14.38 | 197.7 | 40.21× |
| Triton FP64 点积 | SM90 | 239.6 | 154.3 | 44.24 | 156.0 | 1.55× |
| Triton FP64 点积 | SM100 | 365.8 | 259.3 | 357.57 | 265.0 | 1.41× |
| Triton FP64 点积 | SM120 | 428.9 | 245.1 | 149.65 | 232.8 | 1.75× |
| 合成 FFMA × 512 | SM120 | 8,445.5 | 282.5 | 25.31 | 354.9 | 29.89× |
| 合成交替谓词 × 512 | SM120 | 6,888.7 | 218.7 | 167.49 | 294.3 | 31.50× |

SM120 FP64 点积含 256 条 DFMA 和 1,005 条 NOP。带调度填充的相邻 DFMA 仍可进入同一向量块。SM90 的同一源码由不同指令序列实现，跨架构时间不代表硬件吞吐。

### Triton 排序、扫描与归约

以下 SM120 测试启用异常检查，输入与参考结果来自 Triton 3.7.1 离线用例。原始大小在 CPU 22 运行，保留完整快照，预热后采样 51 次。

| 用例 | scalar 中位 μs | SIMD 中位 μs | LLVM 首次 ms | LLVM 热态中位 μs | SIMD 加速比 |
|---|---:|---:|---:|---:|---:|
| sort | 1149.3 | 108.2 | 126.10 | 95.8 | 10.62× |
| histogram | 586.4 | 71.6 | 47.76 | 60.3 | 8.19× |
| scan | 570.5 | 81.4 | 37.55 | 74.1 | 7.01× |
| scan_reverse | 684.2 | 78.6 | 47.79 | 70.9 | 8.70× |
| argmax | 648.4 | 99.1 | 53.08 | 92.5 | 6.54× |
| reduce_fp32 | 396.4 | 63.3 | 57.15 | 57.9 | 6.27× |
| reduce_i32 | 355.9 | 63.6 | 26.13 | 59.6 | 5.59× |
| transpose | 212.1 | 33.4 | 19.92 | 32.2 | 6.35× |

接着将同一批独立程序扩为 1,024 行，每行一个 CTA、128 线程。排序每行处理 128 个整数，直方图每行统计 512 个值，扫描与归约每行处理 193 个值。启用 `--summary`，单线程固定 CPU 22，8 线程限制在 CPU 16–23。表中均为毫秒。进程内计时取 7 次预热后样本的中位数，CLI 列取另 5 次完整独立进程重放的中位数。

| 用例 | 线程 | scalar 热态 | SIMD 热态 | LLVM 热态 | scalar CLI | SIMD CLI | LLVM CLI |
|---|---:|---:|---:|---:|---:|---:|---:|
| sort | 1 | 581.92 | 41.21 | 34.48 | 608.47 | 58.01 | 168.70 |
| sort | 8 | 73.94 | 8.47 | 7.65 | 96.25 | 29.58 | 143.09 |
| histogram | 1 | 296.87 | 29.20 | 23.66 | 320.36 | 48.49 | 86.00 |
| histogram | 8 | 37.78 | 4.96 | 4.28 | 60.03 | 26.28 | 69.31 |
| scan | 1 | 193.06 | 21.96 | 20.15 | 214.05 | 39.00 | 75.20 |
| scan | 8 | 25.20 | 3.29 | 3.24 | 47.48 | 24.75 | 60.46 |
| scan_reverse | 1 | 231.23 | 21.00 | 18.90 | 252.10 | 39.01 | 80.66 |
| scan_reverse | 8 | 30.09 | 3.32 | 3.06 | 51.54 | 24.30 | 67.66 |
| argmax | 1 | 214.89 | 26.84 | 24.76 | 238.34 | 44.84 | 91.35 |
| argmax | 8 | 27.75 | 3.75 | 3.58 | 47.20 | 23.52 | 72.63 |
| reduce_fp32 | 1 | 132.65 | 16.85 | 15.67 | 153.07 | 34.01 | 84.97 |
| reduce_fp32 | 8 | 17.48 | 2.42 | 2.29 | 36.84 | 22.17 | 73.94 |
| reduce_i32 | 1 | 121.25 | 17.54 | 16.37 | 140.54 | 35.27 | 58.11 |
| reduce_i32 | 8 | 15.87 | 2.49 | 2.37 | 34.86 | 21.26 | 44.72 |

该组负载中，8 线程 SIMD 对比单线程 SIMD 的进程内加速为 4.87–7.15 倍。每次启动新进程时，编译和加载开销足以抵消 LLVM 在热态执行上的优势。默认选用 SIMD。

`BAR` 的立即数编号和到达计数每个 warp 只读取一次。寄存器形式仍逐 lane 检查一致性，归约仍汇总每个有效 lane 的投票。单独切换此优化，在 CPU 22 上用 `--checked --workers 1 --samples 35` 重放原始大小的 `sort`，按 SM90、SM100、SM120 顺序，SIMD 热态中位耗时从 104.0、107.9、103.5 μs 降至 97.5、98.8、98.0 μs，LLVM 热态从 92.2、98.5、92.6 μs 降至 86.2、88.9、86.7 μs。

在同一套解释器上单独加入 `910b3ff` 的 UR 优化，用 `--checked --summary --rows 1024 --workers 1 --samples 9` 重放 `reduce_i32`。每个 CTA 有四个 warp，每个 warp 执行一次 REDUX.SUM。表中为固定 CPU 22 的单次 launch 毫秒数。

| 目标 | SIMD 热态 | LLVM 热态 | LLVM 首次 |
|---|---:|---:|---:|
| SM90 | 16.18 → 15.24 | 15.07 → 14.08 | 38.11 → 37.00 |
| SM100 | 16.28 → 15.10 | 15.23 → 14.05 | 37.74 → 36.50 |
| SM120 | 16.77 → 15.71 | 15.54 → 14.53 | 38.18 → 38.67 |

同规模 `sort` 没有用到此次新增的指令，SIMD 热态耗时变化不超过 0.7%。原始小网格保留快照、五轮交替测试时，`dot_bf16_128x64x32` 在 SM90 和 SM100 的 SIMD 热态中位耗时分别从 329.3、502.8 μs 降至 315.3、482.4 μs，SM90 `sort` 从 101.5 μs 增至 103.8 μs。小网格每轮用 `--checked --allow-polling --workers 1 --samples 51`。

随后将执行计划的向量 ALU 识别提前，并按每块操作数目预留输入、输出寄存器列表。相同小网格设置下，三轮交替采样，37 个内核中 32 个 SIMD 热态中位耗时下降，全部用例耗时变化的中位数为 −1.1%。SM90、SM100、SM120 的 `sort` 分别从 98.1、98.2、98.7 μs 降至 94.5、95.0、94.9 μs。这组结果只切换计划生成逻辑，其他代码保持一致。

### 间接访存与短内核

保持加载器和调度器版本一致，对比 `28c7fb3` 的快速后端与加入谓词查找表、常量折叠和索引式访存后的版本。固定 CPU 22 单线程，启用异常检查，使用 `--summary`，预热后采样 51 次。每格表示 SIMD 热态中位耗时变化，单位为 μs。

| 用例 | SM90 | SM100 | SM120 |
|---|---:|---:|---:|
| scatter | 44.0 → 34.9 | 44.2 → 34.8 | 34.8 → 20.4 |
| compare_exchange | 58.7 → 41.1 | 59.9 → 41.2 | 59.7 → 41.1 |
| runtime_loop | 262.9 → 248.8 | 255.7 → 242.9 | 82.1 → 68.1 |
| histogram | 159.7 → 153.5 | 140.0 → 130.8 | 71.2 → 64.9 |
| atomic | 107.3 → 106.6 | 107.1 → 106.7 | 104.3 → 66.1 |
| fp32_fp16 | 54.7 → 54.4 | 55.1 → 55.3 | 30.4 → 23.6 |

原子读改写仍执行通用处理器。表中计时覆盖完整 launch，包含谓词准备、地址计算和普通访存。在 SM90 和 SM100 上，`atomic` 和 `fp32_fp16` 的变化不到 1%。

```bash
for arch in 90 100 120; do
    python3 semu/tools/triton_check.py --compile-only --keep "$D" --arch "$arch" \
        --case scatter --case compare_exchange --case runtime_loop --case histogram \
        --case atomic --case fp32_fp16
    taskset -c 22 python3 semu/tests/bench_simd.py --build "$B" --checked \
        --summary --workers 1 --samples 51 \
        "$D"/sm"$arch"/{atomic,compare_exchange,scatter,runtime_loop,histogram,fp32_fp16}
done
```

使用相同命令，对比 `d6d2a65` 的快速后端与进一步加入 LEA 地址进位和 32 位 VIADD 的版本。每格仍为热态中位耗时变化，单位为 μs。

| 用例 | SM90 SIMD | SM100 SIMD | SM90 LLVM | SM100 LLVM |
|---|---:|---:|---:|---:|
| runtime_loop | 248.5 → 103.1 | 243.8 → 99.7 | 245.2 → 98.6 | 240.9 → 95.0 |
| fp32_fp16 | 54.3 → 24.8 | 54.7 → 23.7 | 53.7 → 23.9 | 53.9 → 22.7 |
| scatter | 34.4 → 19.7 | 35.3 → 19.8 | 34.0 → 19.2 | 34.7 → 19.3 |
| atomic | 106.9 → 66.0 | 106.4 → 65.6 | 106.0 → 64.7 | 105.5 → 64.5 |
| histogram | 152.3 → 99.5 | 131.2 → 81.3 | 142.4 → 88.1 | 122.6 → 72.0 |

SM90 和 SM100 的 `runtime_loop` 每次多走 248 条向量指令，动态指令总数不变。上述样例的 SM120 机器码没有使用这些新变体，SIMD 耗时变化在 2% 内。

对比 `fe421df` 后端与加入 ULEA 进位的版本，改为生成及重放 `reduce_fp32`、`reduce_i32`、`argmax`、`histogram`、`scan`、`sort` 六个用例，其余参数相同。单次 launch 的 SIMD 热态中位耗时如下。ULEA 每个 warp 只执行一次，不增加向量指令计数。

| 用例 | SM90 μs | SM100 μs | SM120 μs |
|---|---:|---:|---:|
| reduce_fp32 | 88.3 → 58.2 | 87.7 → 58.6 | 60.9 → 60.5 |
| reduce_i32 | 89.6 → 61.2 | 88.8 → 59.3 | 62.5 → 62.3 |
| argmax | 120.7 → 91.1 | 118.2 → 89.3 | 93.2 → 92.7 |
| histogram | 99.4 → 81.3 | 82.1 → 63.0 | 63.1 → 64.4 |
| scan | 72.4 → 72.3 | 71.8 → 72.0 | 72.6 → 72.4 |
| sort | 100.2 → 100.7 | 100.4 → 100.4 | 100.3 → 100.5 |

三种目标分别用上游 Triton 3.7.1 的 `test_core.py` 检查了 49 个间接加载、间接存储、步长和零步长用例。运行时以环境变量 `T` 指向该文件。

```bash
export PYTHONPATH="$PWD" CUDA_VISIBLE_DEVICES='' PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
for arch in 90 100 120; do
    python3 -m pytest -p semu.tools.pytest_offline --semu-target=sm"$arch" --device=cpu \
        --semu-bin="$B/cli/semu" --semu-execution=fast --semu-backend=simd --semu-workers=1 \
        "$T" -k 'test_indirect_load or test_indirect_store or test_strided_load or test_strided_store or test_zero_strided_tensors'
done
```

### SM90 的 MXFP8 格式转换

在同一核心上更换快速后端，使用真实 Triton `dot_scaled` 内核，单线程固定 CPU 22。启用异常检查和 `--summary`，预热后采样 11 次。SIMD 与 LLVM 热态为中位数。LLVM 首次包含冷编译。

| 实现阶段 | SIMD 热态 ms | LLVM 热态 ms | LLVM 首次 ms |
|---|---:|---:|---:|
| 逐条处理窄转换 | 3.12 | 3.16 | 78.44 |
| 向量化解包与互转 | 2.00 | 2.04 | 1029.97 |
| LLVM 按八路分段 | 2.09 | 2.16 | 344.76 |
| 再按展开代价限制编译 | 2.00 | 2.03 | 58.87 |
| 加入成对 BF16 乘法 | 1.29 | 1.32 | 57.65 |
| 加入动态 PRMT | 1.30 | 1.33 | 56.59 |

限制编译后、加入成对乘法前，LLVM 在 5,288 条动态 warp 指令中用 JIT 执行 312 条，其余向量块由内建 SIMD 执行 3,492 条。各阶段保持相同的动态指令总数和输出。相同大小的 MXFP4 样例加入成对乘法后，SIMD 从 2.45 降至 1.74 ms，LLVM 热态从 2.51 降至 1.79 ms。进一步向量化动态 PRMT 后，MXFP4 的 SIMD 和 LLVM 热态各降至 1.31 和 1.33 ms，LLVM 首次从 153.56 降至 120.75 ms。默认 SIMD 省去首次编译，适合单次运行。

```bash
python3 semu/tools/triton_check.py --compile-only --keep "$D" --arch 90 \
    --case dot_mxfp8e4nv_128x64x128 --case dot_mxfp4_128x64x128
taskset -c 22 python3 semu/tests/bench_simd.py --build "$B" --checked \
    --summary --workers 1 --samples 11 "$D"/sm90/{dot_mxfp8e4nv_128x64x128,dot_mxfp4_128x64x128}
```

### 共享内存矩阵读写

在同一核心上加入 LDSM 和 STSM 的专用路径。单线程固定 CPU 22，保留快照、异常值检查和逐 PC 核对，预热后取 17 次中位数。LLVM 首次包含冷编译。受益大小取决于内核中实际使用的共享内存指令，例如 SM90 的 BF16 样例主要使用 HGMMA，变化很小。

| 目标 | Triton 样例 | SIMD 热态 µs | LLVM 热态 µs | LLVM 首次 ms |
|---|---|---:|---:|---:|
| SM90 | dot_fp16_16 | 32.8 → 30.3 | 33.2 → 30.9 | 21.71 → 21.52 |
| SM90 | dot_bf16_128x64x32 | 335.0 → 332.4 | 327.1 → 328.8 | 36.57 → 35.88 |
| SM100 | dot_fp16_64 | 451.0 → 413.6 | 456.8 → 419.8 | 51.70 → 50.35 |
| SM100 | dot_bf16_128x64x32 | 570.1 → 489.5 | 571.3 → 489.4 | 63.57 → 62.71 |
| SM100 | dot_mxfp4_128x64x128 | 712.0 → 621.8 | 742.8 → 646.9 | 79.11 → 78.76 |
| SM120 | dot_int8_64x64x32 | 175.1 → 155.7 | 173.9 → 154.3 | 35.21 → 34.14 |
| SM120 | dot_tf32_64x64x32 | 464.0 → 383.7 | 461.6 → 381.3 | 31.47 → 31.26 |
| SM120 | dot_fp16_64 | 679.0 → 604.9 | 672.6 → 600.6 | 33.09 → 31.86 |

```bash
for arch in 90 100 120; do
    python3 semu/tools/triton_check.py --compile-only --keep "$D" --arch "$arch" \
        --case dot_fp16_16 --case dot_fp16_64 --case dot_bf16_128x64x32 \
        --case dot_mxfp4_128x64x128 --case dot_int8_64x64x32 --case dot_tf32_64x64x32
done
taskset -c 22 python3 semu/tests/bench_simd.py --build "$B" --checked --allow-polling \
    --workers 1 --samples 17 "$D"/sm{90,100,120}/{dot_fp16_16,dot_fp16_64,dot_bf16_128x64x32,dot_mxfp4_128x64x128,dot_int8_64x64x32,dot_tf32_64x64x32}
```

### 32 位进位与整数除法

Triton 在 SM90 和 SM100 上用 IADD3 和 IADD3.X 传播跨字进位，SM120 还使用 IADD 和 IADD.X。保持相同的解释器核心，单线程固定 CPU 22、保留快照，预热后采样 35 次。表中展示加入进位加速前后的热态中位数和 LLVM 首次耗时。

| 目标 | Triton 样例 | SIMD 热态 µs | LLVM 热态 µs | LLVM 首次 ms |
|---|---|---:|---:|---:|
| SM90 | divide_i64 | 175.3 → 116.9 | 175.2 → 117.8 | 62.25 → 64.05 |
| SM90 | divide_u64 | 154.1 → 104.3 | 153.6 → 104.3 | 53.99 → 64.74 |
| SM90 | dot_i8_32 | 91.6 → 81.6 | 89.9 → 79.5 | 35.65 → 44.95 |
| SM100 | divide_i64 | 172.1 → 115.2 | 172.4 → 115.8 | 63.34 → 70.63 |
| SM100 | divide_u64 | 150.7 → 103.4 | 150.5 → 103.3 | 52.54 → 63.23 |
| SM120 | divide_i64 | 152.9 → 95.3 | 152.4 → 96.3 | 56.79 → 56.33 |
| SM120 | divide_u64 | 131.8 → 87.4 | 131.4 → 87.2 | 49.21 → 61.64 |

SM90 `divide_i64` 在 LLVM 中直接加宽到 64 位时，首次执行为 114.48 ms。改成两次 32 位加法并显式检查进位后为 90.80 ms。再按编译成本限制提交后为 64.05 ms，其中 222 条动态指令由 JIT 执行，其余可加速部分仍用 SIMD。

继续加入低字 IMAD.X 后，SM90 和 SM100 `divide_i64` 的 SIMD 热态分别为 93.3 和 93.1 µs，LLVM 热态分别为 93.4 和 93.1 µs，首次分别为 63.59 和 64.35 ms。SM120 这两个除法内核没有使用低字 IMAD.X，热态变化不足 2%。

```bash
for arch in 90 100 120; do
    python3 semu/tools/triton_check.py --compile-only --keep "$D" --arch "$arch" \
        --case divide_i64 --case divide_u64 --case dot_i8_32
done
taskset -c 22 python3 semu/tests/bench_simd.py --build "$B" --checked --allow-polling \
    --workers 1 --samples 35 "$D"/sm{90,100,120}/{divide_i64,divide_u64,dot_i8_32}
```

### 双输出 LOP3 与分组编译

沿用上面的单线程配置，将采样数改为 51。在五轮交替测试中，加入同时写入 GPR 和谓词的 LOP3 后，`dot_fp16_16` 的 SIMD 热态中位数从 SM90、SM100、SM120 的 27.8、28.0、27.9 µs 降为各 26.3 µs，LLVM 首次开销从约 26 ms 增到约 33 ms。随后仅针对 LLVM 分组生成代码做了三轮交替测试，下表为三轮中位数，单位为 ms。

| LLVM 首次执行 | SM90 | SM100 | SM120 |
|---|---:|---:|---:|
| dot_fp16_16 | 32.71 → 23.53 | 32.90 → 24.56 | 33.50 → 24.66 |
| divide_i64 | 65.61 → 45.44 | 63.81 → 45.43 | 54.35 → 39.97 |
| dot_fp64_16x16x32 | 56.61 → 48.32 | 519.06 → 367.80 | 172.09 → 153.54 |

分组后的 LLVM 热态耗时变化大多在 1% 以内。SM120 的 `dot_fp64_16x16x32` 由 118.8 增到 122.5 µs，增加约 3.1%。

### 直线块与循环体

继续将单次执行的直线块按八个元素分组。沿用 `--checked --allow-polling --workers 1 --samples 51`，在三架构相同样例上交替测试。下表为每个样例先取多次进程的中位数，再计算变化率的中位数。首次执行包含编译时间。

| 样本 | 轮数 | CPU | LLVM 首次 | LLVM 热态 |
|---|---:|---:|---:|---:|
| 算术、扫描、归约和矩阵乘共 36 例 | 7 | 14 | −15.4% | +0.09% |
| 转换、激活和整数除法共 24 例 | 5 | 13 | −24.0% | −0.25% |

例如 SM120 `dot_i8_32` 的首次执行从 44.32 降至 28.10 ms，SM100 `dot_fp16_16` 从 23.86 增至 25.81 ms。单独测试把所有循环体也拆成八路的方案，`semu_bench_simd 64 128 1 1024 17` 在 CPU 22 三轮中位数中，FP32 链由 1.74 增至 2.34 ms，整数链由 1.72 增至 2.40 ms，因此这两种循环仍使用 32 路。

第一组包括 `dot_fp16_16`、`dot_fp64_16x16x32`、`argmax`、`divide_i64`、`divide_u64`、`integer`、`sort`、`reduce_i32`、`scan`、`add509_1`、`dot_i8_32` 和 `dot_bf16_128x64x32`。第二组包括 `fp32_i32`、`i32_fp32`、`round_bf16`、`fp16_fp32`、`fp32_fp16`、`activation`、`divide_i32` 和 `divide_u32`。

### nvcc 栈访问与寄存器溢出

[本地窗口测试](../tests/local_frames.py)含一个 8 KiB 栈数组和一个强制寄存器溢出的 [nvcc 内核](../../tests/spill_eiattr_probe.cu)。每个用例启动 37 个线程，尾部 warp 只有 5 个活跃 lane。三种执行模式均先验证独立的 NumPy 参考输出，再用 `--keep-dir` 保存可重放样例。该目录必须为空或尚不存在。

固定 CPU 22，启用浮点异常检查，单 worker 保留快照，预热后采样 51 轮。表中为加入 LDL、STL 加速和统一栈偏移检查前后的热态中位数，单位为 µs。所有 PC 的执行次数完全相同。

| 目标 | use_frame SIMD | spill_probe SIMD | spill_probe LLVM |
|---|---:|---:|---:|
| SM90 | 26.6 → 24.1 | 799.7 → 258.3 | 836.8 → 290.3 |
| SM100 | 26.2 → 23.7 | 782.9 → 245.9 | 817.4 → 276.6 |
| SM120 | 26.6 → 23.9 | 776.0 → 247.8 | 807.2 → 276.6 |

```bash
frames=$(mktemp -d)
CUDA_VISIBLE_DEVICES="" python3 semu/tests/local_frames.py --cli "$B/cli/semu" --keep-dir "$frames"
taskset -c 22 python3 semu/tests/bench_simd.py --build "$B" --checked --allow-polling \
    --workers 1 --samples 51 "$frames"/sm{90,100,120}/{use_frame,spill_probe}
```

### SM100 本地访存

[Triton 3.7.1 的离线测试](TRITON.md)中，`test_matmul.py::test_batched_mxfp[0-4-1-128-128-64-16-1]` 每个线程用 R1 访问栈内数据。仅为单核计时，将保存的 launch 的 grid 从 32×16×1 缩到 2×1×1，保留 block 128 和原输入，用缩小后的 fast scalar 保存参考输出。该输出用于检查加速前后的一致性，精确模式的浮点输出存在差异。

在同一解释器核心上，固定 CPU 22，预热三轮后测两轮并额外比较逐 PC 次数。整次执行共 3,354,176 条 warp 指令，其中 1,136,752 条 LDL、864,680 条 STL 均由本地访存路径处理。SIMD 热态从 3,365.7 降至 1,521.8 ms，LLVM 从 3,371.6 降至 1,530.9 ms。所有 PC 的次数、寄存器和内存快照均与标量参考一致。

相同样例还包含 65,536 条乘以两个 BF16 立即数的 HMUL2。仅切换这项加速，单 worker 在 CPU 22 交替运行六轮 CLI，计入启动、解码及文件读写的 SIMD 耗时中位数从 1,754.0 降至 1,648.5 ms。12 次运行的动态指令数及 85,460,288 个全局输出字节均与 fast scalar 一致。再用六轮交替测试隔离统一栈偏移检查的收益，耗时中位数从 1,652.3 降至 1,553.7 ms。

运行下列命令时，`CASE` 指向该用例的单次 launch 目录。原始文件保持不变。

```bash
D=$(mktemp -d)
python3 - "$CASE" "$D" "$B/cli/semu" <<'PY'
from dataclasses import replace
from pathlib import Path
import sys
from semu.tools.triton_replay import Arena, Launch, execute

src, dst, cli = map(Path, sys.argv[1:])
desc = replace(Launch.load(src), grid=(2, 1, 1))
arena = Arena()
arena.before = (src / "initial.bin").read_bytes()
arena.expected, _ = execute(cli, desc, src / "kernel.cubin", src / "initial.bin",
                            "fast", ["--fast-backend=scalar", "--fast-fallback=exceptional",
                                     "--workers=1", "--instruction-limit=100000000"])
desc.save(dst, (src / "kernel.cubin").read_bytes(), arena)
PY
taskset -c 22 python3 semu/tests/bench_simd.py --build "$B" --checked --allow-polling \
    --workers 1 --samples 2 "$D"
```

### SM100 轮询次数核对

按上面的 `--checked --allow-polling` 命令运行 `dot_fp16_64`，单线程固定 CPU 22，保留快照，预热后采样 15 次。scalar 在 `0x12b0` 执行 3 次 TRYWAIT，在 `0x12c0` 执行 3 次条件回跳。SIMD 和 LLVM 都在这两个 PC 各执行 36 次，其余 PC 次数完全相同。两条指令各增加 33 次，动态总数从 885 变为 951。scalar、SIMD 和 LLVM 热态中位数分别为 927.3、417.8 和 420.4 μs，LLVM 首次为 62.80 ms。

本地对 577 份 Triton 样本使用同样的逐 PC 检查，含 120 份常规用例、79 份矩阵用例、231 份扩展压力用例和 147 份上游间接及跨步访存用例。三种后端在全部 193 份 SM90、193 份 SM120 和 159 份 SM100 样本中每个 PC 的次数相同。余下的 32 份 SM100 样本中，SIMD 和 LLVM 每例都只比 scalar 多执行了 3 至 70 轮同一对 TRYWAIT 和回跳。全局、共享和本地内存，寄存器、屏障、异步队列、TMEM、warpgroup 状态、保留的矩阵数据和退出状态均通过检查。

另用 GCC 12 关闭 x86 专用 SIMD 和 LLVM 重跑全部 577 例。可直接比较的 1,154 组 scalar 和 SIMD 结果中，动态指令、轮询、合并访存和常量广播计数均与 Clang 23 开启 LLVM 和 x86 专用 SIMD 的版本一致。每个架构有 15 例 INT8 样本在关闭矩阵 AVX2 路径后，计入 `simd_instructions` 的指令数减少。SM90 合计减少 93 条，SM100 和 SM120 各减少 1,746 条。其余样本的向量化计数不变。

为验证这些差异，另在 `common/mbarrier.cpp` 的 `mbarrier_phasechk` 返回后对启用热点计数的那一轮记录后端、CTA、warp、PC、lane、执行掩码、共享地址、请求相位、屏障编码和结果谓词。三后端合计检查 135,968 条 lane 记录。27 份样本各有 4 个 warp，5 份各有 8 个。每例仅 warp 1 至最后一个 warp 在同一个 PC 多等待 1 至 11 轮。共 3,712 个等待 lane，每个 lane 始终在同一地址检查同一相位。谓词为假时屏障编码一直是 `0x7ffff800001ffffe`，最终一次变为 `0xfffff800001ffffe` 并返回真。其他 PC 上每个 lane 的等待记录序列完全相同。SIMD 和 LLVM 各多出 809 次返回假的 warp 轮询，每次附带一次回跳。额外记录仅用于验证，轮询次数取决于调度顺序，不能用作硬件时延估计。

### 多核吞吐与快照成本

SM120，262,141 个元素，2,048 个 CTA，每 CTA 128 个线程。开启 `--summary`，使用 CPU 16–23，预热后采样 7 次。表中时间均为中位数。

| 内核 | 单线程 scalar ms | 单线程 SIMD ms | 4 线程 SIMD ms | 8 线程 SIMD ms | SIMD 8 线程相对单线程 |
|---|---:|---:|---:|---:|---:|
| Triton masked_add | 134.30 | 9.16 | 2.77 | 1.82 | 5.03× |
| nvcc SAXPY | 115.32 | 8.31 | 2.65 | 1.49 | 5.57× |

同一组 masked_add 的 180,224 条 warp 指令中，默认后端的 SIMD、常量广播、合并访存分别计入 90,112、49,152、24,576 条。选择 LLVM 后，73,728 条由 JIT 执行，另有 16,384 条仍由内建 SIMD 处理。

保留完整快照时，短内核花在分配与回收上的时间更多。以 16,381 个元素、4 个线程的 masked_add 为例，在 CPU 20–23 采样 11 次，保留快照的 SIMD 中位数为 3.21 ms，开启 `--summary` 为 0.22 ms。

### 共享内存与命名屏障的 CTA 复用

在同一套 Clang 23 Release 构建中单独切换 `74bd153` 的局部重置逻辑，重放 SM120 的 Triton 样本。单线程固定在 CPU 19，4 线程固定在 CPU 16–19。新旧版交替运行五轮，每轮在预热后测五次。下表取各轮热态中位数的中位数，单位为 ms。每个样本的全局输出和动态指令数在所有后端、线程数及版本间都相同。

| 样本 | 行数 | SIMD 单线程 | SIMD 4 线程 | LLVM 单线程 | LLVM 4 线程 |
|---|---:|---:|---:|---:|---:|
| reduce_i32 | 1,024 | 15.64 → 11.28 | 4.20 → 2.91 | 14.50 → 10.04 | 3.83 → 2.61 |
| reduce_fp32 | 1,024 | 15.68 → 11.16 | 4.23 → 2.97 | 14.44 → 9.91 | 3.92 → 2.63 |
| scan | 512 | 10.77 → 8.47 | 3.07 → 2.48 | 9.76 → 7.53 | 2.79 → 2.20 |
| argmax | 512 | 13.12 → 10.93 | 3.63 → 3.03 | 12.05 → 9.82 | 3.37 → 2.75 |
| sort | 512 | 19.33 → 17.20 | 7.94 → 7.54 | 15.88 → 13.57 | 7.09 → 6.70 |
| histogram | 512 | 12.64 → 12.62 | 4.24 → 4.28 | 9.78 → 9.82 | 3.54 → 3.55 |

`histogram` 含原子操作，仍会完整重建。另测 262,141 个元素的 `add509_0`、`integer` 和 `affine`，这三个对照组的 SIMD 与 LLVM 时间变化范围为 −1.6% 至 +2.9%。

```bash
for workers in 1 4; do
    cpu=19
    if [ "$workers" = 4 ]; then cpu=16-19; fi
    bench_ctas() {
        taskset -c "$cpu" python3 semu/tests/bench_simd.py --build "$B" \
            --summary --workers "$workers" --samples 5 "$@"
    }
    bench_ctas --rows 1024 "$D"/sm120/{reduce_i32,reduce_fp32}
    bench_ctas --rows 512 "$D"/sm120/{scan,argmax,sort,histogram}
    bench_ctas --size 262141 "$D"/sm120/{add509_0,integer,affine}
done
```

回归测试 `summary_shared_loads_and_named_barriers_do_not_escape_their_cta` 在第 12 号 CTA 末尾验证 R247 和共享字为 1、屏障投票数为 37。第 13 号 CTA 跳过这些写入，检查全部线程初始值为 0。另一个测试 `summary_fallback_after_an_alu_block_must_rebuild_the_slot` 用算术块紧随的 `B2R.RESULT` 写高位寄存器，检查计划之外的写入能触发完整重建。

### 逐指令跟踪和访存观察

`bench_simd.py --observe` 单独测量观察开销。跟踪、访存事件和竞争检测会关闭 SIMD 块和 LLVM 块，基准只运行一次 fast scalar 组。设定 4 个模拟 SM、L2 随机种子 548。每次都核对全局输出、动态指令数和已选观察项的数量，跟踪模式另比对每行文本。首轮的观察结果会保留到测量结束，计入进程峰值内存。

```bash
for workers in 1 4; do
    cpu=19
    if [ "$workers" = 4 ]; then cpu=16-19; fi
    for observer in l1 l2 memory race trace; do
        /usr/bin/time -f '%M KiB' taskset -c "$cpu" python3 semu/tests/bench_simd.py \
            --build "$B" --summary --workers "$workers" --observe="$observer" \
            --samples 3 --size 8191 "$D"/sm120/add509_0
    done
done
```

下表使用同一份 SM120 的 64 CTA `masked_add`，每次进程先预热三轮，再采样三轮。新旧核心交替运行五次，取各次热态中位数的中位数。峰值为 C++ 基准子进程的最大常驻内存，包含保留的首轮结果。上面命令从 Python 外层测量，还可能包含验证进程的峰值。

| 观察项 | 1 线程 ms | 4 线程 ms | 1 线程峰值 MiB | 4 线程峰值 MiB |
|---|---:|---:|---:|---:|
| L1 | 81.97 → 6.03 | 7.68 → 1.83 | 73.2 → 72.6 | 73.9 → 72.9 |
| L2 | 128.89 → 18.51 | 63.58 → 14.45 | 186.0 → 121.0 | 198.1 → 122.1 |
| L1 和 L2 | 127.14 → 18.74 | 65.40 → 16.27 | 179.9 → 126.5 | 204.0 → 128.4 |
| 竞争检测 | 97.36 → 20.14 | 29.70 → 19.10 | 94.6 → 89.4 | 106.9 → 97.7 |
| 指令跟踪 | 100.75 → 24.04 | 11.68 → 6.33 | 68.3 → 68.5 | 68.0 → 67.8 |

每次共执行 5,632 条 warp 指令，L1 产生 2,304 个事件，L2 产生 49,146 个请求和完成事件，竞争检测未报告冲突。另用 2,045 个元素的同一内核逐字节比较新旧版本的指令跟踪文本和 L2 JSON 序列化结果，覆盖 1、4 线程以及单独 L1、单独 L2、同时记录 L1 和 L2 的配置。

### 固定线程数的重复 launch

以下每组将进程固定在 CPU 16–23，使用 SM120 的 Triton masked_add 和 `--summary`。首轮依次运行 scalar、SIMD 和 LLVM，之后轮换执行顺序。多线程测试在首次运行 scalar 时创建线程池。预热后每种后端采样 51 次，表格按请求线程数列出 SIMD 的中位数和 P90，单位为 μs。509 个元素只有 4 个 CTA，请求 8 个线程也只会使用 4 个。

| 元素 | 1 线程 | 2 线程 | 4 线程 | 8 线程 |
|---:|---:|---:|---:|---:|
| 509 | 29.1 / 29.5 | 25.0 / 30.1 | 25.4 / 35.7 | 25.5 / 39.3 |
| 2,045 | 84.9 / 87.9 | 53.6 / 55.2 | 42.3 / 51.4 | 34.4 / 37.5 |
| 16,381 | 577.4 / 589.5 | 358.3 / 407.9 | 212.2 / 289.9 | 112.4 / 133.3 |

CTA 较少时，多线程唤醒与调度的时间占比更高。比较短内核时可同时查看中位数和尾部延迟。

同一内核扩大到 65,533 个元素、512 个 CTA 后，保留快照与开启 `--summary` 的最大常驻内存分别为 263,648 KiB 和 70,008 KiB。该测量包含 LLVM、全局缓冲区和用于比对的 scalar 参考结果。实际占用还取决于进程内的其他数据和宿主分配器。

```bash
measure_semu_replay_memory() {
    /usr/bin/time -f '%M KiB' taskset -c 20-23 python3 semu/tests/bench_simd.py \
        --build "$B" --samples 1 --workers 4 --size 65533 "$@" "$D"/sm120/add509_0 >/dev/null
}
measure_semu_replay_memory
measure_semu_replay_memory --summary
```

### 上游 Triton 大网格回归

在 Triton 3.7.1 的 `test_core.py::test_load_store_same_ptr` 中，每轮新建 65,536 个 FP32 元素，启动 65,536 个 CTA，每 CTA 有 32 个 warp。每个程序从原指针加载一个标量，乘 2 后写回同一地址。上游用 PyTorch 检查每轮输出。保留原始 1,000 轮循环，没有改动测试代码或断言。

以下命令需要包含 Triton 3.7.1、PyTorch 和 pytest 的 Python 环境，以及同版本 Triton 源码。测试只用 CPU，每次 launch 启动新的 semu 进程。这里使用 CLI 默认的 SIMD 和 `--fast-fallback=none`。在 CPU 16–23 上，每个目标两轮均通过全部 1,000 次 launch。下表记录 pytest 报告的整项测试时长，包含主机张量初始化、进程启动和结果检查。第二轮使用加入协作网格支持后的构建。两轮运行期间均有其他编译任务，耗时会受 CPU 竞争影响。

| 目标 | 统一地址优化前第一轮 s | 优化前第二轮 s | 优化后 s |
|---|---:|---:|---:|
| SM90 | 60.19 | 86.50 | 58.22 |
| SM100 | 72.54 | 63.74 | 53.49 |
| SM120 | 63.07 | 59.33 | 49.46 |

前两轮使用 CPU 16–23，更新后的复测使用 CPU 8–15。机器同时有其他构建任务，这些差异也包含调度与系统负载变化。

随后固定 CPU 8–15，用相同编译选项对比局部清零与交错分派前后的两个版本。每个架构各执行两次上游原版测试，两个版本各 1,000 次 launch，输出检查全部通过。

| 目标 | 完整清零 s | 局部清零加交错分派 s |
|---|---:|---:|
| SM90 | 59.91 | 31.94 |
| SM100 | 63.24 | 31.33 |
| SM120 | 61.87 | 28.46 |

```bash
T=../triton-3.7.1/python/test/unit/language/test_core.py
export PYTHONPATH="$PWD" PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 CUDA_VISIBLE_DEVICES=''
export TRITON_CACHE_DIR="$(mktemp -d)" OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
for arch in 90 100 120; do
    nice -n 8 taskset -c 8-15 python3 -m pytest --disable-warnings \
        -p no:cacheprovider -p semu.tools.pytest_offline \
        --semu-target="sm$arch" --semu-bin="$B/cli/semu" --device=cpu \
        --semu-execution=fast --semu-workers=8 --semu-timeout=90 \
        --semu-instruction-limit=100000000 -q --tb=short "$T" -k test_load_store_same_ptr
done
```

三个目标编译出的指针计算指令不同。SM90 和 SM100 使用 ULEA，SM120 使用 UIMAD.WIDE、USHF、UMOV 和 IADD.64。此版本每个 CTA 的 32 个 warp 均执行前 13 条指令，仅一个 warp 继续执行 STG 和 EXIT。单次 launch 动态总数为 `65,536 × (32 × 13 + 2) = 27,394,048`，超过默认指令上限。三个目标的 `fast_fp_ops` 均为 67,108,864，合并全局访存计数均为 2,162,688，常量广播计数均为 6,291,456。

只测一次 launch 的成本时，`single_writer_65536` 可以直接生成一份带 NumPy 参考输出和保护区的样本，约 0.5 MiB。它只在显式选择时生成，默认 40 个样本不变。三种架构上，这份样本的全部 24 条 SASS 编码、启动参数、初始和预期内存都与上游单轮一致。省略 `--compile-only` 时，大网格样本默认只在 fast 模式执行，命令可另加 `--cli "$B/cli/semu"`。

```bash
python3 semu/tools/triton_check.py --compile-only --keep "$D" --case single_writer_65536
taskset -c 4 python3 semu/tests/bench_simd.py --build "$B" --summary --checked \
    --workers 1 --samples 3 "$D"/sm120/single_writer_65536
```

在 CPU 4 上单线程执行 SM120 样本，校验输入与保护区后，在同一进程内预热 3 轮并采样 3 轮。fast scalar 中位数 14.635 s，SIMD 101.58 ms，LLVM 100.55 ms，LLVM 首次 110.04 ms。此处 SIMD 约 144 倍的差距包括同址读取合并与 CTA 内相同计算的复用，限于满足上面条件的单写入线程程序。

另在相同构建中对比广播 warp 的完整清零、按执行计划局部清零和局部清零加交错分派。以下为 `single_writer_65536` 的 SIMD 热态单次 launch 时间，单位为 ms，使用默认 `--fast-fallback=none`。单线程固定 CPU 19，4 线程固定在 CPU 16–19，8 线程固定在 CPU 16–23。为隔离调度改动，计时只运行 SIMD 组。各版本交替测五轮，每轮预热三次再采样七次，取各轮中位数的中位数。每轮均核对动态指令、访存及常量广播计数和重复执行结果，另用上游测试核对外部参考输出。

| 目标 | 1 线程完整 → 局部 | 4 线程完整 → 局部 → 交错 | 8 线程完整 → 局部 → 交错 |
|---|---:|---:|---:|
| SM90 | 145.28 → 26.23 | 53.20 → 17.70 → 7.64 | 31.01 → 33.28 → 5.27 |
| SM100 | 149.78 → 26.90 | 52.90 → 17.64 → 7.64 | 31.17 → 33.25 → 5.25 |
| SM120 | 150.05 → 29.15 | 53.77 → 17.82 → 8.35 | 31.14 → 33.16 → 5.51 |

这个样本每次启动有 65,536 个 CTA，完整清零仅 GPR 就写入 2 GiB。减少清零后，按原顺序领取 CTA 的 8 线程版本出现了更高的锁争用。交错分派只改变可证明独立的 CTA 顺序，单线程始终按原顺序执行。复测可将上面的 `bench_simd.py` 命令改为 `--summary --workers 8 --samples 7`，省略 `--checked`。公开基准还会运行 scalar 和可用的 LLVM 组，命令的墙钟时间包含其他后端的预热及验证，各组的 `median_ms` 只统计本组的 launch。

### Triton FP32 转 FP8 的单分片回归

从 Triton 3.7.1 的 `test_conversions.py::test_typeconvert_downcast` 中取分片 64。
原测试共有 256 个分片。这里每种格式只运行一个分片，每个分片保留全部
16,777,216 个元素、6 次启动和最后的逐元素断言。SM90、SM100、SM120
上的 E4M3 和 E5M2 近偶舍入均通过。另在 SM90 的 E4M3 分片上保存每次
启动的完整输入和优化前的模拟结果，用 1 和 6 个 worker 各执行一次
SIMD 与 LLVM，24 次重放均逐字节一致，包含输入和保护区。

以下对比使用 Clang 23 Release、`--summary` 和 CLI 默认的浮点策略。
基线与优化版使用同一套其余对象文件。优化版包含长向量块的指令额度补足、
32 位最小和最大值、无输入进位的高字 LEA，以及 FP8 打包。单线程固定
CPU 19，6 线程固定 CPU 16–21。计时只覆盖 C++ launch，单位为 ms。
分别在独立进程内测 SIMD 和 LLVM，每组先执行三次预热，单线程再测三次，
6 线程再测五次。各版本交替测三轮，表中取三轮中位数。
LLVM 首次包含编译。第一条和最后两条内核主要受指令额度补足影响。
第三条为 FP32 到 FP32 的复制，未观察到加速。

| SM90 内核 | 线程 | SIMD 热态前 → 后 | LLVM 热态前 → 后 | 新版 LLVM 首次 |
|---|---:|---:|---:|---:|
| 1 生成输入 | 6 | 47.98 → 20.43 | 41.11 → 13.49 | 69.9 |
| 2 直接转换 | 6 | 65.20 → 12.59 | 64.44 → 11.72 | 57.8 |
| 3 复制输入 | 6 | 11.25 → 11.31 | 10.97 → 12.60 | 21.6 |
| 4 软件参考转换 | 6 | 226.25 → 59.98 | 207.80 → 48.96 | 319.8 |
| 5 展开直接转换结果 | 6 | 26.65 → 20.97 | 20.62 → 14.11 | 46.2 |
| 6 展开参考结果 | 6 | 26.85 → 19.26 | 21.13 → 14.40 | 47.4 |
| 2 直接转换 | 1 | 371.33 → 52.88 | 368.66 → 50.05 | 94.1 |
| 4 软件参考转换 | 1 | 1,186.67 → 335.27 | 1,109.53 → 264.83 | 515.6 |

第 4 个内核的每个 warp 执行 1,072 条指令。单个线程的本地额度即将用完时，
此前多个 warp 可能在同一轮调度中一起退回标量路径，直到抵达下一个块。
补足额度后，1 和 6 个 worker 的向量指令数都为 17,317,888，
完整动态指令数都是 17,563,648。

复测时对上游源码制作临时副本。以下命令只生成 E4M3 分片，保存的回放文件
合计约 1.1 GiB。`bench_simd.py` 会另外执行标量组并比较输出。
去掉 `--semu-dump` 后，可将选择表达式里的 `float8e4nv` 换成
`(float8e5 and rtne and not b16)` 再测 E5M2。

```bash
T=../triton-3.7.1/python/test/unit/language/test_conversions.py
P=$(mktemp -d)
sed 's/for i in range(256)/for i in (64,)/' "$T" > "$P/single.py"
printf 'import pytest\n@pytest.fixture\ndef device(): return "cpu"\n' > "$P/conftest.py"
export PYTHONPATH="$PWD" PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 CUDA_VISIBLE_DEVICES=''
export TRITON_CACHE_DIR="$P/cache" OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
python3 -m pytest -q -p no:cacheprovider -p semu.tools.pytest_offline \
    --semu-target=sm90 --semu-bin="$B/cli/semu" --semu-map-cuda \
    --semu-execution=fast --semu-workers=6 --semu-instruction-limit=1900000000 \
    --semu-dump="$P/launches" "$P/single.py" \
    -k 'test_typeconvert_downcast and not clamping and float32 and float8e4nv'
taskset -c 16-21 python3 semu/tests/bench_simd.py --build "$B" --summary \
    --workers 6 --samples 5 "$P"/launches/00000{1,2,3,4,5,6}
```

### 多 CTA 的 Triton GEMM 和行归约

[四个额外 GEMM](../tests/triton_gemm.py) 必须用 `--case` 选择。
每个 CTA 用 4 个 warp，按 128×128×64 分块计算 `A @ B.T`，用 FP32 累加。
输入为 −4 到 4 的整数，即便使用 E4M3 也能精确编码，所有部分和的绝对值不超过 8192。
因此可用 NumPy 的 FP32 矩阵乘法逐值核对，不受分块求和顺序影响。
这组数据检查矩阵布局、传输、同步和累计，浮点边界另见[矩阵测试](MATRIX.md)。
三种架构共 12 份 cubin 均通过正确性模式的独立参考检查。

使用上文的 Release 构建和有 Triton 3.7.1 的 Python 环境。
以下命令生成输入，再运行一轮基准。归约每行包含 193 个有效元素，扩展至 4096 行。
在进程内计时之前，脚本先用独立的参考输出检查标量执行，每次预热和计时都核对全局内存和动态指令数。

```bash
export PYTHONPATH="$PWD" CUDA_VISIBLE_DEVICES=''
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
B=semu/build-rel
D=$(mktemp -d)
python3 semu/tools/triton_check.py --compile-only --keep "$D" \
    --case gemm_fp16_512x512x256 --case gemm_bf16_512x512x256 \
    --case gemm_fp8e4nv_512x512x256 --case gemm_fp16_1024x1024x512 \
    --case reduce_fp32
for arch in sm90 sm100 sm120; do
    taskset -c 22 python3 semu/tests/bench_simd.py --build "$B" --summary \
        --workers 1 --samples 5 "$D/$arch"/gemm_*_512x512x256
    taskset -c 16-21 python3 semu/tests/bench_simd.py --build "$B" --summary \
        --workers 6 --samples 7 --cli-samples 3 "$D/$arch/gemm_fp16_1024x1024x512"
    taskset -c 16-21 python3 semu/tests/bench_simd.py --build "$B" --summary \
        --workers 6 --samples 7 --cli-samples 3 --rows 4096 "$D/$arch/reduce_fp32"
done
```

下表在 Core Ultra 9 285K、Clang 和 LLVM 23.0.0git 上测量 512×512×256。
为隔离 `f166a96` 和 `fab1709` 的影响，固定其余目标文件，分别链接这两次改动前后的
异步复制、调度和矩阵实现。两版交替测试三轮，每轮预热三次再采样五次。
表中为单线程下各轮中位数的中位数，单位为毫秒。
LLVM 首次执行包含编译开销，其余列为热态。

| 架构 | 输入 | 改动前 SIMD | SIMD | 标量 | LLVM | LLVM 首次 |
|---|---|---:|---:|---:|---:|---:|
| SM90 | FP16 | 43.64 | 26.86 | 102.74 | 26.54 | 158.35 |
| SM90 | BF16 | 40.40 | 23.49 | 99.79 | 23.48 | 148.61 |
| SM90 | E4M3 | 27.12 | 15.54 | 74.31 | 15.46 | 68.80 |
| SM100 | FP16 | 44.21 | 30.54 | 116.09 | 30.39 | 129.24 |
| SM100 | BF16 | 41.83 | 28.20 | 113.95 | 28.32 | 126.25 |
| SM100 | E4M3 | 23.97 | 15.10 | 78.45 | 15.20 | 64.13 |
| SM120 | FP16 | 62.83 | 25.23 | 179.16 | 25.42 | 141.97 |
| SM120 | BF16 | 57.88 | 20.22 | 160.75 | 19.84 | 135.80 |
| SM120 | E4M3 | 79.89 | 45.52 | 106.10 | 45.54 | 129.32 |

下表使用改动后的版本和六个 worker。GEMM 为 1024×1024×512 的 FP16 输入。
进程内热态每轮采样七次，首轮启动标量组时创建线程池。
CLI 时间每轮采样三次，包括独立进程启动、解码、文件读写和参考输出检查。
每列分别取三轮中位数，后台编译任务可能影响耗时，单位为毫秒。

| 架构 | 算子 | 标量 | SIMD | LLVM | LLVM 首次 | CLI 标量 | CLI SIMD | CLI LLVM |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| SM90 | GEMM | 167.69 | 50.95 | 45.06 | 198.06 | 217.78 | 103.17 | 239.90 |
| SM90 | FP32 求和 | 102.58 | 10.09 | 9.66 | 40.52 | 150.58 | 35.57 | 65.40 |
| SM100 | GEMM | 189.76 | 58.95 | 59.39 | 192.48 | 220.34 | 108.40 | 232.72 |
| SM100 | FP32 求和 | 97.29 | 8.43 | 8.38 | 35.83 | 123.33 | 33.81 | 63.78 |
| SM120 | GEMM | 346.37 | 54.32 | 54.89 | 167.80 | 296.34 | 79.25 | 191.00 |
| SM120 | FP32 求和 | 144.70 | 13.01 | 11.34 | 43.49 | 165.94 | 36.53 | 67.95 |

两个向量后端共用矩阵实现。SM90 运行 HGMMA 或 QGMMA，SM100 运行 UTCHMMA 或 UTCQMMA
及 TMEM 指令，SM120 运行 HMMA 或 QMMA。大 GEMM 每次合并的全局访存从 8192 条增至
40960 条，其中 32768 条为 LDGSTS。单线程 GEMM 的两个后端热态用时接近。
SM120 行归约中 LLVM 热态节约约 1.7 毫秒，单独启动 CLI 时编译开销超过该收益。
独立进程重放建议从默认 SIMD 开始评估。

### 通用整数指令的操作数定位

SM100 的矩阵代码包含屏障轮询，轮询期间部分地址计算逐条执行。
`787eec3` 按三代架构共用的 `shape_variant` 编号，首次使用时通过
`std::call_once` 确定整数操作数位置及固定的修饰符类型。表中不保存解码器、
内核或操作数指针。立即数、寄存器索引、常量源、比较条件和有符号格式都取自当前指令。
[并发测试](../tests/test_integer.cpp) 让六个线程分别销毁和重建内核，并轮换使用三代解码器。

在上表版本上单独启用这项改动。将第一组单线程命令的输入换成
`"$D/$arch/gemm_fp16_1024x1024x512"`，固定 CPU 22，仍按三轮、每轮预热三次
并采样五次统计。表中为热态中位数，单位为毫秒。

| 架构 | 标量，改动前 → 后 | SIMD，改动前 → 后 | LLVM，改动前 → 后 |
|---|---:|---:|---:|
| SM90 | 742.91 → 703.00 | 198.39 → 196.62 | 196.88 → 195.58 |
| SM100 | 845.30 → 759.19 | 267.71 → 220.19 | 268.18 → 219.80 |
| SM120 | 1402.76 → 1376.22 | 200.62 → 198.08 | 198.53 → 196.16 |

同一批 577 份样本在改动前后通过了三后端完整状态核对。
另用 GCC 12 Release 同时关闭 LLVM 和 x86 专用指令，重放 577 份样本及 12 份六线程 GEMM。
对比 GCC 与 Clang 的 1154 份标量和 SIMD 报告，除计时外只有 45 个 INT8 样本的
`simd_instructions` 不同。关闭 AVX2 和 VNNI 后，这些矩阵乘法不计入向量指令。
动态指令数、合并访存数和额外轮询次数均一致。
