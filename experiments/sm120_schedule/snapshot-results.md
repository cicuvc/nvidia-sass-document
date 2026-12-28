# GB202 固定物理指令和 LLVM 整核对照

固定 CUDA 物理指令时，`auto` 与原始控制码的时间比几何均值为 1.040，
`tuned` 为 1.000。后者的 P10 至 P90 为 0.993 至 1.012。
完整 LLVM 内核的 `llvm_default` 与 CUDA 的时间比为 1.007，
`llvm_tuned` 为 1.001。后者的 P10 至 P90 为 0.986 至 1.018。
这些均值掩盖了少数较大的差异。也需单独查看
[双精度除法和平方根](fp64-residual-results.md)，这部分成本未计入本表。

在 NVIDIA GeForce RTX 5090 上，以下各项统一使用驱动 615.71.10、
CUDA 13.4.59 和同一份编译器代码。未锁定设备频率。
2026-12-28 在提交 `c5ebd9c2be75a8d22d57ae256fbb05d402b8dcac` 上用
`git archive` 固定源码，单独复制同期的 `sass-llc`。
`sass-llc` 可执行文件的 SHA256 为
`30b14afa0a98faa8b9c682591d2116d5b4a50735c157408d2a10d0e01030dbe6`。

## 如何阅读结果

分母是同轮、同输入、同一 CUDA 编译流程产生的原始内核耗时。
表中 1.05 表示多用 5% 的时间。种子 317、841、1297 各测 17 轮。每轮随机打乱
全部候选组，再反序测一次，取两次均值。每次使用一张包含 12 次发射的
CUDA graph。每个形状先对 51 个配对时间比取中位数，跨形状时等权
计算几何均值。摘要的 P10、P90 反映不同形状之间的差异。
每个方案同时列出实际覆盖形状数。

- `auto`、`grouped`、`scalar`、`tuned` 只替换 CUDA 内核的控制码。
  原始 SASS 经逐字往返检查，替换过程核对全部非控制位。
  `grouped` 和 `scalar` 只出现在专门的控制码套件中。
  具体策略见 [README](README.md)。
- `llvm_default` 和 `llvm_tuned` 从 LLVM IR 独立生成 SASS、cubin。
  两者之间检查每条有语义指令的 ID 和非控制位，允许因 stall 容量不同
  调整自动插入的 NOP 数量。
- `native_copy`、`tuned_copy` 和 `llvm_tuned_copy` 分别重复加载
  同一个 CUDA 原始映像、控制码优化映像、直接 LLVM 优化映像。
  副本也以原始 CUDA 为分母。
- `refine` 对应精确单精度除法和平方根，保留 CUDA 内核的辅助函数。
  这部分只有完整 LLVM 内核与 CUDA 对照，未尝试重新调度 CUDA 的调用路径。
- 所有结果限于实测输入、网格大小和该台机器。不同编译器选择可以重排访存、
  改变寄存器使用量及分支路径。整核差异不能单独归因于控制码。

本次共 45 个内核、123 个形状。固定 CUDA 指令的部分有 41 个内核、
111 个形状。直接 LLVM 部分有 37 个内核、107 个形状。两个集合重叠，
不能相加。直接生成的 `warp_tickets`、`cas_pair`、`bf16_convert`、
`half_convert`、`float4_chain`、`hmma1` 和 `transpose16` 在两种控制
策略下的 cubin 逐字节相同。仅有 `hmma64` 改变了自动填充量，
从 127 条 NOP 降到 64 条，语义指令和顺序保持一致。

## 与 CUDA 对照

[原始配对结果](snapshot-13.4.json.gz) 保留所有种子及每轮测量数据。
`controls` 采用标量依赖链、并行乘加、访存、warp 交换和共享内存。
`direct` 覆盖向量加与连续 96 次乘加。`flow` 含循环及不完整末块归约。
`packed` 使用向量与窄类型。`collectives` 使用 warp 内运算和共享内存。
`tiles` 包含点积、转置及小矩阵乘法。`rows` 测行归约和 softmax。
`tensor` 直接测试 BF16 矩阵乘加，`staged` 加入异步搬运与矩阵加载。
`atomics` 包含全局及共享原子操作。`refine` 测 FP32 精确除法和平方根。

