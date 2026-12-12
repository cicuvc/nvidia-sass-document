# RTX 5090 上的 LDGSTS 同址错序

**在 GB202 上，删掉三条占位中的任意一条都有可能破坏正确性。** 手写 SASS 和对 ptxas cubin 的原位替换都能复现。保留编译器原序列的对照组全部通过。这里测到的是修改后的 SASS 失去 PTX 要求的顺序，没有发现未修改的 ptxas 产物算错。

## 最直接的复现

本地设备 0 为 NVIDIA GeForce RTX 5090，驱动 615.71.10，ptxas V13.4.59。需要仓库汇编器、NumPy 和 CUDA 工具。在本目录运行，输出路径指向临时目录以保留原始记录。

```sh
export PATH=/usr/local/cuda-13.4/bin:$PATH
python3 patch_order.py --stride 128 --reps 64 --save /tmp/ordered128 --output /tmp/patch128.csv
python3 patch_order.py --stride 16 --reps 16 --output /tmp/patch16.csv
python3 correctness.py --output /tmp/correctness.csv
python3 correctness.py --spacing --grid 1024 --reps 8 --output /tmp/spacing.csv
```

[patch_order.py](patch_order.py) 从 [overwrite.ptx](overwrite.ptx) 生成四个变体。对每个变体只编译一次。从第一条 `@!PT LDS RZ, [RZ]` 开始，将连续的 0 至 3 条换成相同控制位的 NOP，fence 组最多替换 4 条。每轮轮换 launch 顺序。可用以下命令核对 WAW 组从三条减到两条的变化。

```sh
cuobjdump -sass /tmp/ordered128/waw.cubin > /tmp/ordered128/orig.sass
cuobjdump -sass /tmp/ordered128/waw-2.cubin > /tmp/ordered128/two.sass
diff -u /tmp/ordered128/{orig,two}.sass
```

本次核对了两个 stride 下全部变体的反汇编。只变更指定 PC 的指令，其他指令、PC、调度控制位均相同。脚本用 `--save` 时还保存每种配置首次失败的整个输出，每线程两个小端 uint32。对这 17 个缓冲区另用 struct.iter_unpack 复算，错误数和首个错误线程均与 CSV 一致。

## 为什么能定性

