# 从头构造 QMD 与命令段并提交 launch

2026-12-26，RTX 5090，驱动 615.71.10，CUDA 13.1（V13.1.115）。
[`target/construct.cu`](target/construct.cu) 已从旧 Phase 10 的失败状态修复为可运行的
from-scratch 提交路径；最终版本连续 5 个独立进程全部 SUCCESS。

**结论：不 replay 任何正常 kernel 的 launch 模板，只做 context/channel 预热与
QMD ring 槽发现，就能自行构造代码、CB0、CB3、QMD 和整段命令并成功启动 kernel。**

本实验仍然通过仓库现有 tracer 的 `injectraw` 把 208-dword 自建段写入 pushbuffer、
更新 GPFIFO/GPPut 并敲 doorbell；没有绕过 tracer 手工写 MMIO doorbell。这里的
“从头构造”是指 launch 内容完全由进程构造，不借用任何已捕获提交的内容。

## 进程内构造内容

| 对象 | 生成方式 |
|---|---|
| kernel SASS | `tools/gen_construct_kernel.py`，仓库 assembler 显式编码 7 条指令 / 112 B |
| QMD CB0 | `cudaMalloc` 912 B；`+0x37c=0x00fffdc0`，`+0x380=out_va` |
| QMD CB3 | `cudaMalloc` 16 B；`cafebabe 12345678 a5a55a5a deadbeef` |
| QMD | 96 dwords 在 `construct.cu` 中逐字段构造 |
| 提交段 | 208 dwords：sema-A、spacer QMD、实际 QMD、report sema |

kernel 的 7 条 SASS：

```text
LDCU.64 {UR4,UR5}, c[0x0][0x358]   default global descriptor from custom CB0
LDC.64  {R2,R3},   c[0x0][0x380]   output pointer from custom CB0
LDC.64  {R8,R9},   c[0x3][RZ]      first two words from custom CB3
LDC.64  {R10,R11}, c[0x3][RZ+0x8]  next two words from custom CB3
STG.E.64 desc[...][{R2,R3}+0x0], {R8,R9}
STG.E.64 desc[...][{R2,R3}+0x8], {R10,R11}
EXIT
```

输出地址没有烧进 SASS 立即数，而是从 custom CB0 读取；写入的四个值全部来自
custom CB3。因此成功结果同时证明 QMD slot 0 和 slot 3 都使用了指定缓冲区。

## 一次成功样本

```text
[construct] qmd ring slot=0x207208800 -> staging at 0x207209000
[construct] arena=0x7f59ef200000 out=0x7f59ef000400
            cb0=0x7f59ef000600 cb3=0x7f59ef000a00
[gen] 7 instructions, 112 bytes
[construct] segment 208 dwords written
[construct] report sema = 0xdead0001 (SIGNALED)
[construct] out = cafebabe 12345678 a5a55a5a deadbeef (memcpy ok)
[construct] SUCCESS
```

离线解析同一段中的最终 QMD：

```text
CB0 +0xa8 = 0x67bc0018
CB0 +0xac = 0x01c801fd
decoded   = 0x7f59ef000600, size=0x390, valid=1

CB3 +0xc0 = 0x67bc0028
CB3 +0xc4 = 0x000801fd
decoded   = 0x7f59ef000a00, size=0x10, valid=1

QMD +0xe8 = 0x1001
```

最终 5 个独立进程均退出码 0：

```text
process=1 rc=0 out = cafebabe 12345678 a5a55a5a deadbeef [construct] SUCCESS
process=2 rc=0 out = cafebabe 12345678 a5a55a5a deadbeef [construct] SUCCESS
process=3 rc=0 out = cafebabe 12345678 a5a55a5a deadbeef [construct] SUCCESS
process=4 rc=0 out = cafebabe 12345678 a5a55a5a deadbeef [construct] SUCCESS
process=5 rc=0 out = cafebabe 12345678 a5a55a5a deadbeef [construct] SUCCESS
```

## 与上一阶段的关系

[QMD 自定义 constant buffer 实验](CB0_QMD_CUSTOM.md)替换的是正常 reference launch
生成的 QMD 中的 CB0/CB3。本实验进一步移除了该 launch 模板：

- 不再读取或复用 driver launch 段的代码指针、QMD 字段或常量描述符；
- 只用 `warm` + `dumpc` 建立 context/channel，并从 `c[0x0][0x148]` 找出当前
  QMD ring 槽；
- 最终段中的所有字段、代码和缓冲区均由进程自己提供。

因此，旧 Phase 10/12 中“`construct.cu` 永远失败”的状态已过期；旧失败根因仍是
custom bank 高位/描述符编码错误，而不是 from-scratch 段本身不可执行。

## 复现

```bash
cd launchprobe
make libnvtrace.so target/construct
d=$(mktemp -d /tmp/construct.XXXXXXXX)
mkdir "$d/out"
CUDA_VISIBLE_DEVICES=GPU-... \
LD_PRELOAD="$PWD/libnvtrace.so" \
NVTRACE_OUT="$d/out/log" NVTRACE_DUMP_DIR="$d/out" \
NVTRACE_TRAP=1 NVTRACE_TRAP_ALL=1 \
timeout 30s ./target/construct
```

预期末行是 `[construct] SUCCESS`。

## 剩余边界

- context/channel 创建、QMD ring 槽定位，以及最终把段写入 pushbuffer / 更新
  GPFIFO / 敲 doorbell，仍由 CUDA runtime 和现有 tracer 完成。
- 若要做到完全不依赖预加载 tracer，下一步必须自行获得或重建 channel 的
  pushbuffer、GPFIFO、userd 与 doorbell 映射，并直接提交 GPFIFO entry。
