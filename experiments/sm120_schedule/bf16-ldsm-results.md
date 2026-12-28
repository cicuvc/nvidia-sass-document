# 三级 BF16 GEMM 的 LDSM 地址实验

**同一读槽内，四个 B 基址可以各用一条 LOP3 生成。跨 K 半块可以直接复用同一个基址。**
这次只改[实验输入和物理 SASS](bf16_ldsm.py)。编译器和
[标准四 warp 示例](../../llvm-sass/examples/bf16_gemm_4warp.py) 均保持原样。
前一个[LDGSTS 实验](bf16-address-results.md) 的 `stage3.tuned` 是基线。
复编核对过 cubin SHA-256，CTA 仍为 128×128×32，每个 warp 维护 64×64 的 FP32 累加器。
所有版本的 8 条 LDGSTS、16 条 LDSM、64 条 HMMA 和同步指令在循环内的相对顺序相同。

## 哪些位可以共用

用字节为单位。`A0` 和 `B0` 表示槽 0、低 K 半块、第一组片段的每线程 swizzle 偏移，
不含驱动窗口和矩阵区域起点。`S` 是 `0、0x4000、0x8000` 三个槽偏移之一。
`h=0,1` 选择 16 个 K 元素，`j=0..3` 选择 A 的 16 行或 B 的 16 列。
括号外的加法属于 LDSM 的带符号位移。

```text
A(S,h,j) = (A0 ^ S ^ (h*0x20)) + 0x0400 + j*0x400
B(S,h,j) = (B0 ^ S ^ (j*0x20)) + 0x2400 + h*0x800
```

- 槽内的基址只占低 14 位。与槽偏移相加可以换成 XOR。`LOP3.LUT` 的
  `0x96` 完成三输入 XOR，`0x3c` 完成前两输入的 XOR。
- 对 A，四组行共用同一个基址，位移依次为 `0x400/0x800/0xc00/0x1000`。
  高 K 半块要翻转基址的 bit 5。
- 对 B，四列组的掩码为 `0/0x20/0x40/0x60`。例如从列组 0 到 1，
  线程 0 的地址增加 32 字节，线程 2 减少 32 字节。不能把这个 XOR
  统一替换成 `+0x20`。同一槽同一列的高低 K 半块恒差 `0x800`。
- 流水顺序是第 i 轮读当前槽的高半块，再读下一槽的低半块。能共用基址的是
  **第 i 轮末尾和第 i+1 轮开头**。首轮从 prologue 继承地址。

下面从 `carry.sass` 摘出列组 1 的两次读，按动态执行顺序排列。
省略了中间的其他列、计算与回边。`R201` 为 B0，`R194` 是下一槽的偏移。
`R211` 活过回边，第二条 LDSM 直接改位移。

```text
LOP3.LUT R211, R201, 0x20, R194, 0x96, !PT;
LDSM.16.MT88.4 {R168,R169,R170,R171}, [R211+0x2400];
...
LDSM.16.MT88.4 {R168,R169,R170,R171}, [R211+0x2c00];
```

## 对照设计

每行使用 `tuned` 时序。LLVM 组由现有 GlobalISel、分配器和调度器完整编译。
SASS 组从基线的物理寄存器分配开始，保留所有 HMMA 和 LDGSTS 的操作数，
重算完整 CFG 的 scoreboard、stall 和 reuse，校验依赖并比对两次编码。
表中的 IADD 和 LOP3 覆盖整个循环，包含循环控制和写槽地址。UR 列计使用
`[R+UR+imm]` 的 LDSM 条数。寄存器数来自 CUDA 驱动。

| 版本 | 输入 | 循环 | IADD | LOP3 | UR | GPR | 变化 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| base | LLVM | 121 | 13 | 0 | 0 | 216 | 入口算好六个 swizzle 基址，每轮加十次槽偏移 |
| lop3 | SASS | 121 | 3 | 10 | 0 | 216 | 原地换十条，保留其余 PC 和目的寄存器 |
| ring | LLVM | 119 | 12 | 1 | 0 | 216 | 只换三级轮转公式 |
| xor | LLVM | 121 | 3 | 10 | 0 | 216 | 两组独立 XOR，入口少一条 |
| xor_ring | LLVM | 119 | 2 | 11 | 0 | 216 | 两组独立 XOR 和三级轮转 |
| carry | LLVM | 117 | 3 | 6 | 0 | 216 | 四个 B 基址跨回边，A 各算一次 |
| carry_ring | LLVM | 115 | 2 | 7 | 0 | 216 | 跨回边复用加三级轮转 |
| keep_b | LLVM | 115 | 2 | 7 | 0 | 224 | 同上，保留写回的四个旧 B 基址 |
| packed | LLVM | 114 | 1 | 7 | 0 | 216 | 读写槽变量同时携带 B0 |
| broadcast | SASS | 112 | 3 | 0 | 16 | 216 | 每轮一次 R2UR，跨回边保留 UR4 |
| broadcast_ring | SASS | 110 | 2 | 1 | 16 | 216 | R2UR 加三级轮转 |
| ur | SASS | 109 | 2 | 0 | 16 | 216 | 一条 ULOP3 和两条 UMOV 轮转，DEPBAR 前更新 UR4 |
| ur_tail | SASS | 109 | 2 | 0 | 16 | 216 | 只把更新 UR4 的 UMOV 移到回边前，再排控制码 |

