# 四 warp BF16 GEMM 的 LDGSTS 地址和寄存器合并

[当前生成器](../../llvm-sass/examples/bf16_gemm_4warp.py) 保持 128×128×32 CTA、
每 warp 64×64、行主序 BF16 输入输出、FP32 累加和三级软件流水。
流水由输入 IR 显式描述。sm_120 每轮执行 64 条 HMMA.16816.F32.BF16。
对照来自[首版生成器的归档](bf16-4warp-results.md)。
[本轮归档](bf16-address-5090.json.gz) 含 SASS、agent 补丁、每个配对样本和镜像哈希。
[NCU 表](bf16-address-ncu.csv) 记录硬件计数。

## 共享内存 swizzle

每个 16 KiB 槽分成 A 和 B 各 8 KiB。用 16 字节向量编号，线程号为 `t=0..127`，
每个矩阵的搬运序号为 `j=0..3`。每个线程搬四个 A 向量和四个 B 向量。
同一条指令的四个相邻线程取一行 A 的 64 字节，八个相邻线程取一行 B 的 128 字节。

| 矩阵 | 行 r | 向量列 q | 在矩阵所属区域内的向量下标 |
| --- | --- | --- | --- |
| A | `t//4 + 32*j` | `t%4` | `(4*r + q) ^ ((r>>1) & 7)` |
| B | `t//8 + 16*(j%2)` | `t%8 + 8*(j//2)` | `256*(q//8) + 8*r + ((q%8) ^ (r&7))` |

两式代入后都是 `128*j + (t ^ ((t>>3) & 7))`。A 的最高异或位交换一对相邻行，
B 的最高异或位交换半行内两个 64 字节区域。每组八个对齐向量静态覆盖全部 32 个
字 bank。LDSM 的八行读使用同一个置换。写回把 C 切成四块 32×128，每块复用 B 的布局。
STSM 之后每八个线程从共享内存连续取 128 字节再写回全局内存。

CTA 仍按 `(blockIdx.x,blockIdx.y)` 直接对应 N、M 方向的 tile。
另测过沿 M 分成 2、4、8、16、32 行一组，组内按列遍历，尾部不足一组时恢复直接映射。
各版本多 11 条入口指令，循环仍为 121 条。4096³ 单独对照的直接映射为
211.42 TFLOP/s，分组为 211.19 至 211.36。1024³ 和 2048³ 也没有一致收益。
这组探索只用种子 41 测 11 对，归档的 `cta_probe` 保留完整 IR、SASS 和计时。

## 生成的地址

每线程在入口算好 A 的四个行指针和 B 的两个行指针。三级版的预取位置从 64 开始，
每轮加 32，退出上界移到 K+64。超界的预取用 `umin(p,K-32)` 将地址钳到最后一块，
由独立的 `p<K` 谓词选择 16 字节或零填充。初始填充和排空保持相同的提交组数。
原有尺寸限制保证 `K+64` 和 `2*N` 在 u32 中可表示。
A 使用 2 字节的固定比例。B 用 64 位乘法将安全的 K 位置乘以动态字节行距。
[GlobalISel 地址 pass](../../llvm-sass/Address.cpp) 将两个先零扩展到 i64 的 i32 因子
连同基址折成一条寄存器形式的 IMAD.WIDE.U32。先在 i32 内相乘再扩展时保留截断语义。

以下节选自 `stage3.tuned.sass` 的自动分配版。R162 起初是安全的预取位置，
R211 是字节行距。R165 是写槽加每线程的 swizzle 偏移。
共享内存的立即数中含驱动窗口的 0x400 字节。两对 B 地址各用两次。

```text
IMAD.WIDE.U32 {R160,R161}, R211, R162, {R190,R191};[7:7:{}:1:0:3]
IMAD.WIDE.U32 {R162,R163}, R211, R162, {R192,R193};[7:7:{}:1:0]
// 这里省略三条保护异步覆盖的谓词恒假 LDS 和四条 A 拷贝
LDGSTS.E.BYPASS.128.ZFILL [R165+0x2400], desc[{UR0,UR1}][{R160,R161}], P0;[7:5:{}:1:0]
LDGSTS.E.BYPASS.128.ZFILL [R165+0x2c00], desc[{UR0,UR1}][{R162,R163}], P0;[7:1:{1}:1:0]
LDGSTS.E.BYPASS.128.ZFILL [R165+0x3400], desc[{UR0,UR1}][{R160,R161}+0x80], P0;[7:2:{2}:1:0]
LDGSTS.E.BYPASS.128.ZFILL [R165+0x3c00], desc[{UR0,UR1}][{R162,R163}+0x80], P0;[7:3:{3}:1:0]
LDGDEPBAR;[0:7:{}:1:0]
```

