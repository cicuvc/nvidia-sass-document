# 标量浮点比较、选择与转换

## FP64 加、乘、融合乘加与转换

H100 和 GB202 各发射一个 64 线程 CTA，读取相同的 A、B、C 位型。[硬件回读](../tests/data/fp64_arithmetic.txt)
在两台设备上逐位相同。[离线复测](../tests/ptx_fp64.py) 用 ptxas 编译三个目标，逐字节比对
DADD、DMUL、DFMA 及两个方向的 F32/F64 转换。SM100 采用相同规则，尚未用 B200 复核。

- 没有 NaN 输入时，零乘无穷、异号无穷相加等无效操作产生 `0xfff8000000000000`。
- 输入含 NaN 时，DADD 和 DMUL 先选第二源，再选第一源。DFMA 按 B、C、A 依次选择，
  其中 A 和 B 为乘数，C 为加数。保留符号和载荷，将第 51 位置 1。
  例如 `0 × ∞ + sNaN` 返回静默化的加数。
- 上述向量为 RN，另有 C++ 单元测试覆盖四种舍入方向。性能模式的逐位比对使用
  `--fast-fallback=exceptional`。默认快速路径允许采用宿主的 NaN 选择。

另一次单 warp [转换探针](../tests/data/fp64_conversions.txt) 在两台设备上各读取
32 组输入、28 种操作。FRND.F64 保留 NaN 的符号和载荷并置静默位。FP64 转 F32、
F16、BF16 时保留目标小数域能容纳的高位。反向扩展时左对齐载荷，低位补零，
并置静默位。例如 FP16 `0x7e22` 直接转 FP64 得 `0x7ff8880000000000`。
单独执行 F16 转 F32 会规范化 NaN，因此逐条执行两次转换可能得到不同结果。

[SM90 功能归档](H800.md)复测上述 320 个算术和 896 个转换结果，完整映像一致。
另有 64 组输入的 `float/scalar`，每组返回 25 项，包含带 NaN 的最值、
FP16 和 BF16 的四种舍入方向、FP8 打包与解包。逐项清单在
[floating.py](../tools/h800/floating.py)。这些输入未覆盖全部 NaN 载荷和修饰符。

## 标量指令覆盖

`src/interpreter/common/fp_vector.cpp` 与 `src/fp/fp.cpp` 处理下列指令。三种架构共用数值实现。实际可用的指令和变体由各自的解码表决定。寄存器、立即数、SM90 的常量和间接常量通过 `Operands` 读取。统一指令对一次有效的 warp 发射只更新一次目的位置，允许目的和源使用同一个 UR。

| 指令 | 处理范围 |
|---|---|
| FSET、FSETP、UFSET、UFSETP | 比较码的四个真值位分别对应小于、等于、大于、无序。与输入谓词做 AND、OR、XOR。FSET 的真值输出是 1.0f |
| FSEL、FMNMX、UFSEL、UFMNMX | 选择、带符号零、NaN、FTZ、XORSIGN、IS_A 谓词 |
| DSETP | FP64 有序与无序比较、MIN/MAX 的特殊双谓词输出 |
| FSWZADD | 按 lane 在四元组中的位置选择符号，包含计算着色器 NDV 和默认形式 |
| F2F、UF2F、FRND、UFRND | FP16、BF16、FP32、FP64 的有效组合和统一形式子集。SM90 的 E6M9 按 6 位指数、9 位小数建模 |
| I2F、UI2F、F2I、UF2I | 8、16、32、64 位有符号或无符号输入输出，按实际格式处理高半字、字节选择、舍入、饱和以及 NTZ |

解释器先按 HSEL 选择源半字，再应用浮点绝对值和负号。单个 16 位转换结果写入目的低半字，高半字清零。FP64 立即数占高 32 位，有符号整数立即数仍做符号扩展。整数转浮点时直接对原整数有效位舍入，避免 U64 转 FP32 经过 double 或 S32 转 BF16 经过 float 导致两次舍入。

## 可重放证据

- `tests/test_fp_vector.cpp` 的 `mx_fp8_hsel_conversion` 保留了实际 Triton `mx_fp8e4nv_fp8e4nv_16x16x128_01_w1` 在 SM90 和 SM100 中偏移 0x550、0x5a0 的两条 F2F.BF16.F16。R4 为 `0xc0003c00` 时，H0、H1 分别写 `0x00003f80` 和 `0x0000c000`。此前缺少 FP16 到 BF16 的转换，返回了 `0x7fc00000`。
- `sm120_scalar_readbacks` 保留 5090 的 133 个 32 位回读值。S8/S16 的负数先饱和再扩展到 32 位。未指定 NTZ 时，NaN 则分别写 `0x00000080` 和 `0x00008000`。输入 `0xffffffff` 的 F2F.F16.F32 和 F2F.BF16.F32 都写 `0x00007fff`。FMNMX.IS_A 输入两个 NaN 时 P0 为真。两源都是 -2.5 时，XORSIGN 将结果变为 +2.5，IS_A 给出假。
- 其他参考来自仓库中的 `tests/asm_construct/test_conversions.py`、`test_tier_a_sm120.py`、`test_tier_b_sm120.py`、`test_fmnmx_fset.py` 和 `test_fswzadd.py`。当前对 SM90、SM100 的这些边界行为使用相同模型。E6M9、特殊 NaN 载荷及未覆盖的修饰符组合还需要独立设备验证。图形专用 FSWZADD 模式会报不支持。

在仓库根目录运行以下 CPU 回归和探针汇编检查。常规测试不使用 GPU。可选的 `--measure` 仅适用于显式选定的 SM120 设备，会运行 7 次单线程探针。

```bash
B=semu/build-rel
cmake --build "$B" --target semu_test_fp_vector semu_test_fp
ctest --test-dir "$B" -R '^(fp_vector|fp)$' --output-on-failure
python3 semu/tests/probe_fp_vector.py
# CUDA_VISIBLE_DEVICES=0 python3 semu/tests/probe_fp_vector.py --measure
```

### XORSIGN 与输入修饰符

GB202 上，FMNMX 和 HMNMX2 的比较使用应用取负、绝对值后的输入。
数值结果的符号取两个原始符号的异或。对向量先选分量，再取该分量的原始符号。
若仅有一个 NaN 且未指定 `.NAN`，选出的数字也遵循这条规则。结果为 NaN 时保留正的规范 NaN。

`.IS_A` 要求选中了 A 且保留了修饰后 A 的符号。例如
`FMNMX.XORSIGN.IS_A R8, P1, |R1|, |R2|, PT` 输入 −1 和 2 得到 −1，
P1 为假。无绝对值的 MAX(−1,1) 选中 B，符号覆盖后得到 −1，P1 同样为假。
这两种情况区分符号、数值和选择来源。另见 `test_fp_vector.cpp` 和 `test_packed.cpp`。
三次单 CTA 探针共读回 512 个 32 位字，正确性、性能和机制三种模式逐字相同。
