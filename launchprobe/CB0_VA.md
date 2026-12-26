# GB202 的 QMD 5.0 常量缓冲区地址

2026-12-26，RTX 5090，驱动 615.71.10，CUDA 13.1。8 个独立进程各运行
`target/multilaunch.cu` 的一次预热和一次正式 launch（参数 `1`）。8 次运行均通过
输出检查。仅记录普通 CUDA 提交，离线解析，无注入、重放或对推算地址的读写。

**16/16 次 CB0 基址与同一段内 896 B inline DMA 的目标 VA 逐位相等。**
只取 `+0xa8` 左移 6 位得到 0/16，固定高位为 `0x1fe` 得到 4/16。
据此撤回 Phase 11–12 中关于 38 位截断及由此推导的独立常量存储域结论。
先前固定高位的实验没有排除地址不符，无法判定目标内存的 LDC 可读性。
这次观测也不能区分显存和系统内存，或确定 GPU 实现了多少位 VA。

## 字段依据

样本的 QMD `+0x38` 为 `0x2f5003a4`，bits 23:16 为 `0x50`，对应
[NVIDIA NVCEC0 QMD 5.0 版本字段](https://github.com/NVIDIA/open-gpu-doc/blob/master/classes/compute/clcec0qmd.h#L146-L147)。
按[同一头文件的 constant buffer 定义](https://github.com/NVIDIA/open-gpu-doc/blob/master/classes/compute/clcec0qmd.h#L257-L269)，
CB0 的地址占 QMD bits 1394:1344，单位 64 B。以下偏移相对 384 B QMD 起点。

| 字段 | 解释 |
|---|---|
| `+0xa8[31:0]` | VA[37:6] |
| `+0xac[18:0]` | VA[56:38] |
| `+0xac[31:19]` | 大小，单位 16 B |
| `+0xe8[0]` | CB0 valid |

```python
base = ((hi & 0x7ffff) << 38) | (lo << 6)
size = (hi >> 19) << 4
```

本次高字段仅低两位变化，直接检验了 VA[39:38] 的四种组合。
19 位宽来自公开格式。样本无法区分 9、16 和 19 位掩码。

## 按提交顺序独立配对

[离线检查脚本](tools/check_cb0_va.py) 在同一段内按方法序列选出 896 B 和
24 B 两次 DMA，再取其后唯一的 384 B QMD。排在 DMA 之前的两个 QMD 不参与。
配对不依赖待检地址。每次参数 DMA 目标均为基址 + `0x380`，预置区
`+0x348/+0x350` 的两个指针分别为参数起点和开区间终点（基址 + `0x398`）。
描述符大小均为 `0x3a0`，等于 920 B 向上对齐到 16 B。

每行列出一个进程的预热样本。正式 launch 的 DMA 目标均增加 `0x10000`，
低字增加 `0x400`，高字不变。

| 进程序号 | DMA 目标 VA | +0xa8 | +0xac |
|---|---|---|---|
| 1 | `0x7f30fe280000` | `0xc3f8a000` | `0x01d001fc` |
| 2 | `0x7fe002280000` | `0x8008a000` | `0x01d001ff` |
| 3 | `0x7f90b2280000` | `0x42c8a000` | `0x01d001fe` |
| 4 | `0x7fcdea280000` | `0x37a8a000` | `0x01d001ff` |
| 5 | `0x7f56be280000` | `0x5af8a000` | `0x01d001fd` |
| 6 | `0x7fa6f2280000` | `0x9bc8a000` | `0x01d001fe` |
| 7 | `0x7ff19e280000` | `0xc678a000` | `0x01d001ff` |
| 8 | `0x7f096e280000` | `0x25b8a000` | `0x01d001fc` |

复核时在 `launchprobe/` 下运行 `python3 tools/check_cb0_va.py DIR1 DIR2 ...`，
每个目录为单独一个 `multilaunch 1` 进程的 `NVTRACE_DUMP_DIR`，采集时启用
`NVTRACE_TRAP=1 NVTRACE_TRAP_ALL=1`。脚本只支持上述提交布局，若所有进程高位
相同会报告证据不足。原始抓包未提交。