## 循环成本

| 三级 tuned | 入口 / 循环 / 写回 | 循环 MOV | 循环 IADD | 循环 IMAD.WIDE | 峰值活跃 GPR | 驱动寄存器数 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 首版自动 | 251 / 190 / 154 | 58 | 23 | 8 | 214 | 240 |
| 首版绑定 | 251 / 134 / 154 | 2 | 23 | 8 | 214 | 216 |
| 当前自动 | 227 / 121 / 138 | 2 | 13 | 6 | 214 | 216 |
| 当前绑定 | 227 / 121 / 138 | 2 | 13 | 6 | 214 | 216 |

在原 IR 上单独启用[宽 PHI 合并](../../sassllvm/ALLOCATION.md) 后，自动版也得到
134 条循环指令。先保留已合法着色的方案，再尝试将不干涉的宽 PHI 传送成组合并后
重新分配。第二次分配受原寄存器上限约束，失败时恢复第一种方案。
地址改写及循环控制再省 13 条，其中 8 条为原来每条 LDGSTS 重复的下标加法。
循环把槽轮换和回边判断放到各半段的前面，给后面的 HMMA 留出覆盖依赖的机会。
C 写回的宽地址计算从 16 条变成 8 条。三级循环仍有 48 条 HMMA 标记 Rb reuse，
自动版的寄存器读 bank 静态指标 `hot_conflicts` 从 320 降至 315。它是编译器估计值，
与下面 NCU 的共享内存计数分开。所有新镜像均无 spill，本地内存为 0，
每 SM 可驻留两个 CTA。当前单、双、三级的循环分别是 104、118、121 条指令。

## RTX 5090 实测

2026 年 12 月 28 日，GB202、170 SM，驱动 615.71.10，CUDA 13.4。
用同一组缓冲区中的 A、B 和各版本独立的 C 比较 12 个旧镜像、12 个新镜像
及 cuBLAS 13.7.0。每个旧镜像从存档 SASS 重汇编，先检查 cubin SHA-256。
每个尺寸按三个种子各测 17 对等长 CUDA Graph，每对是一次随机顺序及其逆序的平均值。
cuBLAS 使用 `cublasGemmEx` 的行主序转置视图，BF16 输入输出、FP32 计算、
默认算法、α=1、β=0。计时不锁频。
表中单位为 TFLOP/s，按耗时中位数计算。末列是新旧自动版的配对耗时变化，
括号内为 P10 至 P90，负值代表耗时缩短。表中直出版本均为三级 `tuned`。

| M×N×K | 首版自动 | 首版绑定 | 当前自动 | 当前绑定 | cuBLAS | 自动耗时变化 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 256×384×224 | 5.83 | 5.96 | 6.07 | 6.01 | 25.96 | −4.04% (−4.26, −3.79) |
| 4096×4096×32 | 86.07 | 86.48 | 82.06 | 82.80 | 58.62 | +4.89% (+4.64, +5.12) |
| 1024³ | 77.37 | 79.55 | 80.65 | 80.43 | 167.85 | −4.06% (−4.16, −3.96) |
| 2048³ | 170.46 | 173.81 | 179.22 | 179.08 | 221.83 | −4.89% (−4.94, −4.81) |
| 4096³ | 202.76 | 206.44 | 209.12 | 209.13 | 235.09 | −3.05% (−3.19, −2.90) |
| 3840×4352×4096 | 231.28 | 235.21 | 237.82 | 238.09 | 239.91 | −2.75% (−2.97, −2.59) |
| 8192³ | 219.34 | 223.47 | 225.10 | 225.17 | 228.00 | −2.59% (−2.97, −2.34) |

固定累加器和跨轮片段的物理寄存器后，2048³、4096³、8192³ 的配对耗时
分别缩短 2.94%、1.29%、0.66%。这个对照还包括入口、预取、循环控制和写回一起变化的影响。
4096×4096×32 只进一次循环，`tuned` 版有回退。相同尺寸的三级 `default`
自动版从 84.86 提高到 86.94 TFLOP/s。

## 为什么没有采用最少的地址对

NCU 2026.3.0 只采集本仓库的镜像，计时单独使用 CUDA 事件。三级 4096³ 上，
每个镜像有 4,259,840 条 warp LDGSTS，其中 4,194,304 个有效全局读请求，
另有两组零填充。使用 BYPASS 时全局请求计入
`l1tex__t_requests_pipe_lsu_mem_global_op_ld.sum`。此内核没有其他全局读。
各版都是每请求 16 个 32 字节 sector，共 67,108,864 个 sector。
分子分别取同一单元的 `t_output_wavefronts` 和 `t_set_conflicts` 计数。