`lop3` 与 `base` 只有十个 PC 的机器指令改变，其中七处的复用标记随输入而变。
两版 stall 字段之和均为 177。`carry` 通过四个标量 PHI 保留下一轮的 B 地址，
循环 MOV 仍为两条。写回时用 `cm0 ^ (j*32)` 重新派生其余三个 C 基址，
避免将三份旧地址留过整个循环。`keep_b` 的活跃 GPR 峰值是 217，`carry_ring` 为 214。

三级槽互不相同，三个偏移的 XOR 固定为 `0xc000`，所以
`next = read ^ write ^ 0xc000`。这依赖当前环的初值和读写顺序。
`packed` 用 `read' = read ^ B0`、`write' = write ^ B0`，
入口生成 `B0 ^ 0xc000`、`A0 ^ B0` 和 `sw ^ B0`。轮转时一次三输入 XOR
就产生了下一块的 B 列组 0 基址。剩下三列各用一次 XOR，A 用两次。
另两条 LOP3 分别用于槽轮转和 LDGSTS 的共享地址。

`ur` 把槽偏移保留在 uniform 寄存器里。每线程的六个 swizzle 基址仍由入口生成。
以下节选自实际 cubin 的 `cuobjdump --dump-sass`，省略控制码和不相关指令。
`UR4` 是当前读槽，`UR6` 是当前写槽，`UR8` 是下一轮的读槽。
两组读之间更新 `UR4` 只影响下一轮。当前轮后半段仍使用 `UR8`。

```text
ULOP3.LUT UR8, UR4, 0xc000, UR6, 0x96, !UPT ;
...
UMOV UR6, UR4 ;
LDSM.16.M88.4 R152, [R208+UR4+0x400] ;
...
LDSM.16.MT88.4 R176, [R210+UR4+0x2c00] ;
...
UMOV UR4, UR8 ;
DEPBAR.LE SB0, 0x1 ;
BAR.SYNC 0x0 ;
LDSM.16.M88.4 R120, [R204+UR8+0x400] ;
...
LDSM.16.MT88.4 R176, [R210+UR8+0x2400] ;
```

## RTX 5090 配对计时

2026-12-28，GB202，170 SM，驱动 615.71.10，CUDA 13.4。未锁频。
每个形状用三个种子，各测 17 对 CUDA Graph。每对取一次随机排列和逆序的平均值，
每个版本单独分配 C。使用 CUDA 事件计时，排除插桩、NCU 和主机校验。
[归档](bf16-ldsm-5090.json.gz) 保存 13 个版本的完整 SASS、镜像哈希和配对样本。
下表单位为 TFLOP/s，按耗时中位数换算。末列按每对的 `ur/base−1` 取中位数，
括号内为 P10 到 P90，负数代表用时缩短。

| M×N×K | base | lop3 | ring | carry | packed | ur | ur_tail | ur 配对耗时变化 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 4096×4096×32 | 82.17 | 82.15 | 82.65 | 86.53 | 86.93 | 87.37 | 82.59 | −5.94% (−6.12, −5.66) |
| 4096×4096×64 | 128.06 | 127.84 | 122.15 | 139.54 | 134.38 | 134.78 | 128.45 | −5.05% (−5.21, −4.85) |
| 4096×4096×96 | 161.99 | 161.60 | 144.85 | 167.92 | 160.80 | 162.62 | 161.99 | −0.36% (−0.48, −0.15) |
| 4096×4096×128 | 171.21 | 171.01 | 162.59 | 174.90 | 171.67 | 175.81 | 171.19 | −2.62% (−2.75, −2.49) |
| 4096×4096×256 | 187.01 | 186.91 | 185.40 | 188.92 | 188.79 | 192.18 | 186.13 | −2.69% (−2.79, −2.55) |
| 1024³ | 80.40 | 80.18 | 80.75 | 80.47 | 79.82 | 81.34 | 80.77 | −1.16% (−1.21, −1.12) |
| 2048³ | 178.55 | 178.57 | 182.57 | 175.62 | 178.07 | 179.62 | 179.24 | −0.58% (−0.83, −0.53) |
| 3840×4352×4096 | 236.41 | 236.64 | 238.95 | 235.35 | 236.98 | 238.22 | 237.13 | −0.74% (−0.91, −0.56) |
| 4096³ | 208.81 | 208.33 | 207.98 | 206.60 | 208.46 | 209.55 | 209.62 | −0.41% (−0.51, −0.32) |
| 8192³ | 226.58 | 226.63 | 230.30 | 225.06 | 226.58 | 227.03 | 227.33 | −0.26% (−0.62, +2.01) |

