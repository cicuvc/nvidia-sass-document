# sm_120 四 warp 多级 BF16 GEMM

本文记录提交 `c7081478` 的首版。当前生成器的共享内存布局、循环指令数和计时见
[LDGSTS 地址与宽 PHI 合并](bf16-address-results.md)。当前实验脚本的
`--compare-original` 可直接重汇编首版归档并校验镜像。

[LLVM IR 生成器](../../llvm-sass/examples/bf16_gemm_4warp.py) 计算
`C[M,N] = A[M,K] × B[K,N]`，输入输出均为 BF16，累加为 FP32。
每个 CTA 有四个独立 warp。在 sm_120 上使用
[HMMA.16816.F32.BF16](../../notes/sm120/instr/hmma.md)。
生成器写出完整的软件流水，GlobalISel 选指后直接生成 SASS 和 cubin。
IR 中的 NVVM intrinsic 由后端识别，编译路径不经过 PTX。

[实测归档](bf16-4warp-5090.json.gz) 包含完整 SASS、IR 和 cubin 的 SHA-256、
agent 补丁、设备资源统计、输入输出散列和每轮计时。
[NCU 表](bf16-4warp-ncu.csv) 单列各尺寸和编译配置的硬件计数。

## 启动约定

- 按 `(C, A, B, N, K)` 传三个 64 位指针和两个 32 位整数。所有矩阵连续行主序，
  起始地址按 16 字节对齐，C 有独立的输出缓冲区。
- 使用 `grid=(N//128, M//128)`，`block=(128,)`。M、N、K 分别为 128、128、32 的正整数倍。
  每个矩阵元素数小于 2³²，`M//128 <= 65535`。生成器的 `grid(m,n,k)` 检查这些限制。
  内核只处理完整 tile。
- 每个 CTA 计算 128 × 128。warp `w` 在 CTA 内的起始行为 `64*(w>>1)`，起始列为
  `64*(w&1)`。每个 warp 负责 64 × 64，由 4 × 8 个 16 × 8 片段组成。
  每个线程常驻 32 组四字 FP32 累加器，共 128 个 GPR。

## K 循环

每级共享内存占 16 KiB，前后各 8 KiB 对应 A[128,32] 和 B[32,128]。
每个线程发出四条 A 和四条 B 的 16 字节 LDGSTS，合成一个 `LDGDEPBAR` 组。
生成器先给出八个互相独立的全局地址，再发出这八次拷贝。
按 16 字节向量计，行 r、向量列 q 在各自区域内的位置为

- A 为 `4*r + (q ^ ((r>>1) & 3))`
- B 为 `16*r + (q ^ (r & 7))`

三级版的执行顺序如下。

1. 在入口提交第 0、1 块。执行 `DEPBAR.LE SB0, 0x1` 和 `BAR.SYNC`，
   将第 0 块的前 16 个 K 元素用八条 LDSM.x4 读入寄存器。
2. 循环第 t 轮向空闲槽提交 t+2 块。用已经在寄存器中的前半块做 32 条 HMMA，
   每四条穿插一次 LDSM.x4 读取当前槽的后半块。A 使用 M88，B 使用 MT88。
3. 等待未完成分组数降到 1，再做 CTA 同步。此时各 warp 可以读下一槽，
   当前槽在下轮可复用。另 32 条 HMMA 消费后半块，穿插的八条 LDSM.x4
   读取下一块的前半。这个前半块通过八个 `<4 x i32>` PHI 跨越回边。
4. 遇到超出 K 的整块预取，源地址钳回第 0 块，拷贝大小置零，LDGSTS.ZFILL
   维持提交组数。即使 K=32 也执行相同的流水。最终用 `DEPBAR.LE SB0, 0x0`
   排空并同步后复用共享内存。

双级版只预填一块，每轮预取 t+1，在两段 HMMA 之间等待到 0。
单级对照每轮先搬运当前块，等待到 0，再读共享内存，前后两半都在本轮发起。
所有版本的输出都只舍入一次。64 条 `F2FP.BF16.F32.PACK_AB` 按最近偶数打包，
16 条 STSM.x4 将 C 按 B 的异或布局放进共享内存。CTA 同步后，16 条 LDS.128
配合 16 条 STG.E.128 写回，每 16 个线程写一行。输出暂存需要 32 KiB，
所以单级、双级、三级的静态共享内存分别是 32、32、48 KiB。

## 编译结果

[编译与编辑脚本](bf16_4warp.py) 保持默认指令排序。表中使用 `--schedule tuned`。
自动分配使用默认 254 个寄存器的上限。绑定版通过
[Session](../../sassllvm/EDITING.md) 查找 PHI、两次 HMMA 和跨轮片段的定义，
将 32 组累加器绑定到 R0–R127，将八组跨轮片段绑定到 R128–R159。
其余值由分配器决定。补丁只含 pin 操作。