| suite | kernels | shapes | auto | grouped | llvm_default | llvm_tuned | llvm_tuned_copy | native_copy | scalar | tuned | tuned_copy |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| atomics | 4 | 12 | 0.995 | — | 0.991 | 1.005 | 1.002 | 1.001 | — | 1.004 | — |
| collectives | 3 | 9 | 1.010 | — | 1.009 | 1.004 | 0.999 | 1.000 | — | 1.001 | — |
| controls | 8 | 16 | 1.193 | 1.082 | — | — | — | 1.000 | 1.000 | 0.995 | 0.996 |
| direct | 3 | 8 | 1.014 | — | 0.995 | 0.991 | 0.989 | 1.000 | — | 0.999 | — |
| flow | 4 | 9 | 1.059 | — | 1.035 | 0.980 | 0.981 | 0.999 | — | 0.990 | — |
| packed | 6 | 18 | 1.004 | — | 1.003 | 1.003 | 1.003 | 0.999 | — | 1.001 | — |
| refine | 4 | 12 | — | — | 1.016 | 1.013 | 1.016 | 1.001 | — | — | — |
| rows | 3 | 9 | 1.002 | — | 1.005 | 1.001 | 1.002 | 1.002 | — | 1.002 | — |
| staged | 3 | 9 | 1.013 | — | 0.995 | 0.996 | 0.994 | 1.002 | — | 1.009 | — |
| tensor | 2 | 6 | 0.999 | — | 1.002 | 1.000 | 1.000 | 0.998 | — | 1.000 | — |
| tiles | 5 | 15 | 1.044 | — | 1.019 | 1.008 | 1.008 | 1.003 | — | 1.001 | — |

| version | kernels | shapes | geomean | P10 | P90 | max | kernel | CTA |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: |
| auto | 41 | 111 | 1.040 | 0.995 | 1.082 | 3.776 | load_loop | 64 |
| grouped | 8 | 16 | 1.082 | 0.998 | 1.219 | 1.436 | imad_chain | 64 |
| llvm_default | 37 | 107 | 1.007 | 0.994 | 1.040 | 1.421 | imad_loop | 64 |
| llvm_tuned | 37 | 107 | 1.001 | 0.986 | 1.018 | 1.116 | short_mix | 512 |
| llvm_tuned_copy | 37 | 107 | 1.001 | 0.988 | 1.021 | 1.112 | short_mix | 512 |
| native_copy | 45 | 123 | 1.001 | 0.996 | 1.005 | 1.046 | rowmax128 | 64 |
| scalar | 8 | 16 | 1.000 | 0.961 | 1.028 | 1.068 | warp_shuffle | 64 |
| tuned | 41 | 111 | 1.000 | 0.993 | 1.012 | 1.056 | global_tickets | 1024 |
| tuned_copy | 8 | 16 | 0.996 | 0.962 | 1.026 | 1.028 | imad_chain | 64 |

## 在同一条生成路径上比较调度策略

以下各列直接用同一轮样本相除。`tuned/auto` 固定 CUDA 生成的
物理指令，`llvm_tuned/llvm_default` 固定 LLVM 生成的语义指令。
另外三列比较相同映像的独立加载副本与各自原件，可用来观察这次测量
的波动。每个套件只包含同时实测的版本。

| suite | kernels | shapes | llvm_tuned/llvm_default | llvm_tuned_copy/llvm_tuned | native_copy/native | tuned/auto | tuned_copy/tuned |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| atomics | 4 | 12 | 1.014 | 0.996 | 1.001 | 1.009 | — |
| collectives | 3 | 9 | 0.993 | 0.997 | 1.000 | 0.991 | — |
| controls | 8 | 16 | — | — | 1.000 | 0.834 | 1.001 |
| direct | 3 | 8 | 0.992 | 0.999 | 1.000 | 0.986 | — |
| flow | 4 | 9 | 0.946 | 1.000 | 0.999 | 0.934 | — |
| packed | 6 | 18 | 1.002 | 1.001 | 0.999 | 0.997 | — |
| refine | 4 | 12 | 0.997 | 1.002 | 1.001 | — | — |
| rows | 3 | 9 | 0.998 | 1.002 | 1.002 | 1.000 | — |
| staged | 3 | 9 | 1.001 | 0.998 | 1.002 | 0.999 | — |
| tensor | 2 | 6 | 0.999 | 0.998 | 0.998 | 1.001 | — |
| tiles | 5 | 15 | 0.988 | 1.000 | 1.003 | 0.961 | — |

| version | kernels | shapes | geomean | P10 | P90 | max | kernel | CTA |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: |
| llvm_tuned/llvm_default | 37 | 107 | 0.994 | 0.979 | 1.005 | 1.109 | global_tickets | 1024 |
| llvm_tuned_copy/llvm_tuned | 37 | 107 | 1.000 | 0.991 | 1.004 | 1.011 | transpose16 | 64 |
| native_copy/native | 45 | 123 | 1.001 | 0.996 | 1.005 | 1.046 | rowmax128 | 64 |
| tuned/auto | 41 | 111 | 0.962 | 0.924 | 1.003 | 1.113 | global_tickets | 1024 |
| tuned_copy/tuned | 8 | 16 | 1.001 | 0.999 | 1.002 | 1.003 | load_burst | 512 |