- 原地替换的 `lop3` 在十个尺寸上配对用时中位数变化均小于 0.3%。
  明显的指令数节省来自跨轮复用、改变槽位表示或让 LDSM 自己相加。
- `carry` 在 K=64 时缩短 8.29%，4096³ 时慢 0.74%。`ring` 在 8192³ 时缩短
  1.63%，K=96 却慢 11.82%。单看循环长度会选错版本。
- `ur` 和 `ur_tail` 都是 109 条指令，stall 合计为 148 和 147。
  改变 UMOV 的位置也会改变重新求解的等待点。K=32 时 `ur` 比 `ur_tail`
  用时少 5.42%。这组结果包含调度变化，不能解释为单条 UMOV 的延迟。
- 所有镜像均为每 CTA 49,152 字节静态共享内存，本地内存 0，可驻留 2 CTA/SM。
  8192³ 的 `ur` 配对样本分布跨过零，无法确认有稳定收益。

## 预处理对地址的影响

`--compare-prepare` 独立对照八组输入，各从同一份 IR 编译两次。基线在
`sass-llc --prepare --dump-mir` 的预处理输出中把第一个 B 地址拆成三层 GEP。

```llvm
%32 = getelementptr i8, ptr addrspace(3) @smem, i32 %br0
%33 = getelementptr i8, ptr addrspace(3) %32, i32 %read
%hi.b0.ptr = getelementptr i8, ptr addrspace(3) %33, i32 10240
```

基线 B 高半块的四次加载现在每次需要三条 IADD，先加 `0x400`、再加槽偏移，
最后加 `0x2800`。低半块复用了前四个中间量，每次还需两条 IADD。
合计 20 条，对比默认编译的 8 条，多了 12 条。八条 B 加载都只剩 `[R]`。
`xor` 把两个动态项保持在一个 i32 表达式中，指令选择又能用一条 LOP3
产生基址，并将 `0x400 + 10240` 一起折成 `[R+0x2c00]`。两条路径下都能
保留 16 条 LDSM 的立即数。这里的 XOR 合法性来自已知位域，普通指针相加
需要独立证明无进位。

下表是第二轮 51 对计时中的预处理组。K=64 的 M=N=4096。性能单位为 TFLOP/s。

| 开启 `--prepare` | 循环 | 带立即数的 LDSM | 驱动 GPR | K=64 | 2048³ | 4096³ |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| base | 133 | 8 | 224 | 128.82 | 176.58 | 207.75 |
| xor | 121 | 16 | 216 | 127.23 | 178.16 | 209.02 |
| carry | 117 | 16 | 224 | 138.92 | 174.90 | 207.37 |
| packed | 116 | 16 | 216 | 136.68 | 175.55 | 207.31 |

## 硬件计数与校验

[65 组 NCU 计数](bf16-ldsm-ncu.csv) 都来自第一轮的 13 个无插桩镜像。
Nsight Compute 2026.3.0 每个形状、版本先预热再采集一次，关闭时钟与缓存控制。
以下是 4096³ 的 warp 指令数和 Tensor 活跃周期占整个测量区间的比例。

| 版本 | 总指令 | LDSM | LDGSTS | Tensor 指令 | Tensor 活跃比例 |
| --- | ---: | ---: | ---: | ---: | ---: |
| base | 64,933,888 | 8,421,376 | 4,259,840 | 33,554,432 | 84.23% |
| lop3 | 64,933,888 | 8,421,376 | 4,259,840 | 33,554,432 | 84.35% |
| ring | 63,885,312 | 8,421,376 | 4,259,840 | 33,554,432 | 83.69% |
| packed | 61,267,968 | 8,421,376 | 4,259,840 | 33,554,432 | 84.03% |
| ur | 58,642,432 | 8,421,376 | 4,259,840 | 33,554,432 | 84.48% |

