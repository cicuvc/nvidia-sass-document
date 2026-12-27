# 打包算术和窄格式转换

[派发表](../src/interpreter/common/packed_ops.inc)列出 32 个入口。解码器按目标架构选择
变体，执行器从已解码的操作数读取源寄存器、立即数、常量和修饰符。一个入口可以处理
多个变体。相同的字段值在不同架构或不同执行单元上可能有不同含义。

| 指令族 | 实现范围 |
| --- | --- |
| HADD2、HMUL2、HFMA2、对应的 _32I、HFMA2.MMA | FP16 或 BF16、半字选择、双立即数、符号、SAT、RELU、FTZ 和 FMZ，HADD2.F32 扩宽 |
| HSET2、HSETP2、HMNMX2 | 逐半字比较、谓词组合、H_AND、最值和选择谓词 |
| FHADD、FHFMA、UFHADD、UFHFMA | 选择一个半字作为浮点输入，以 FP32 累加 |
| I2I、I2IP、I2FP、F2IP 及对应的统一寄存器版本 | 截断、饱和、符号扩展、ROUND/TRUNC、NTZ、RELU 和拼接 |
| F2FP、UF2FP | PACK_AB、MERGE_C、UNPACK_B、PACK_B、UNPACK_B_MERGE_C 和 PACK_AB_MERGE_C |
| SM100 专用 | FADD2、FMUL2、FFMA2、VHMNMX、FMNMX3、QADD4、QMUL4、QFMA4，以及 I2FP.F16x2 和 F2FP.RS |

## 实现细节

- [packed.cpp](../src/interpreter/common/packed.cpp) 按逻辑 A、B、C 访问操作数。
  RRI 的立即数 C 分成两个槽，前者为高半字，后者为低半字。B 的广播来自
  `iswzC_as_B`。RRU 同时需要读取 `iswzB_as_C`。SM90 的 `Sb` 或 `Sc` 还可能是
  常量地址，先交给共享的 `Operands::resolve()` 处理。
- [packed_internal.hpp](../src/interpreter/common/packed_internal.hpp) 中的融合求和
  利用 FP16/BF16 乘积能由 binary64 精确表示这一性质。加法通过 FastTwoSum
  取回舍入余量并按 round-to-odd 保留一位信息。最终转成窄格式时，这一位足以
  判断精确结果在舍入中点的哪一侧。该路径依赖标准 IEEE 运算顺序，不能启用浮点重关联。
- [packed_convert.cpp](../src/interpreter/common/packed_convert.cpp) 先把架构相关的
  `dstfmt` 和 `srcfmt` 映射到独立格式。SM90 向量转换的目标编码 2 表示 E6M9，
  在 Blackwell 上它表示 E0M3。SM120 统一寄存器转换中，BF16 为 0，F16 为 1。
- [packed_float.hpp](../src/interpreter/common/packed_float.hpp) 实现各窄格式的
  指数偏置、次正规数、舍入、溢出和 NaN 编码。E4M3 和 E3M4 把全一幅值保留给
  NaN。E5M2 另有无穷大编码。FP6 元素在字节低 6 位，FP4 一对占 1 字节。

## RTX 5090 读回结果

在一张 SM120 上通过三个小内核逐次读回 1,347 个结果。每次 launch 一个线程，
每个结果为一个 32 位字，谓词按 `P0 | (P1 << 1)` 编码。部分指令在不同输入集上重复，
此数量只表示读回次数。以下样本说明会影响实现的边界情况，数字均为十六进制。

| 指令或结果 | A | B | C | 读回值 |
| --- | --- | --- | --- | --- |
| HFMA2，B.H0_H0，C 为双立即数 | 45004000 | 47004200 | 44003c00 | 4cc04700 |
| HFMA2.BF16_V2，极小加数决定中点舍入方向 | 3f813f81 | 3fc03fc0 | 00018001 | 3fc23fc1 |
| HSETP2.LT.AND.H_AND，两个分量均假，Pp 为 PT | 45004500 | 40004000 | 无 | 00000002 |
| F2FP.BF16.F32.PACK_AB，NaN | 7fc00000 | ffc00000 | 无 | 7fff7fff |
| F2FP.BF16.F32.PACK_AB，次正规数 | 007fffff | 00008001 | 无 | 00800001 |
| F2FP.SATFINITE.E4M3.F32.PACK_AB_MERGE_C.H0 | 3c000000 | 3b000001 | aabbcc7f | cc7f0401 |
| F2FP.F16.E4M3.UNPACK_B.H0 | 无 | 3b000001 | 无 | 00001800 |
| F2FP.SATFINITE.E0M3.F32.PACK_AB_MERGE_C | 3f800000 | 40000000 | aabbcc7f | bbcc7f12 |
| F2FP.SATFINITE.E0M3.F32.PACK_AB_MERGE_C | bf800000 | c0000000 | aabbcc7f | bbcc7f9a |
| F2FP.F16.E0M3.UNPACK_B.B0 | 无 | 3f803838 | 无 | 42008000 |
| F2FP.F16.E0M3.UNPACK_B.B0 | 无 | c0807e7d | 无 | 4700c500 |
| F2FP.SATNARROW.S2_6.F32.PACK_AB_MERGE_C | 3f800000 | 3f803838 | 80817e7d | 7e7d2010 |
| F2FP.SATFINITE.S2_6.F32.PACK_AB_MERGE_C，次正规数参与缩放 | 7c007e00 | 00010001 | 3c003c00 | 3c007f01 |
| F2FP.BF16.E4M3.UNPACK_B.H0.H0 | 无 | 3f803838 | 80817e7d | 3f003e80 |
| F2FP.BF16.E4M3.UNPACK_B.H0.B3 | 无 | 3f803838 | 80817e7d | 40004000 |