| 流水 | 分配 | 入口 / 循环 / 出口指令 | 循环 MOV | 峰值活跃 GPR | 最高编号 | 驱动报告寄存器数 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 单级 | 自动 | 186 / 127 / 153 | 12 | 210 | R213 | 216 |
| 单级 | 绑定 | 186 / 115 / 153 | 0 | 210 | R213 | 216 |
| 双级 | 自动 | 221 / 185 / 154 | 57 | 214 | R234 | 240 |
| 双级 | 绑定 | 221 / 129 / 154 | 1 | 214 | R213 | 216 |
| 三级 | 自动 | 251 / 190 / 154 | 58 | 214 | R235 | 240 |
| 三级 | 绑定 | 251 / 134 / 154 | 2 | 214 | R213 | 216 |

两个时序模式下这六种布局均无 spill，驱动报告本地内存为 0，每个 SM 最多驻留两个 CTA。
三级自动分配的 58 条 MOV 可追溯到 28 字累加器、28 字预取片段和两个标量。
绑定消除了前两项，保持峰值活跃字数不变。每轮 64 条 HMMA 中有 48 条带 Rb reuse。
三个谓词恒假的 LDS 是后端保护前一批共享访问的指令，已计入循环。

## RTX 5090 计时

2026 年 12 月 28 日，GB202，170 个 SM，驱动 615.71.10，CUDA 13.4，
cuBLAS 13.7.0。`cublasGemmEx` 对行主序矩阵使用转置视图
`Cᵀ = Bᵀ Aᵀ`，BF16 输入输出、COMPUTE_32F、默认算法、α=1、β=0。
[计时器](timing.py) 对同一尺寸的所有版本捕获等长 CUDA Graph。
每版预热两个图，随机排列执行顺序，再按相反顺序执行并取两次平均。
种子 47、131、983 各测 17 对。以下按每次启动耗时的中位数计算
`2*M*N*K / 秒数 / 10¹²`，单位 TFLOP/s。计时区间不含编译、数据传输和校验。

| M × N × K | 启动数/图 | 单级自动 | 双级自动 | 三级自动 | 双级绑定 | 三级绑定 | cuBLAS |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 4096 × 4096 × 32 | 64 | 83.68 | 81.75 | 85.91 | 86.39 | 86.30 | 58.52 |
| 256 × 384 × 224 | 64 | 4.85 | 5.84 | 5.81 | 5.92 | 5.93 | 25.94 |
| 1024³ | 64 | 59.11 | 78.16 | 77.40 | 79.33 | 79.60 | 168.03 |
| 2048³ | 32 | 181.90 | 173.97 | 170.60 | 174.57 | 173.94 | 221.73 |
| 4096³ | 4 | 195.79 | 203.50 | 203.19 | 206.73 | 206.80 | 235.25 |
| 8192³ | 1 | 224.63 | 223.21 | 223.29 | 226.75 | 227.49 | 230.67 |

使用 `--schedule default` 时，三级绑定版在 4096³ 和 8192³ 分别为
207.04 和 227.76 TFLOP/s。归档包含两套时序策略的全部样本。
1024³ 的三级自动分配比单级自动分配耗时缩短 23.63%，2048³ 则增加 6.65%。
4096³ 和 8192³ 上，三级绑定相对三级自动的配对耗时分别缩短 1.77% 和 1.88%。
同两种尺寸下，三级绑定相对双级绑定的耗时变化中位数为 −0.05% 和 −0.47%，
P10 至 P90 均跨过零。这个样本不能说明增加第三个缓冲区总会更快。

## 活跃度、等待和网格大小

用 [CUDA Driver 入口](bf16_4warp_profile.c) 和 Nsight Compute 2026.3.0
单独采集 12 个直出镜像在四种方阵上的 39 个指标。只采集本项目的内核。
每个镜像先预热一次，再采集一次。保持系统时钟和缓存策略，未锁频或强制清缓存。
NCU 数据用于分析，表中的 TFLOP/s 来自独立的 CUDA 事件计时。

下表使用三级 `tuned` 绑定版。Tensor 两列分别是
`sm__pipe_tensor_cycles_active.avg.pct_of_peak_sustained_elapsed` 和
`...sustained_active`，分母分别覆盖总周期和 SM 活跃周期。
等待列是 `smsp__warp_issue_stalled_*_per_warp_active.pct`，不能直接当成可消除的总耗时。

