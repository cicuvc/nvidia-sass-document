# QMD slot 0/3 使用自有缓冲区作为 constant memory

2026-12-26，RTX 5090，驱动 615.71.10，CUDA 13.1（V13.1.115）。
本实验直接构造 384 B QMD 并注入 compute channel，让：

- QMD constant-buffer slot 0 指向自有 `cudaMalloc` 的 912 B CB0 镜像；
- QMD constant-buffer slot 3 指向自有 `cudaMalloc` 的 16 B CB3 常量缓冲区；
- QMD program pointer 指向放到 pinned arena 的手工代码；

观察 kernel 是否能启动，以及 `LDC c[0x0]` / `LDC c[0x3]` 是否读我们的数据。

**结果：可以。** driver CB0/CB3 基线、仅自定义 CB3、仅自定义 CB0、CB0+CB3
同时自定义全部 SUCCESS；CB0+CB3 同时自定义又用 5 个独立进程复测，5/5 SUCCESS。
没有 timeout、CUDA fault 或 channel 卡死。

## QMD 描述符与 kernel

`target/qmdconst_kernel.cu` 编译为：

```text
Function qmdconst: REG:8 STACK:0 SHARED:0 LOCAL:0
```

关键 SASS：

```text
LDC R1,  c[0x0][0x37c]        stack/frame pointer from CB0
S2R R2,  SR_TID.X
LDCU.64  UR6, c[0x0][0x380]   output pointer parameter from CB0
LDCU.64  UR4, c[0x0][0x358]   default global descriptor from CB0
LDC R5,  c[0x3][R0]           qconst[tid] from CB3
STG.E desc[UR4][R2.64], R5
```

QMD 5.0 descriptor 编码（`i=0` 为 CB0，`i=3` 为 CB3）：

```python
lo = (va >> 6) & 0xffffffff
hi = ((va >> 38) & 0x7ffff) | ((size_bytes >> 4) << 19)
valid_bit = 1 << (4 * i)       # qmd[+0xe8] bit 0 / bit 12
```

`target/cblaunch.cu` 对 `CB_KERNEL=qmdconst`：

1. 正常 launch 一次 `qmdconst_ref`，取得 context/channel 与 driver QMD 基线；
2. 把从 `qmdconst_kernel.cubin` 提取的 384 B SASS 放到 pinned arena；
3. 手工构造 QMD、代码指针、grid/block/regcount、QMD semaphore 与提交段；
4. `CB0_CUSTOM=1` 时用自有 912 B buffer 替换 slot 0；
5. `CB3_CUSTOM=1` 时用自有 16 B buffer 替换 slot 3；
6. 通过仓库已有的 `injectraw` 机制提交并等待报告 semaphore。

注入段本身不含写入这两个 custom buffer 的 DMA；buffer 内容在注入前已写好。

## 模式矩阵

初始 driver CB3 内容：

```text
11111111 22222222 33333333 44444444
```

自有 CB3 内容：

```text
cafebabe 12345678 a5a55a5a deadbeef
```

自有 CB0 是 912 B buffer，`+0x37c=0x00fffdc0`，`+0x380` 写入另一个
`cudaMalloc` 输出指针 `d_ref`；driver CB0 的 `+0x380` 则是 `d_out`。

| CB0 | CB3 | 观察到的 kernel 输出 | 归因 |
|---|---|---|---|
| driver | driver | `11111111 22222222 33333333 44444444` | 基线 |
| driver | **custom** | `cafebabe 12345678 a5a55a5a deadbeef` | CB3 来自自有 buffer |
| **custom** | driver | `d_ref` 得到 `11111111 ...`，`d_out` 未写 | 参数指针来自自有 CB0 |
| **custom** | **custom** | `d_ref` 得到 `cafebabe 12345678 a5a55a5a deadbeef` | CB0、CB3 都来自自有 buffer |

最后一行的独立进程结果：

```text
process=1 rc=0 kernel=qmdconst SUCCESS
process=2 rc=0 kernel=qmdconst SUCCESS
process=3 rc=0 kernel=qmdconst SUCCESS
process=4 rc=0 kernel=qmdconst SUCCESS
process=5 rc=0 kernel=qmdconst SUCCESS
```

## 一份同时自定义的 QMD

样本 `CB0_CUSTOM=1 CB3_CUSTOM=1`：

```text
custom CB0 VA = 0x7f68fb200a00
CB0 +0xa8     = 0xa3ec8028
CB0 +0xac     = 0x01c801fd
decoded       = 0x7f68fb200a00, size=0x390, valid=1

custom CB3 VA = 0x7f68fb200800
CB3 +0xc0     = 0xa3ec8020
CB3 +0xc4     = 0x000801fd
decoded       = 0x7f68fb200800, size=0x10, valid=1

QMD +0xe8     = 0x1001       # valid slot 0 and slot 3
```

离线解析注入段 `out/cblaunch-0.bin` 得到同一结果；最终活动 QMD 是段内第二个
`0x318` 记录。

## 对旧结论的更正

旧 Phase 12 曾据“低 38 位别名不可读”和失败的 hand-built bank，推断 SM 常量路径
只能读取 GSP 分配的 driver bank。该结论对当前 GB202/QMD 5.0 路径不成立：正常
`cudaMalloc` 的完整 57-bit GPU VA 可以写入 QMD slot 0/3 的 19-bit upper field，
并直接被 `LDC c[0x0]` / `LDC c[0x3]` 读取。

旧实验失败的关键是高位没有按完整 QMD 5.0 字段传递，而不是 `cudaMalloc` buffer
本身不能被 constant path 访问。这里没有使用低 38 位截断别名或固定 `0x1fe` 高位。

## 复现

```bash
cd launchprobe
make libnvtrace.so target/cblaunch target/qmdconst_kernel.cubin
d=$(mktemp -d /tmp/qmdconst.XXXXXXXX)
mkdir "$d/out"
CUDA_VISIBLE_DEVICES=GPU-... \
LD_PRELOAD="$PWD/libnvtrace.so" \
NVTRACE_OUT="$d/out/log" NVTRACE_DUMP_DIR="$d/out" \
NVTRACE_TRAP=1 NVTRACE_TRAP_ALL=1 \
CB_KERNEL=qmdconst CB0_CUSTOM=1 CB3_CUSTOM=1 \
timeout 30s ./target/cblaunch
```

预期末行是 `[cblaunch] kernel=qmdconst SUCCESS`。`CB0_CUSTOM` / `CB3_CUSTOM`
可分别省略以复现上面的隔离矩阵。

## 边界

- QMD 的 context/channel、GPFIFO 注入、doorbell 和 staging slot 仍来自正常 CUDA
  基础设施；本实验替换的是 QMD 的 constant-buffer 描述符和程序体。
- `cudaMalloc` buffer 的物理页归属仍未知。本结论只说明其完整 GPU VA 可作为
  QMD 5.0 CB0/CB3 绑定并由 SM `LDC` 读取。
- 结果已在驱动 615.71.10 上验证；不同驱动或固件不能仅凭该实验推断。

后续[从头构造提交实验](CB0_FROM_SCRATCH.md)已移除 reference launch 模板：代码、
CB0、CB3、QMD 和完整命令段都在进程内构造，最终 5/5 成功。
