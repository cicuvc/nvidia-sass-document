# GB202 上的 bindless LDC 和 LDCU

[GB202 性能对照](LDC_CX_TIMING.md)覆盖描述符装载、依赖链和多 warp 吞吐。

2026-12-27，RTX 5090，sm_120，驱动 615.71.10。接续 [CB3 绑定](CB0_CONST.md)
与[自建 QMD](CB0_FROM_SCRATCH.md) 的工作。

**普通 CUDA Driver API launch 可以直接运行手写的 `LDC Rd, cx[URa][...]`。**
两个输入都是当前 CUDA context 内独立分配的普通 device buffer。host 把各自的
VA 和长度打包为两个 64 位参数。kernel 用 CB0 读取参数，再通过两个不同的
UR 对访问输入。未声明用户常量、未向 driver 申请特殊 handle、未手动绑定输入到
QMD 槽位，也没有注入命令。这里使用手写 cubin，nvcc 自动选指令的情况见下方对照。

## 描述符线索

Mesa NVK 对 Hopper 及之后的 GPU 使用 [第二代 bindless cbuf 格式](https://github.com/chaotic-cx/mesa-mirror/blob/83f308a58e9c16c5730690944be77f639149bb1d/src/nouveau/vulkan/nvk_descriptor_types.h#L108-L178)。
[Vulkan UBO 的动态索引路径](https://github.com/chaotic-cx/mesa-mirror/blob/83f308a58e9c16c5730690944be77f639149bb1d/src/nouveau/vulkan/nvk_nir_lower_descriptors.c#L772-L787)
取得 64 位 handle，NAK 的 [ldcx_nv 降低过程](https://github.com/chaotic-cx/mesa-mirror/blob/83f308a58e9c16c5730690944be77f639149bb1d/src/nouveau/compiler/nak/from_nir.rs#L3647-L3676)
和 [OpLdc 编码器](https://github.com/chaotic-cx/mesa-mirror/blob/83f308a58e9c16c5730690944be77f639149bb1d/src/nouveau/compiler/nak/sm70_encode.rs#L3552-L3583)
给出了对应指令。典型用途是运行时选择一个 uniform buffer，再执行带偏移的读取。
纹理对象 handle 和全局访存的 `desc[UR4]` 均与这里的 CX 操作数分开。

输入 VA 按 64 B 对齐，size 按 16 B 对齐，本例为 256 B。取 NVK 描述符的
首个 64 位字，布局恰好与 [QMD 5.0 常量槽的地址和大小](CB0_VA.md) 一致。

```python
handle = (va >> 6) | ((size_bytes >> 4) << 51)
```

低 51 位为地址，最高 13 位为长度。位宽来自公开格式。本次只验证这一构造在
256 B 的合法范围内有效，没有验证大小字段的边界行为或早于 Hopper 的硬件。

## 单次 launch 双缓冲区验证

[probe_ldc_cx.py](tools/probe_ldc_cx.py) 用仓库汇编器的 `c[UR6]` 语法。
CUDA 13.4 cuobjdump 将同一编码打印为 `cx[UR6]`。第一对为 UR6/7，第二对为 UR12/13。
在 sm_120 dump 中，`ldc_ur__URRzI` 和 `ldc_ur__URnonRzI` 都要求 IA 模式，
描述符占偶数起始的 64 位 UR 对。第二个括号里是字节偏移。

| cuobjdump 指令 | 每个 lane 的预期结果，以 uint32 数组计 |
|---|---|
| `LDC R12, cx[UR6][0x4]` | A[1] |
| `LDC R13, cx[UR6][R5+0x8]` | A[lane+2]，R5 = 4 × lane |
| `LDCU UR10, cx[UR6][UR8+0x4]` | A[5]，UR8 = 16 |
| `LDC R15, cx[UR12][R5+0xc]` | B[lane+3] |

两个输入有不同标记，且每个字都不同。每个进程依次传入 A/B、B/A、A/B，
每次清空输出并逐 lane 检查四个结果。3 个独立进程共 9 次 launch，全部通过。
初版直接从 UR10 送 IADD3，曾读到 0。沿用 [LDCU 探针](../tests/asm_construct/probe_ldcu_variants.py)
的做法在等待 SB3 时先读一次 UR10 到临时 UR11，再由 IADD3 读取 UR10。
这个安排只用于保证读回可靠，未隔离首读问题的机制。

## CUDA 前端对照

CUDA 13.1 与 13.4 分别编译 sm_90、sm_120。每组都测试 uniform 和逐线程索引。
下表列实际数据读取，省略参数装载与输出。Hopper 仅做离线反汇编。

| 输入 | sm_90 | sm_120 |
|---|---|---|
| [用户常量数组](target/ldc_lowering.cu) | `LDC R5, c[0x3][R0]` | 同左 |
| [按值传入的 `__grid_constant__`](target/ldc_lowering.cu) | `LDC R5, c[0x0][R0+0x218]` | `LDC R5, c[0x0][R0+0x388]` |
| [PTX .ptr .const 与 ld.const](target/ldc_ptr_const.ptx) | `LDG.E.CONSTANT` | 同左 |

[PTX 常量空间规范](https://docs.nvidia.com/cuda/archive/13.4.2/parallel-thread-execution/index.html#constant-state-space)
允许用参数传递常量空间指针。上述实验说明这个写法不保证产生 CX。固定槽位的动态
字节偏移也不等于动态描述符。另用 CUDA 13.4 cuobjdump 扫描当时工作区的 111 个
现有 cubin 文件，未找到以 UR 为第一索引的 LDC/ULDC/LDCU。样本可能重复，不能据此
排除其他 CUDA 编译路径。后续查真实 shader 时建议同时搜 `cx[UR` 与 `c[UR`。

## 复现

从仓库根目录运行。GPU 部分选用 sm_120 设备。传 `--emit` 只组装和写文件。

```bash
d=$(mktemp -d)
python3 launchprobe/tools/probe_ldc_cx.py --emit "$d/cx.cubin"
/usr/local/cuda-13.4/bin/cuobjdump -sass "$d/cx.cubin" | grep -F 'cx[UR'
CUDA_VISIBLE_DEVICES=0 python3 launchprobe/tools/probe_ldc_cx.py
for v in 13.1 13.4; do
  b=/usr/local/cuda-$v/bin
  for sm in 90 120; do
    "$b/nvcc" -O3 -arch=sm_$sm -cubin launchprobe/target/ldc_lowering.cu -o "$d/ctrl.cubin"
    "$b/ptxas" -arch=sm_$sm launchprobe/target/ldc_ptr_const.ptx -o "$d/ptr.cubin"
    for f in ctrl ptr; do
      "$b/cuobjdump" -sass "$d/$f.cubin" | grep -E 'Function|LDC|LDG'
    done
  done
done
```