| 边长 | CTA | Tensor 总周期 | Tensor 活跃周期 | SM 活跃时平均 warp 数 | 长 scoreboard | 短 scoreboard | 数学管线受限 |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1024 | 64 | 30.20% | 84.28% | 4.00 | 4.93% | 0.96% | 78.10% |
| 2048 | 256 | 68.08% | 90.15% | 5.44 | 3.25% | 0.43% | 81.91% |
| 4096 | 1024 | 83.24% | 96.40% | 7.36 | 1.96% | 0.30% | 84.71% |
| 8192 | 4096 | 94.78% | 98.26% | 7.84 | 1.40% | 0.13% | 85.82% |

所有 48 行的动态总指令数、HMMA 数、LDGSTS 数均和 SASS 一致。
令 `W=4*(M/128)*(N/128)`，`T=K/32`。例如，4096³ 三级版执行
`W*64*T = 33,554,432` 条 warp 级 HMMA，以及 `W*8*(T+2) = 4,259,840`
条 LDGSTS。该尺寸下三级绑定版的共享读、共享写、异步拷贝冲突计数分别为
59,539、2,296、0，对应 wavefront 数为 34,007,187、263,719、262,144。
共享读包含出口 LDS。这些计数描述共享内存，寄存器文件读冲突需单独分析。

从单级自动改为三级自动，1024³ 的长 scoreboard 比例从 23.89% 下降到 6.19%，
而 4096³ 从 21.13% 下降到 3.26%。在 4096³ 上单级自动本来就有 97.99%
的活跃周期 Tensor 利用率。一个 warp 等待时，其他 warp 仍可在同一 SM 工作。
因此等待比例的变化大于总时间的变化。

### CTA 数量对照

小方阵下，1024³ 只有 64 个 CTA，单次启动无法用满 170 个 SM。
在每个 SM 可驻留两个 CTA 的条件下，整卡最多同时驻留 340 个 CTA。
4096³ 的 1024 个 CTA 刚超过 3 × 340。固定 N=4352、K=4096，
只改变 M，使用同一份三级 `tuned` 绑定镜像和相同的计时方法复测。

| M | CTA | 启动数/图 | 中位数 µs | TFLOP/s |
| ---: | ---: | ---: | ---: | ---: |
| 1152 | 306 | 13 | 194.282 | 211.40 |
| 1280 | 340 | 12 | 197.619 | 230.92 |
| 1408 | 374 | 10 | 286.448 | 175.24 |
| 3712 | 986 | 4 | 571.316 | 231.64 |
| 3840 | 1020 | 4 | 573.880 | 238.56 |
| 3968 | 1054 | 3 | 658.629 | 214.79 |

跨过 340 和 1020 两个边界都出现耗时跳升。1020 到 1054 的工作量只增 3.33%，
耗时增加 14.77%。末批 CTA 不能占满整卡是解释 4096³ 与 8192³ 差异的一个因素。

## 单独改变编译选项

`--probe` 固定三级 IR、默认排序和 `tuned` 时序，重新做一组配对计时。
每列是相对同组自动分配基线的耗时变化中位数，负数表示耗时缩短。

| 唯一改动 | 循环 MOV | 驱动寄存器数 | 1024³ | 2048³ | 4096³ |
| --- | ---: | ---: | ---: | ---: | ---: |
| agent 绑定 | 2 | 216 | −2.77% | −1.92% | −1.79% |
| `--max-regs 216` | 22 | 224 | −1.29% | −0.65% | −0.58% |
| `--no-bank-aware` | 58 | 240 | +0.01% | −0.04% | 0.00% |
| `--no-reuse` | 58 | 240 | +0.03% | +0.08% | +0.18% |
| `--scoreboards bounded` | 58 | 240 | 0.00% | 0.00% | +0.04% |
| `--scoreboards conservative` | 58 | 240 | −0.19% | +0.03% | +0.11% |

[分配上限](../../sassllvm/ALLOCATION.md) 限定可用的物理编号。
`--max-regs 216` 允许使用 R0–R215。[汇编器](../../assembler/sass_elf.py)
保留两个额外位置并向上取整到 8 的倍数，使用 R215 时驱动报告 224，
绑定版最高用到 R213 时报告 216。

`bounded` 和基线 `grouped` 在本例生成完全相同的 cubin，可用来观察计时波动。
`conservative` 保留相同物理指令和寄存器，只改变控制码。
关闭 bank 优化或 reuse 后寄存器布局也会改变。关闭 reuse 后，
HMMA 的 Rb 标记从 48 降到 0，编译器的静态 `hot_conflicts` 估计从 320 变成 389。
这两个选项的整体时间变化都很小，不能从中分离出单个操作数复用的硬件代价。
限制寄存器数和绑定都没有引入 spill。这个用例更值得继续检查跨回边的寄存器组合并。

## 正确性与复现