这些实测补充了旧版 [F2FP 笔记](../../notes/sm120/instr/f2fp.md) 和
[早期转换探针](../../tests/asm_construct/test_f2fp.py) 的边界样本。

- BF16 转换对两种符号的 NaN 都返回 `0x7fff`。E4M3 上的
  `2^-7` 编为次正规数 `0x04`。反向转换 `0x01` 得 FP16 的 `0x1800`。
- F2FP 的 E0M3 使用符号位和 3 位整数幅值，保留负零。低字节 `0x38` 的
  两个半字节从低到高解为 −0 和 3，`0x7d` 解为 −5 和 7。原始样本在
  [转换回归](../tests/packed_oracle.inc#L224)。这些读回只覆盖 F2FP，
  不能直接确认 OMMA 对 E0M3 的支持范围和缩放行为。
- S2_6 下转换取 C 的高两个字节为 UE8M0 除数，`C[31:24]` 对应 A，
  `C[23:16]` 对应 B，C 低半字移到结果高半字。SATNARROW 的下限为 -127，
  SATFINITE 的下限为 -128。
- 缩放上转换中的 `H0`、`H1` 选择 C 的一个半字，两个字节分别缩放两个值。
  `B0` 到 `B3` 选择同一个字节广播。UE8M0 的编码 0 表示 `2^-127`。
- [HSETP2 的旧探针](../../tests/asm_construct/test_hset_hmnmx.py) 只覆盖了
  H_AND 的部分组合。完整真值表显示，先计算 `lo && hi`，再将该值及其反码各自
  与 Pp 进行 AND、OR 或 XOR。HFMA2.RELU 的 Pp 控制激活，`!PT` 会保留负值。

## 复现

从仓库根目录执行。第一组命令仅使用 CPU，直接对照已保存的硬件读回值。

```bash
cmake --build semu/build --target semu_test_packed
ctest --test-dir semu/build -R '^packed$' --output-on-failure
python3 semu/tests/probe_packed.py --dry-run
```

可选的 GPU 对照命令如下。显式指定一张 SM120 设备后，它会重新组装内核并与
[保存的结果](../tests/packed_oracle.inc) 逐字比较。普通构建及 CTest 不调用 GPU。
仅在确认需要替换样本时才给脚本加 `--update`。

```bash
CUDA_VISIBLE_DEVICES=0 python3 semu/tests/probe_packed.py
```

## 证据边界

SM90 E6M9 的编码与舍入回归沿用 [Hopper 上的探针](../../tests/asm_construct/test_f2fp_hopper.py)。
SM100 的成对 FP32、四分量 FP8、三输入最值
和随机舍入主要依据架构描述、[PTX cvt 说明](https://docs.nvidia.com/cuda/parallel-thread-execution/index.html#data-movement-and-conversion-instructions-cvt)
及本地 `ptxas -arch=sm_100a` 生成的操作数顺序，当前仅有 CPU 用例。尤其需要在
B200 上复核 FFMA2 的 NP 符号选择、Q*4 的特殊值，以及 RS 转换的随机位分配和次正规数。

在 GB202 的 16 线程探针中，`HFMA2.OOB` 对两个半字独立判断。
选中的 A 或 B 半字为 `0x7ff7` 或 `0xfff7` 时，整个结果半字为正零，即使 C 为 NaN。
只有 C 含此标记时按普通 NaN 处理。相邻载荷 `0x7ff6` 和规范 NaN `0x7fff` 不触发清零。
F16 和 BF16 的结果一致。该标记来自 [TMA 的越界填充](ASYNC.md#浮点载入和越界填充)。
[SM90 诊断通道](../../notes/sm90/instr/hfma2.md#sm90-oob-controls)独立复测了
64 组输入下两种类型的普通与 OOB 路径，256 个打包结果全部匹配。
SM100 的算术路径尚未独立复测。