| 4096³ 布局 | A/B 每行连续字节 | 全局地址对 | 输出 wavefront / 请求 | set 冲突周期 / 请求 |
| --- | ---: | ---: | ---: | ---: |
| 首版 | 64 / 256 | 8 | 3.0 | 2.0 |
| 试验 32 | 32 / 32 | 3 | 16.0 | 15.0 |
| 试验 64 | 64 / 64 | 5 | 4.0 | 3.0 |
| 当前 | 64 / 128 | 6 | 2.5 | 1.5 |

全局 sector 数相同的情况下，减少地址对可能增加 L1TEX 处理同一请求所需的
wavefront。归档中的 `layout_probe` 保存了试验镜像的 SASS。
行距也影响结果，2048³ 和 8192³ 上新旧的输出 wavefront / 请求都为 2.5。

4096³ 自动版的 `sm__inst_executed.sum` 从 101,273,600 降至 64,933,888，
Tensor 活跃周期占整个测量区间的比例从 81.84% 升至 84.27%。
全局访问的 set 冲突和共享内存的 bank 冲突分别计数。尽管静态向量布局分散了
bank，硬件的 `l1tex__data_bank_conflicts_pipe_lsu_mem_shared_op_ldgsts.sum`
从 14 增至 2,944，同一轮共享 load 冲突从 60,566 降至 48,517。
这些计数不能单独确定冲突来源。

## 短 K 和下一块的 LDSM

两种时序的三级自动版具有相同的物理指令序列，入口、循环、出口的 stall 求和都是
255、177、280。为区分影响，取两份镜像的不同区段组合，按完整 CFG 验证时序、
scoreboard 容量并重汇编核对编码。只有验证通过的组合会上卡。

- 归档 `short_k_probe` 的三个字母依次表示入口、循环、写回，D 表示 `default`，
  T 表示 `tuned`。固定 M=N=4096、K=32。DDD、TDD、TTD、TTT 分别为
  12.319、12.245、12.850、13.026 微秒。主要差异落在循环。
- `control_probe` 固定入口为 T。四个字母依次选择从零开始的指令区间
  [227,260)、[260,294)、[294,348)、[348,486)，前两个区间含 LDGSTS
  和前半轮计算，第三个含跨槽等待和后半轮计算。K=32 时，DTDD 到 DTTD
  从 12.312 变为 12.921 微秒，DTTD 到 TTTD 只从 12.921 变为 12.918 微秒。
  K=4096 时，三组依次是 652.920、649.336、649.014 微秒。
  这组对照使用种子 47、131 各 11 对。

在后半轮，默认的 IR 顺序为一条读取下一块的 LDSM，再消费当前块的四条 HMMA。
`--late-ldsm` 将每列的这两组操作调换，LDGSTS 的搬运布局与提交位置不变。
三级自动版循环中带 req 的 HMMA 从 4 条变成 2 条。生成器显式提供这两个顺序，
编译器不决定流水级数或预取位置。单级对照没有跨轮 LDSM，两种输入相同。

以下是 `late_ldsm.gpu` 中独立的一轮 51 对样本。除标明的方阵外 M=N=4096。
全部使用三级 `tuned`，单位 TFLOP/s。

| 形状 | 首版自动 | 当前自动 | late 自动 | late 绑定 |
| --- | ---: | ---: | ---: | ---: |
| K=32 | 86.05 | 82.55 | 87.71 | 87.27 |
| K=64 | 138.66 | 128.58 | 135.43 | 144.27 |
| K=96 | 164.75 | 161.57 | 167.44 | 170.62 |
| K=128 | 170.64 | 171.19 | 169.79 | 170.82 |
| K=256 | 185.68 | 187.71 | 184.80 | 188.03 |
| K=512 | 195.90 | 199.23 | 198.66 | 199.62 |
| K=1024 | 200.34 | 205.25 | 204.32 | 204.78 |
| 1024³ | 77.42 | 80.84 | 81.05 | 80.85 |
| 2048³ | 170.66 | 179.46 | 176.29 | 176.15 |
| 4096³ | 202.80 | 209.14 | 207.81 | 208.05 |

此次 K=32、64、96 的 late 自动版快于当前默认顺序，但 K=64 仍慢于首版。
较长 K 和不同网格的变化方向不一，生成器默认保留先加载的顺序。
late 绑定版使用到 R219，驱动分配 224 个寄存器。late 自动版使用到 R213，
驱动分配 216 个。两者的最高驻留量相同。