[GPU 对照](bf16_4warp_gpu.py) 对每个尺寸用 `default_rng(567 + M + N + K)`
生成 −32 到 32 的整数并除以 8。所有乘积和部分和在这些尺寸中均可用 FP32 精确表示。
主机用 FP32 矩阵乘法再按最近偶数舍入到 BF16，逐字比较每个镜像的全部输出。
各版本共享输入，每版单独分配 C。普通启动后和每个计时种子完成后检查 C、
只读输入和每个缓冲区两端的 256 字节保护区。

[回归测试](../../tests/sassllvm/test_bf16_4warp.py) 另用正负混合、尾数覆盖全部 7 位的
BF16，按每 16 个元素调用一次 [HMMA 模型](../../tools/hmma_model.py) 的顺序核对结果。
含 K=32、64、96、128、160、224、4096 的行选择用例覆盖初始填充、回绕和排空。
Compute Sanitizer 2026.3.0 对主表 12 个镜像各检查了 128×128×32、128×128×224、
256×384×128，memcheck、racecheck、synccheck、initcheck 均未报错。

要重新生成本文的原始 IR 和补丁，可在提交 `dfae56eb` 的独立工作树中执行以下命令。
在仓库根目录[构建后端](../../llvm-sass/README.md#build-and-run)。
以下 CPU 命令生成三份 IR、两种时序下的原始与绑定版 SASS 和 cubin，以及六份补丁。
生成器、编译和回归测试只依赖 Python 标准库与本仓库的工具。

```sh
out=build/bf16-4warp
python3 -m experiments.sm120_schedule.bf16_4warp --schedule both
python3 -m sassllvm "$out/stage3.ll" --schedule tuned \
    --patch "$out/stage3.tuned.pinned.patch.json" --emit cubin -o "$out/replay.cubin"
cmp "$out/replay.cubin" "$out/stage3.tuned.pinned.cubin"
python3 -m unittest discover -s tests/sassllvm -p test_bf16_4warp.py -v
```

GPU 正确性测试使用 `SASSLLVM_GPU=1`。配对计时另需 NumPy。
仅对比直出镜像可使用 `--gpu`，`--cublas` 会从 `$CUDA_HOME/lib64` 加载库。

```sh
export CUDA_VISIBLE_DEVICES=0 CUDA_HOME=/usr/local/cuda-13.4
SASSLLVM_GPU=1 python3 -m unittest discover -s tests/sassllvm -p test_bf16_4warp.py -v
python3 -m experiments.sm120_schedule.bf16_4warp --schedule both --cublas \
    --sizes 4096x4096x32 256x384x224 1024x1024x1024 2048x2048x2048 4096x4096x4096 8192x8192x8192
python3 -m experiments.sm120_schedule.bf16_4warp --gpu --out-dir "$out/waves" \
    --sizes 1152x4352x4096 1280x4352x4096 1408x4352x4096 3712x4352x4096 3840x4352x4096 3968x4352x4096
python3 -m experiments.sm120_schedule.bf16_4warp --probe --gpu --out-dir "$out/probe" \
    --sizes 1024x1024x1024 2048x2048x2048 4096x4096x4096
```

各输出目录的 `results.json.gz` 记录本次运行。仓库归档对应提交 `c7081478`。
其中 `gpu` 对应主表，
`grid_sweep` 对应 CTA 数量对照，`compiler_probe` 保存单独改变编译选项的整份记录。
可以在 CPU 上比较当前构建与实测版本，或直接取出实测 SASS。

```sh
python3 - <<'PY'
import gzip, json
from pathlib import Path
measured = json.load(gzip.open("experiments/sm120_schedule/bf16-4warp-5090.json.gz"))
rebuilt = json.load(gzip.open("build/bf16-4warp/results.json.gz"))
assert measured["ir_sha256"] == rebuilt["ir_sha256"]
assert measured["images"] == rebuilt["images"]
Path("build/bf16-4warp/measured.sass").write_text(measured["images"]["stage3.tuned"]["sass"])
PY
```

以下步骤需要 GPU 性能计数器读取权限。使用只含主表 12 个 cubin 的目录。
CSV 第一列为方阵边长，第二列为镜像名，其后为五个自动采集的资源指标及 39 个请求指标。
`--sweep` 按 1024、2048、4096、8192 的顺序启动，每种尺寸的镜像顺序与命令行相同。

```sh
exp=experiments/sm120_schedule
export LC_ALL=C
cc -std=c11 -O2 -I"$CUDA_HOME/include" "$exp/bf16_4warp_profile.c" -lcuda -o "$out/profile"
metrics=$(head -1 "$exp/bf16-4warp-ncu.csv" | cut -d, -f8-)
"$CUDA_HOME/bin/ncu" --config-file off --profile-from-start off --target-processes application-only \
    --clock-control none --cache-control none --devices 0 --metrics "$metrics" --csv --page raw \
    --print-units base "$out/profile" --sweep "$out"/stage[123].*.cubin > "$out/ncu-raw.csv"
```