## 几个有代表性的形状

以下两张表中的 P10、P90 是同一形状 51 轮配对时间比的分位数。

| kernel | CTA | native µs | auto | grouped | scalar | tuned | native_copy | tuned_copy | tuned P10–P90 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| warp_shuffle | 64 | 16.21 | 1.069 | 1.068 | 1.068 | 1.000 | 1.000 | 1.000 | 0.996–1.004 |
| warp_shuffle | 1024 | 13.21 | 1.003 | 1.001 | 1.002 | 1.002 | 1.000 | 0.999 | 0.996–1.008 |
| load_loop | 64 | 27.83 | 3.776 | 1.028 | 1.012 | 1.010 | 1.001 | 1.010 | 1.006–1.013 |
| load_loop | 1024 | 20.05 | 1.082 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 0.995–1.003 |
| imad_chain | 64 | 24.56 | 1.436 | 1.436 | 1.028 | 1.028 | 1.000 | 1.028 | 1.024–1.031 |
| imad_chain | 1024 | 46.05 | 1.106 | 1.106 | 0.914 | 0.914 | 1.000 | 0.915 | 0.913–0.916 |

- `load_loop` 中每轮循环的等待位总数由 `auto` 的 41 降到 `grouped`
  和 `tuned` 的 11，CUDA 原始值为 8。仅观察 stall 字段会低估等待
  的代价，三个自动策略的循环 stall 总和分别为 123、121、106。
- `imad_chain` 循环没有等待位。`grouped` 的 stall 总和仍为 194，
  `scalar` 降至 136，CUDA 原始值为 131。
- `warp_shuffle` 从 `scalar` 到 `tuned` 的循环 stall 总和从 71
  降为 59，CUDA 原始值为 58。

| kernel | CTA | native µs | auto | tuned | llvm_default | llvm_tuned | native_copy | llvm_tuned_copy | llvm_tuned P10–P90 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| global_tickets | 64 | 8.35 | 1.002 | 1.000 | 1.014 | 1.014 | 1.000 | 1.013 | 0.984–1.043 |
| global_tickets | 1024 | 16.95 | 0.949 | 1.056 | 0.846 | 0.937 | 0.998 | 0.935 | 0.929–0.948 |
| global_tickets | 8192 | 79.83 | 1.000 | 1.005 | 0.993 | 1.018 | 1.000 | 1.018 | 1.011–1.025 |
| warp_loop | 64 | 16.31 | 1.068 | 1.000 | 1.068 | 1.000 | 1.000 | 1.000 | 0.995–1.005 |
| warp_loop | 1024 | 13.28 | 1.000 | 0.999 | 1.001 | 0.998 | 1.001 | 1.001 | 0.994–1.005 |
| ffma_loop | 64 | 25.10 | 1.014 | 1.000 | 0.973 | 0.966 | 1.000 | 0.966 | 0.964–0.969 |
| ffma_loop | 1024 | 29.34 | 0.969 | 0.958 | 0.941 | 0.899 | 1.001 | 0.899 | 0.896–0.902 |
| short_mix | 512 | 1.20 | 1.051 | 1.006 | 1.023 | 1.116 | 0.981 | 1.112 | 1.039–1.154 |
| short_mix | 4096 | 3.38 | 0.985 | 1.006 | 0.961 | 0.959 | 1.005 | 0.959 | 0.943–0.983 |
| short_mix | 32768 | 66.29 | 0.995 | 1.005 | 0.994 | 0.997 | 1.004 | 0.998 | 0.994–1.002 |
| hmma64 | 64 | 1.68 | 1.009 | 1.001 | 1.000 | 1.002 | 1.002 | 1.002 | 0.972–1.027 |
| hmma64 | 1024 | 6.15 | 0.999 | 0.999 | 0.998 | 0.998 | 1.000 | 0.998 | 0.990–1.006 |
| hmma64 | 4096 | 18.59 | 1.000 | 0.999 | 1.000 | 1.000 | 1.000 | 1.000 | 0.997–1.003 |

