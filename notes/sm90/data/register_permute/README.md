# SM90 寄存器 GATHER 和 SCATTER 实测

<!-- notes-status -->
**Status:** active
**Evidence:** sm90-silicon
**Tier confidence:** high<br>
**Last verified:** 2026-12-27<br>
**Probe:** `semu/tests/register_permute.py`, `semu/tests/h100_smoke.py --permute`<br>
**Open items:** 仍未确定哪些编译器或库会生成这些指令<br>
**Audit:** `tools/notes_audit.py`

[原始数据](controls.json.xz)包含 Modal H100 的 8 个单 CTA 功能核，以及在 H800 SXM5
上复测的两个核。H800 的 OEM 名称为 NVIDIA L20Y。两机使用完全相同的 cubin、输入、
启动参数和布局，重复的两份读回逐字节相同。归档保留每项的 SHA-256，按内容去重。
H800 的诊断脚本和批次摘要、设备属性、诊断 ID 记录在 `batches[1]`。
H100 由 Modal 显式申请，运行器只返回内存映像，未查询具体板型。

| H100 样本 | 线程 | 目标指令 | 32 位结果 | 核对内容 |
|---|---:|---:|---:|---|
| `gather/roles` | 32 | 5 | 160 | 逐个置零源寄存器，改变旧 `Rd` |
| `gather/packing` | 96 | 96 | 9,216 | 元素标签、索引高位、来源半字、目的字节和随机输入 |
| `gather/offsets` | 64 | 123 | 7,872 | 所有合法位宽、组数和元数据起点组合，含奇数起点 |
| `scatter/roles` | 32 | 4 | 128 | 数据、索引、未命中位置和旧 `Rd` |
| `scatter/windows` | 128 | 202 | 25,856 | 不同 lane 的独立数据、窗口、掩码和索引切片 |
| `scatter/pairs` | 512 | 39 | 19,968 | 两轮有序索引对 0–15，改变索引在 `Rb` 中的位置 |
| `scatter/limits` | 128 | 123 | 15,744 | 52 种格式的首末窗口、非零中间窗口和掩码 |
| `column` | 64 | 35 | 2,240 | `1×64×1` CTA，区分 lane 与 X 坐标，另测谓词、零寄存器和寄存器别名 |
| 合计 | | | **81,184** | [GATHER](../../instr/gather.md) 18,272 个，[SCATTER](../../instr/scatter.md) 62,912 个 |

H800 仅重复 `gather/offsets` 和 `scatter/limits`，共 23,616 个结果。
H100 样本按指令字去重后有 223 个 GATHER 和 291 个 SCATTER。
输出位置包括 `column` 中 448 个谓词关闭时的目的字，其余 80,736 个位置的指令谓词均为真。
统计排除了每个线程的四个输入回读字。三种 semu 模式和两个独立的 Python 指令模型均
与原始读回一致。代码位置见 [C++](../../../../semu/src/interpreter/common/register_permute.cpp)、
[Python GATHER](../../../../tools/decode_gather.py) 和
[Python SCATTER](../../../../tools/decode_scatter.py)。

## 在 CPU 上复查

从仓库根目录执行，`--out` 可省略。保留输出时目录必须是新路径。

```bash
python3 semu/tests/register_permute.py --cli semu/build-rel/cli/semu \
    --out /tmp/semu-sm90-permute
python3 semu/tests/register_permute.py --cli semu/build-rel/cli/semu --sweep
```

第一条命令从归档的机器码解出目标指令，用独立的编码器检查操作数字段，重建
`probe.sass`，以严格依赖检查重新汇编并比对完整 cubin。CUDA 13.1 的 `cuobjdump -sass`
在这些位置只打印十六进制编码。探针另有四个 MOV 对照，每次执行前用 `R11` 初始化
`R12`，目标从 `R8–R10` 取数，写回 `R12`。`column` 另用 `RZ` 和 `R12` 作源，
以 `threadIdx.y < 19` 产生 P0，覆盖 `@P0` 和 `@!P0`。每条指令输出一行连续的 32 位字，
地址独立于指令结果。机制模式使用 `--hazards=trap`，另查竞争报告。

`--sweep` 额外在 CPU 上固定 `@PT`、寄存器号和调度字段。`semu_probe` 只解码并统计
532,480 种字段组合，其中 525,774 种非法组合不会进入任何核。独立编码器生成全部
合法形式，GATHER 有 984 种，SCATTER 有 5,722 种，每种使用 256 个线程输入，
每模式比较 1,716,736 个结果。此项检验实现与参考模型的一致性。
谓词、读写别名、`RZ` 和架构隔离见 [整数单测](../../../../semu/tests/test_integer.cpp)。

## 真机复现范围

[H100 入口](../../../../semu/tests/h100_smoke.py)的 `--permute` 只重建表中八项。
[H800 打包工具](../../../../semu/tools/h800/build.py)的 `--suite permute`
仅生成两个已经 H100 校对过的正例。打包命令不提交任务。

```bash
python3 -m semu.tools.h800.build --device 2 --suite permute \
    --out /tmp/semu-sm90-permute-pack
```

本次两台设备都没有做时序测量、依赖破坏或故障探测。SM100 的编码和实现范围另行核对。
这些结果与 TMA 的 GATHER4、SCATTER4 及由普通访存实现的 Triton 算子分别计数。