依据 [PTX ISA §8.9.1.1](https://docs.nvidia.com/cuda/parallel-thread-execution/#program-order-async-operations)，普通 cp.async 的异步操作排在同线程先前的普通指令之后。对于拷贝后的读取，显式执行 [cp.async.wait_all](https://docs.nvidia.com/cuda/parallel-thread-execution/#data-movement-and-conversion-instructions-cp-async-wait-group)。每个线程只有一次拷贝，没有多条未完成拷贝相互覆盖。普通 cp.async 使用 generic proxy。这个反例不需要引入跨 proxy 通信。

每 CTA 128 线程。线程 t 使用独占的 shared 槽 `sm + 1024 + t * stride`，复制 4 字节。旧值 O 为 `0x11000000 + 128 * blockIdx.x + t`，只读全局源的新值 G 为 `0xa5000000 + 4 * t`。两个取值范围不交。压力来自每 warp 连续 16 条 32 路 bank conflict 的 LDS，地址为 `sm + 18432 + 128 * lane`，由 warp 0 初始化，经 CTA 同步后只读，与所有目标槽分离。每线程输出的 x、y 也有独立地址。

下表中 C 包含 LDGSTS、LDGDEPBAR 和 DEPBAR.LE SB0,0，B 是 CTA 同步。省略的占位在 C 之前，fence 组在 MEMBAR 之前。

| 组 | 关键顺序 | 正确 (x, y) | 观测到的错误 |
|---|---|---|---|
| waw | 压力 → STS O → C → LDS x → B → LDS y | G, G | O, O |
| read | STS O → B → 压力 → LDS x → C → B → LDS y | O, G | G, G |
| war | 压力 → STS O → LDS x → C → B → LDS y | O, G | G, G 或 O, O |
| fence | 压力 → STS O → MEMBAR.SC.CTA → C → LDS x → B → LDS y | G, G | O, O |

read 隔离了 WAR。旧值早在压力段之前就已写好，拷贝前的 LDS 却读到了新值。waw 隔离了 WAW。等待完成后和 CTA 同步后都能看到旧值。两者合起来，单靠“拷贝后第一次 LDS 读得太早”解释不了。结果与 LDGSTS 的 shared 写入越过尚未处理完的早先访问一致。仅靠最终值无法区分实际仲裁次序、漏跟踪、转发或丢写等内部原因。

## ptxas 原位替换的结果

[目标 stride 128 字节](patch_order_128.csv)，每格为 64 次 launch × 1024 CTA × 128 线程中发生错误的线程样本数，分母 8,388,608。每个线程只计一次。线程间错误相关，不能当成独立的概率试验。

| 组 | 留 0 条 | 留 1 条 | 留 2 条 | 留 3 条 | 留 4 条 |
|---|---:|---:|---:|---:|---:|
| waw | 1,013,220 | 175,190 | 328 | 0 | — |
| read | 1,170,269 | 210,026 | 72 | 0 | — |
| war | 1,165,575 | 251,947 | 80 | 0 | — |
| fence | 1,312 | 0 | 0 | 0 | 0 |

只删第一条时，waw、read、war 分别有 19、3、5 次 launch 出错。waw 第 1 轮（从 0 编号），全局线程 109456 到 109471 恰好是同一 warp 的高半。第一个线程两次都读到 `0x1101ab90`，应为 `0xa5000040`。read 第 0 轮，线程 26064 的 x 和 y 均为 `0xa5000140`，而 x 应为 `0x110065d0`。所有失败字都是本线程对应的旧值或新值。

[目标 stride 16 字节](patch_order_16.csv)，每格 2,097,152 个线程样本。waw 和 read 在留 0 条时分别错 202,424 和 228,878，留 1 条时错 60,438 和 64,246，留 2 或 3 条时均未出错。错误率依赖访问模式与并发。小 grid 或短跑很容易漏掉只删一条的情况。

## 手写 SASS 对照

[correctness.py](correctness.py) 以 `strict_deps=True` 汇编。对拷贝前的目标 LDS 使用独立写记分牌，在最终输出前等待。读回三组数据，分别为拷贝前的 LDS（没有时为旧值寄存器）、等待后的 LDS 和再经 CTA 同步的 LDS。fence 组使用 MEMBAR.ALL.CTA。CSV 的 actual、expected 是首个错误样本三组数据的小端字节串。

[主扫描](correctness.csv) 覆盖 4 种顺序、32/64/128 位及 BYPASS.128、两种 stride、0 或 16 条压力 LDS、全 warp / 奇数 lane / 仅 lane 31 拷贝。每种占位方式 192 个组合，共 50,331,648 个线程样本。保留占位全对，原位 NOP 错 715,062，直接省略错 703,776。所有错误字均落在对应的 O、G 中。两次拷贝后读取从未互相矛盾。本轮 BYPASS.128 没有错误，不能外推为无需占位。

[间距扫描](spacing.csv) 固定 16 条压力 LDS，全 warp 拷贝，32 或 128 位，stride 16 或 128，waw、read、war 三组。下表每种排列汇总 12,582,912 个线程样本。D 代表 dummy LDS，N 代表 NOP。

| 插入顺序 | 错误线程样本 |
|---|---:|
| DDD | 0 |
| DDN / DND / NDD | 41 / 49 / 165 |
| DNN / NDN / NND | 261,587 / 261,810 / 259,268 |
| NNN | 1,422,584 |
| 三条 NOP，各设 stall 13 | 1,291,870 |
| 三条 SHFL.BFLY，或三条独立地址的有效 LDS | 各 0 |
| 三条全假 LDG、STG、STS，或三条全假 @!P0 LDS | 各 0 |

CSV 中 H、A、X、Y、Z、P 分别对应最后两行的六种指令。wait 组只测 read 和 war，在第一个 NOP 上显式 req 等待拷贝前目标 LDS 的写记分牌 SB1，随后再发两条 NOP。8,388,608 个线程样本全对。

## 对原假说的约束

[实验前的假说](HYPOTHESIS.md)预期的同线程错序已出现，三条这种距离在 5090 上也有实际作用。延长普通 NOP 的 stall 仍出错，SHFL 及多种零有效 lane 的请求却能消除本轮错误。这与某类请求推进 shared 路径、限制 LDGSTS 超越早先访问的模型相符。当前实验没有测出物理槽数、是否 2+2 或 4+4 分组，也没有把跨 launch 的四周期状态与该错误建立因果联系。fence 组仅能说明把四条全删会出错，尚未证明需要四条。后续[在 H100 上也复现了两种错序](H100_RESULTS.md)。另见[与早期流水线研究的对照及 lane 掩码实验](PIPELINE.md)。B200 仍未验证。