在 1024 个 CTA 下，`global_tickets` 的 `tuned/auto` 和
`llvm_tuned/llvm_default` 分别为 1.113 和 1.109。此时
`llvm_tuned` 仍比 CUDA 少用约 6% 的时间。这个内核里 32 个线程
竞争同一计数器。[不同争用程度的对照](ticket-results.md) 单独测试了等待的影响。
`ffma_loop` 在同一网格下的 `llvm_tuned` 则比 CUDA 少用约 10% 的时间。

`short_mix` 的最大差距集中在 CUDA 只需 1.20 µs 的小网格。
`llvm_tuned` 和独立加载副本分别多用 11.6% 和 11.2% 的时间。
到 32768 个 CTA 时对应比值降至 0.997 和 0.998。
[后续的分组对照](narrow-results.md) 在 11 种网格大小下单独改变
记分牌、LDG 发射间隙和 IMAD 计算间隙。
仅凭单次小网格测量不宜判断 1% 左右的差别。
在全部 123 个形状中，CUDA 本身的两个相同映像在
`rowmax128` 的 64 个 CTA 上相差 4.6%。

## 复核

先用相同提交构建 `sass-llc`，执行 [README](README.md) 中的准备步骤。
下列命令在仓库根目录运行。所有测试使用同一张卡，计时期间避免并行 GPU 工作。
每个套件在计时前已运行 `--static-only` 及 `--verify-only`，
并核对这两次构建和全部计时映像的散列。

```sh
export PATH=/usr/local/cuda-13.4/bin:$PATH
e=experiments/sm120_schedule
out=$(mktemp -d)
for seed in 317 841 1297
do
    python3 "$e/benchmark.py" --variants auto grouped scalar tuned --replicas \
        --pairs 17 --batch 12 --seed "$seed" --json "$out/controls-$seed.json"
    for suite in direct collectives packed tensor flow atomics tiles staged rows refine
    do
        python3 "$e/compare_llvm.py" --suite "$suite" --replicas \
            --pairs 17 --batch 12 --seed "$seed" --json "$out/$suite-$seed.json"
    done
done
python3 "$e/summarize.py" "$out"/*.json --overview --archive "$out/snapshot.json.gz"
python3 "$e/summarize.py" "$out/snapshot.json.gz"
```

复查仓库中的配对结果只需 Python 标准库。第二条命令打印每个形状的
原始时间中位数和配对时间比，包括同一形状内跨轮次的 P10、P90。

```sh
cd experiments/sm120_schedule
python3 summarize.py --overview snapshot-13.4.json.gz
python3 summarize.py snapshot-13.4.json.gz
```

在提交 `a2ae069c` 或更新的汇总工具中，还可以直接计算两个候选之间的
配对时间比。这个步骤仅使用已归档的单轮样本。

```sh
python3 summarize.py --overview snapshot-13.4.json.gz \
    --ratio tuned/auto --ratio llvm_tuned/llvm_default --ratio native_copy/native \
    --ratio tuned_copy/tuned --ratio llvm_tuned_copy/llvm_tuned
```

## 用 CUDA 13.1 编译参考内核

同一个 `sass-llc` 和同一份源码下，另将参考工具替换成
`/usr/local/cuda/bin` 的 CUDA 13.1.115。11 个套件的
`--static-only` 与 `--verify-only` 通过，未做第二轮性能计时。
这次 CUDA 侧有 6 个内核的指令数发生变化。
例如 `global_tickets` 从 28 条降到 27 条，`staged_mma` 从 64 条增至
65 条。两个工具版本下，直接 LLVM 生成的 37 个内核各自的默认版和
调优版共 74 个 cubin 的 SHA256 都逐一相同。

[13.1 校验报告](snapshot-13.1-checks.json.gz) 按套件名索引，只有
机器码统计和散列。可以在归档所在的目录里与上面的性能样本对照。

```sh
python3 - <<'PY'
import gzip, json
checks = json.load(gzip.open('snapshot-13.1-checks.json.gz'))
timed = json.load(gzip.open('snapshot-13.4.json.gz'))
count = 0
for run in timed:
    if run['seed'] != 317:
        continue
    name = run.get('suite', 'direct' if 'driver_sha256' in run else 'controls')
    earlier = checks[name]
    assert earlier.get('driver_sha256') == run.get('driver_sha256')
    for kernel, case in run['cases'].items():
        if 'direct' in case:
            other = earlier['cases'][kernel]
            assert other['ir_sha256'] == case['ir_sha256']
            assert other['direct'] == case['direct']
            count += len(case['direct'])
assert count == 74
PY
```

重新生成时，使用上一节的命令，将工具路径改为 `/usr/local/cuda/bin`，
仅运行种子 317，并为两个测量脚本加上 `--verify-only`。
不对校验报告运行 `summarize.py`，因为其中没有计时样本。
