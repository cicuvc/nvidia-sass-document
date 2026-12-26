# GB202 参数 DMA → CB0 → kernel 回读闭环

2026-12-26，RTX 5090，驱动 615.71.10，CUDA 13.1（V13.1.115）。
[`target/paramcheck.cu`](target/paramcheck.cu) 在 8 个独立进程中各执行一次普通
CUDA 预热 launch 和一次普通 CUDA 正式 launch，共 16 个样本。未注入或重放提交，
未对 QMD 或 DMA 中的 VA 做任何设备访问。

## 结论

**16/16 个样本中，ELF `KPARAM_INFO`、同一次提交的 inline DMA 字节、kernel
实际读取并回写的值、QMD 5.0 中 CB0 的地址与大小全部一致。**

本次参数布局：

| 参数 | ELF/KPARAM | 提交层 DMA | kernel 读取 | 回写 |
|---|---|---|---|---|
| `Params` by-value struct | offset `0x00`, size `0x30` (48 B) | `base+0x380..0x3b8` | 13 个有效字段 | 13/13 字段相等 |
| output pointer | offset `0x30`, size 8 B | `base+0x3b8..0x3c0` | `LDC.64 ... c[0x0][0x3b0]` | 用作输出地址 |
| 总参数区 | `CBANK_PARAM_SIZE=0x38` (56 B) | 第二次 DMA 为 56 B | — | 帧地址自检通过 |
| CB0 描述符 | QMD 5.0，valid=1 | `base`，参数区 `base+0x380..0x3b8` | — | 大小向上对齐为 `0x3c0` |

`PARAM_CBANK` 原始字段是 `{constant0 symbol 9, (0x38 << 16) | 0x380}`。
CB0 镜像 `+0x348/+0x350` 保存的起止边界分别为 `base+0x380` 和
`base+0x3b8`，与 56 B 参数 DMA 一致。

## 同一次 launch 的标记方式

48 B 结构中所有字节都是显式字段，没有 C++ 隐式填充：

- 13 个语义字段覆盖 1/2/4/8 字节宽度，偏移为
  `0,2,4,8,0x10,0x12,0x14,0x18,0x1c,0x1e,0x20,0x24,0x28`。
- 三个显式 wire 字节位于 `0x01/0x13/0x1d`；它们进入提交层 DMA，但 kernel
  不读取，用来区分“传输过”与“语义上被 kernel 使用”。
- 每个进程获得两个 token：预热为偶数，正式为奇数；8 个进程覆盖 `0..15`。
  32 位字段为 `0xcba00000 | (offset << 8) | token`，16/8 位字段也包含
  token、偏移/字段编号。相邻 32 位字组成唯一的 64 位标记。

`target/paramcheck.cu` 的 13 个输出槽全部回读自 GPU：

| 字段偏移 | 宽度 | 回读值 |
|---|---:|---|
| `0x00` | 1 | `token<<4 | 1` |
| `0x02` | 2 | `0x9000 | token<<6 | 0x02` |
| `0x04` | 4 | `0xcba00400 | token` |
| `0x08` | 8 | offset `0x08/0x0c` 的两个 32 位标记 |
| `0x10` | 2 | `0x9000 | token<<6 | 0x10` |
| `0x12` | 1 | `token<<4 | 6` |
| `0x14` | 4 | `0xcba01400 | token` |
| `0x18` | 4 | `0xcba01800 | token` |
| `0x1c` | 1 | `token<<4 | 9` |
| `0x1e` | 2 | `0x9000 | token<<6 | 0x1e` |
| `0x20` | 4 | `0xcba02000 | token` |
| `0x24` | 4 | `0xcba02400 | token` |
| `0x28` | 8 | offset `0x28/0x2c` 的两个 32 位标记 |

## 实际 SASS 读取

`nvcc 13.1 -arch=sm_120 -O2 -cubin` 的 `check_params` 对参数区使用：

```text
LDCU.U8  c[0x0][0x380]       b0
LDCU.U16 c[0x0][0x382]       h2
LDCU     c[0x0][0x384]       w4
LDC.64   c[0x0][0x388]       q8
LDCU.U16 c[0x0][0x390]       h16
LDCU.U8  c[0x0][0x392]       b18
LDCU     c[0x0][0x394]       w20
LDCU     c[0x0][0x398]       w24
LDCU.U8  c[0x0][0x39c]       b28
LDCU.U16 c[0x0][0x39e]       h30
LDCU.64  c[0x0][0x3a0]       w32 + w36（编译器合并）
LDC.64   c[0x0][0x3a8]       q40
LDC.64   c[0x0][0x3b0]       output pointer
```

编译器没有读取三个 wire 字节。前导 `c[0x0][0x37c]` 是 ABI 帧/栈指针，
`c[0x0][0x358]` 是默认 cache descriptor，均不是本次用户参数。

## 样本

每行列出一个进程的预热样本；正式 launch 的 DMA 基址均增加 `0x10000`，低地址字
增加 `0x400`，高字不变。8 次都通过 `bad=0` 自检，离线检查也验证了 16 次捕获
和 16 组 GPU 回读。

| 进程序号 | token | DMA/CB0 base | `+0xa8` | `+0xac` | CB0 size |
|---:|---:|---|---|---|---:|
| 0 | 0,1 | `0x7f6bda280000` | `0xaf68a000` | `0x01e001fd` | `0x3c0` |
| 1 | 2,3 | `0x7fe456280000` | `0x9158a000` | `0x01e001ff` | `0x3c0` |
| 2 | 4,5 | `0x7fb70a280000` | `0xdc28a000` | `0x01e001fe` | `0x3c0` |
| 3 | 6,7 | `0x7fa1b6280000` | `0x86d8a000` | `0x01e001fe` | `0x3c0` |
| 4 | 8,9 | `0x7faece280000` | `0xbb38a000` | `0x01e001fe` | `0x3c0` |
| 5 | 10,11 | `0x7f737e280000` | `0xcdf8a000` | `0x01e001fd` | `0x3c0` |
| 6 | 12,13 | `0x7f24d6280000` | `0x9358a000` | `0x01e001fc` | `0x3c0` |
| 7 | 14,15 | `0x7fc216280000` | `0x0858a000` | `0x01e001ff` | `0x3c0` |

汇总：

```text
n=16 kparam_matched=16 dma_matched=16 readback_matched=16
high=0x1fc,0x1fd,0x1fe,0x1ff
```

原始抓包暂存 `/tmp/cb0-params.T3A8di78`，不进入 Git。重跑时按
[`CB0_HANDOFF.md`](CB0_HANDOFF.md) 编译 `target/paramcheck.cu`、保存 cubin，并运行
`tools/check_cb0_params.py --cubin ... DIR...`。该脚本离线读取 ELF KPARAM、
`cuobjdump --dump-sass`、命令段和 GPU 回读文件，不打开 CUDA context。

## 仍未回答

- 本次只覆盖 56 B 总参数区。其他长度的结果见
  [尺寸扫描](CB0_SIZES.md)；用户 `__constant__` 见
  [CB0/CB3 区分实验](CB0_CONST.md)。
- 地址相等和逐字节回读仍不证明物理页归属，也未判定硬件实际实现的 VA 位宽。
