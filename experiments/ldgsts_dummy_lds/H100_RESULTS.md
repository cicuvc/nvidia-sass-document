# H100 上的 LDGSTS 同址错序

**H100 上保留两条 dummy LDS 仍会算错。** 当目标 stride 为 128 B，只把第一条 `@!PT LDS RZ, [RZ]` 原位换成 NOP，就能分别观察到先前 STS 的旧值留到最后，以及先前 LDS 读到拷贝后的新值。全部未修改的编译器产物通过。结果与 [RTX 5090](CORRECTNESS.md) 一致，错误率不同。

## 实验设计

本地 CUDA 13.4，ptxas V13.4.59，Modal client 1.4.2。远端为 NVIDIA H100 80GB HBM3，驱动 620.70.06，NumPy 2.5.5。运行 [patch_order_sm90.py](patch_order_sm90.py) 会重新写入本目录两份 CSV，另在临时目录保留 PTX、cubin、SASS 和每种出错配置的首次失败输出。

```sh
export PATH="$HOME/miniconda3/envs/blkw/bin:/usr/local/cuda-13.4/bin:$PATH"
cd experiments/ldgsts_dummy_lds
modal run patch_order_sm90.py
```

从 [overwrite.ptx](overwrite.ptx) 和 [5090 的变体生成器](patch_order.py) 取得 PTX，修改 target 为 sm_90，在本地用 ptxas -arch=sm_90 编译。每种顺序与 stride 只编译一次。从第一条占位开始替换连续前缀。对 8 份原版和 26 份替换版逐条核对反汇编。保留全部 PC 和调度位，只有指定位置的 dummy LDS 变为 NOP。原版均有 16 条访问 [R6] 的压力 LDS，唯一的 LDGSTS 及同址 LDS、STS 均使用 [R7]。等待序列为 LDGDEPBAR 和 DEPBAR.LE SB0, 0。

每个线程 t 使用独立的目标槽。旧值 O 为 0x11000000 加全局线程号，新值 G 为 0xa5000000 加 4 × CTA 内线程号。每个 warp 在独立于目标的只读区制造 32 路 bank conflict。C 表示一次 4 字节 cp.async 加 wait_all，B 表示 CTA 同步。D 插在 C 前，fence 组插在 MEMBAR 前。

| 组 | 省去占位的顺序 | 预期 (x,y) | 错误 (x,y) |
|---|---|---|---|
| waw | 压力 → STS O → C → LDS x → B → LDS y | G,G | O,O |
| read | STS O → B → 压力 → LDS x → C → B → LDS y | O,G | G,G |
| war | 压力 → STS O → LDS x → C → B → LDS y | O,G | G,G 或 O,O |
| fence | 压力 → STS O → MEMBAR.SC.CTA → C → LDS x → B → LDS y | G,G | O,O |

先用 8 个 CTA 验证每份原版，再用 1024 CTA × 128 线程轮换各版本的 launch 顺序。下表每格为错误线程样本数，括号内为发生错误的 launch 数。单个线程出现两个错误也只计一次。线程之间的错误存在相关性。

## 结果

[目标 stride 128 B](patch_order_sm90_128.csv)，每格 64 次 launch，共 8,388,608 个线程样本。

| 组 | 留 0 条 | 留 1 条 | 留 2 条 | 留 3 条 | 留 4 条 |
|---|---:|---:|---:|---:|---:|
| waw | 3,860,148 (64) | 641,131 (64) | 72 (5) | 0 | — |
| read | 4,136,327 (64) | 720,638 (64) | 8 (1) | 0 | — |
| war | 3,943,872 (64) | 692,917 (64) | 0 | 0 | — |
| fence | 3,040 (48) | 0 | 0 | 0 | 0 |

留两条时，waw 五次失败的首个坏线程都位于同一 CTA 的同一 warp。第 10 轮（从 0 起）线程 29936–29951 对应 lane 16–31，首个线程两次均读到 `0x110074f0`，应为 `0xa50001c0`。read 第 1 轮线程 34664–34671 对应 lane 8–15，首个线程两次都读到 `0xa50001a0`，拷贝前的 x 应为 `0x11008768`。这些范围由原始输出复核得出。

[目标 stride 16 B](patch_order_sm90_16.csv)，每格 16 次 launch，共 2,097,152 个线程样本。

| 组 | 留 0 条 | 留 1 条 | 留 2 条 | 留 3 条 | 留 4 条 |
|---|---:|---:|---:|---:|---:|
| waw | 886,120 (16) | 216,020 (16) | 0 | 0 | — |
| read | 964,800 (16) | 253,530 (16) | 0 | 0 | — |
| war | 701,528 (16) | 142,534 (16) | 0 | 0 | — |
| fence | 1,728 (15) | 0 | 0 | 0 | 0 |

所有输出均限于本线程的 O 或 G。对 16 份首次失败缓冲区，使用本地 struct.iter_unpack 独立复算了每个输出的错误数和首例，与远端 NumPy 结果一致。两份 CSV 合计 1360 行数据，每个配置与轮次各有唯一记录。

H100 与 5090 均能用一次替换破坏同线程顺序。两卡的 [LSU 准入容量](QUEUES.md) 不同，不能直接用这一容量推算所需占位数。该结果不能确定物理队列结构，或证明此前测得的四周期是错序的直接原因。fence 组只在四条全部替换时出错，尚无法确定四条是否都需要。

## 未改 cubin 的 SHA256

```text
waw-128 632984e87376060e9a9d6d30fa4b5bceed8b81ee0760b49147058dd2eb3f88d2
read-128 8d33f06c5dc2c4a1db4fc7db29f3103abe77bc7b437b1bb7773db1c1ecb5b443
war-128 7a3ad242c0994aa2d7e7a0c2fc04432da002b993adc9e136433fc2ad4e49027b
fence-128 7285e0b1c3a3cf92ff8467780e9fcd3ca3ea31be2c369487ca98dfdbe0294ea2
waw-16 cd9f055e9915c102bb707fa120d09eca71616cabdcc23f86853f3f2bbc4ace77
read-16 e4d7ba413badf1b9380c647e945f042141a2aba36ceb5c1fa30d282cb01aa339
war-16 6ee3a2cb97637509e4f3801284a2dc6b1554cd1df80e85e89b252f3ba431fe23
fence-16 3389dd2560456bd1145aebdb67329a672ae33ef0b7cef79993b3edf67b035733
```