每个形状都按 `W=4*(M/128)*(N/128)` 个 warp 和 `T=K/32` 轮核对计数。
LDSM、LDGSTS、Tensor 的预测值分别为 `W*(8+16*T)`、`W*8*(T+2)`、`W*64*T`。
总数为 `W*(入口+T*循环+出口)`。所有 65 行都匹配。4096³ 的 `ur` 节省
9.69% 动态指令，用时只降低 0.41%。该尺寸的 `math_pipe_throttle`
占活跃 warp 周期比例从 84.88% 到 86.30%。共享 load 的 bank 冲突计数从
48,045 到 60,484，这项也含写回阶段的 LDS，不能据此给单条 LDSM 归因。

[地址跟踪](bf16_ldsm_trace.py) 在独立镜像的每条 LDSM 前，显式求值
`R + 可选 UR + 位移` 并按线程号写出。期望值从 LDGSTS 的写入行、列和
线程号反查，独立于上面的读地址公式。单 CTA 覆盖 K=32、64、96、128、224、608，
检查首块、环形槽回绕和最后一个零填充块，以及非均匀输入的输出和保护区。
每个镜像检查 79,872 个地址，主表 13 个镜像和另 8 个预处理镜像全部一致。
插桩会重新调度，因此性能和一般数值检查另用原始 cubin。

- 两轮计时均对所有输出元素按 BF16 逐位校验，输入和前后保护区也参与检查。
  随机数据选用能精确累加的二进制分数。另在 21 个无插桩镜像上用完整 BF16 尾数、
  正负混合的 128³ 和 128×128×224 输入与逐次 K=16 的
  [HMMA 模型](../../tools/hmma_model.py) 做了逐位比较。
- 21 个不同的无插桩镜像各在 128×128×32、128×128×224、256×384×128 上
  运行 Compute Sanitizer 的 memcheck、racecheck、synccheck 和 initcheck，均无报告。
- `cuobjdump` 的 LDSM 地址与完整 SASS 一致。八个输入均通过 LLVM 验证器。
  对每种预处理设置，文本与 bitcode 入口分别生成相同字节的 cubin。

## 复现

构建 [sass-llc](../../llvm-sass/README.md#build-and-run) 后从仓库根目录运行。
只生成并验证镜像可省略 `--gpu --trace`，计时需要 NumPy。GPU 为 sm_120。

```sh
export CUDA_VISIBLE_DEVICES=0 CUDA_HOME=/usr/local/cuda-13.4
out=build/bf16-ldsm
python3 -m experiments.sm120_schedule.bf16_ldsm --trace --gpu
python3 -m experiments.sm120_schedule.bf16_ldsm --compare-prepare --trace --gpu \
    --seeds 107 347 809 --sizes 4096x4096x32 4096x4096x64 4096x4096x96 \
    4096x4096x256 2048x2048x2048 4096x4096x4096
cuobjdump --dump-sass "$out/table/ur.cubin" > "$out/table/ur.disasm"
```

归档的 `llvm_ir` 保存八份 LLVM 输入，`images` 保存主表 SASS 和 cubin 哈希，
`prepare` 保存预处理的独立对照。核对本地生成物可以运行以下命令。

```sh
python3 - <<'PY'
import gzip, json
from pathlib import Path
data = json.load(gzip.open("experiments/sm120_schedule/bf16-ldsm-5090.json.gz"))
for folder, group in (("table", data), ("prepare", data["prepare"])):
    path = Path("build/bf16-ldsm") / folder
    built = json.load(gzip.open(path / "results.json.gz"))
    assert built["images"] == group["images"]
    if "trace" in built:
        assert built["trace"] == group["trace"]
PY
```

有性能计数器权限时可在同一目录复测。每个 CSV 内的镜像顺序按 C locale 文件名排序。
`profile` 只加载给它的本地 cubin。

```sh
e=experiments/sm120_schedule
export LC_ALL=C
cc -std=c11 -O2 -I"$CUDA_HOME/include" "$e/bf16_4warp_profile.c" -lcuda -o "$out/profile"
metrics=$(head -1 "$e/bf16-ldsm-ncu.csv" | cut -d, -f10-)
for size in 4096x32 4096x96 2048 4096 8192; do
    "$CUDA_HOME/bin/ncu" --config-file off --profile-from-start off --target-processes application-only \
        --clock-control none --cache-control none --devices 0 --metrics "$metrics" \
        --csv --page raw --print-units base "$out/profile" "$size" "$out"/table/*.cubin > "$out/ncu-$size.csv"
done
```