## 校验和复现

[构建后端](../../llvm-sass/README.md#build-and-run) 后，在仓库根目录执行下面的命令。
默认生成器对应 `cb1d33b9`，`9f754d88` 增加可选的 LDSM 顺序。
这两个版本生成的默认 IR 和 cubin 相同。

```sh
out=build/bf16-4warp-address
python3 -m experiments.sm120_schedule.bf16_4warp --out-dir "$out" --schedule both --compare-original
python3 -m experiments.sm120_schedule.bf16_4warp --out-dir "$out/late" --schedule both --late-ldsm
python3 -m sassllvm "$out/stage3.ll" --schedule tuned --emit cubin \
    --patch "$out/stage3.tuned.pinned.patch.json" -o "$out/replayed.cubin"
cmp "$out/replayed.cubin" "$out/stage3.tuned.pinned.cubin"
cuobjdump --dump-sass "$out/stage3.tuned.cubin" > "$out/stage3.tuned.disasm"
SASSLLVM_GPU=1 python3 -m unittest discover -s tests/sassllvm -p test_bf16_4warp.py -v
```

在 cuobjdump 输出中，三级自动版的循环搬运位于 0x0f50 至 0x0fc0。
后两条的源操作数为 `desc[UR0][R160.64+0x80]` 和 `desc[UR0][R162.64+0x80]`。
驱动返回 49,152 字节静态共享内存，cuobjdump 的 50,176 字节含 1,024 字节窗口。
LLVM 验证器检查全部六份 IR。文本和 bitcode 入口生成相同的 tuned cubin。
三套本地构建对 12 个默认顺序镜像给出相同字节。单级版跨回边的依赖先按路径排序，
较近消费者所需的 stall 可以同时覆盖较远消费者，消除不同哈希种子造成的两周期差异。

[回归测试](../../tests/sassllvm/test_bf16_4warp.py) 核对布局、实际指令、宽 PHI、
补丁回放、K=32 到 4096 的流水边界、矩形网格和完整尾数的 BF16 输入。
[计时器](bf16_4warp_gpu.py) 使用可精确累加的正数、负数和零，
按 FP32 主机结果做 BF16 最近偶数舍入，每轮种子结束检查全部输出、输入和保护区。
另用 Compute Sanitizer 对默认顺序 12 个镜像和 late 顺序 8 个多级镜像分别检查
128×128×32、128×128×224、256×384×128。memcheck、racecheck、synccheck、
initcheck 均无报告。

在 NumPy 和 CUDA 13.4 环境中重跑主表的配对计时可使用下列命令。

```sh
export CUDA_VISIBLE_DEVICES=0 CUDA_HOME=/usr/local/cuda-13.4
python3 -m experiments.sm120_schedule.bf16_4warp --schedule both --compare-original \
    --out-dir "$out" --cublas --pairs 17 --seeds 47 131 983 \
    --sizes 256x384x224 4096x4096x32 1024x1024x1024 2048x2048x2048 \
            4096x4096x4096 3840x4352x4096 8192x8192x8192
```

按代码和补丁核对两组构建，计时会随机器状态变化。

```sh
python3 - <<'PY'
import gzip, json
from pathlib import Path
data = json.load(gzip.open("experiments/sm120_schedule/bf16-address-5090.json.gz"))
out = Path("build/bf16-4warp-address")
for path, record in [(out, data), (out / "late", data["late_ldsm"])]:
    built = json.load(gzip.open(path / "results.json.gz"))
    assert built["ir_sha256"] == record["ir_sha256"]
    assert built["images"] == record["images"]
PY
```

NCU 入口接受方阵边长、`NxK`（M=N）或 `--sweep`。
扫方阵时尺寸为 1024、2048、4096、8192，每个镜像先预热再采集一次。
在有性能计数器权限的终端执行以下命令。

```sh
exp=experiments/sm120_schedule
cc -std=c11 -O2 -I"$CUDA_HOME/include" "$exp/bf16_4warp_profile.c" -lcuda -o "$out/profile"
metrics=$(head -1 "$exp/bf16-address-ncu.csv" | cut -d, -f10-)
"$CUDA_HOME/bin/ncu" --config-file off --profile-from-start off --target-processes application-only \
    --clock-control none --cache-control none --devices 0 --metrics "$metrics" \
    --csv --page raw --print-units base "$out/profile" --sweep \
    "$out"/original.stage3.*.cubin "$out"/stage3.*.cubin > "$out/ncu-raw.csv"
```
