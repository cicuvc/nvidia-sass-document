# GB202 上的窄加载与整数乘加

在 512 个 CTA 下，仅改变记分牌时，耗时增加约 7% 至 8%。
仅缩短 LDG 或 IMAD 间隙时，配对中位数相差不到 0.5%。
到 4096 个 CTA 时，合并全部改动后的时间比为 1.000。
因此这个案例中，需要优先检查哪些加载共用屏障，以及何时等待它们。

[同版本对照](snapshot-results.md) 中，`short_mix` 在 512 个 CTA 下的
直接 LLVM 调优版耗时比 CUDA 参考多 11.6%。到 4096 个 CTA 时，
同一内核的时间比为 0.959。以下实验在与原对照字节相同的 LLVM 物理
指令上，逐组改变控制码，同时增加中间网格大小的样本。

2026-12-28，NVIDIA GeForce RTX 5090，驱动 615.71.10，
CUDA 13.4.59。冻结提交 `3b2a43fc01acec61bea687414f67e5a8a6b7ad5d`
及 `sass-llc`，其 SHA256 为
`5a95dd7917a54f02ef8adf85942718bea7a805c626f2ca44c4c81e26191a6d97`。
`--static-only` 和 `--verify-only` 均通过。
另用 CUDA 13.1.115 生成参考内核，也通过 `--verify-only`。

## 如何分离三个因素

[LLVM 源码生成器](packed.py) 为每个线程加载 8 个有符号半字和
8 个无符号字节，通过 8 次整数乘加合并，输出一个 32 位字。每个 CTA
启动 128 个线程。[控制码实验](narrow.py) 只调整以下三类字段。

- 在 17 条指令上切换读屏障、写屏障及等待位。原布局的等待位总数为 20，
  分组后的等待位总数为 14。只看该数字无法知道每次等待的动态代价。
- 在分组布局中，将第 20、22、25 号指令的 LDG stall 从 2 减到 1。
  编号从 0 开始。原布局下第 21 号指令等待第 20 号指令声明的屏障，
  把第 20 号指令的 stall 缩短到 1 会使两者间距不足。
- 第 28 至 34 号指令都是 IMAD。前六条的 stall 从 6 减到 4，
  第七条从 8 减到 6。第 24 号 IMAD 的等待位随记分牌分配变化，
  其 stall 在所有版本中都是 2。

| 记分牌布局 | LDG stall | 保留 IMAD stall | 缩短 IMAD stall |
| --- | --- | --- | --- |
| 原布局 | 原值 | llvm_default | base_short |
| 分组 | 原值 | waits_long | waits_short |
| 分组 | 缩短 | grouped_long | llvm_tuned |

[原始采样](narrow-13.4.json.gz) 使用种子 317、841、1297、1961、2213。
每个种子 13 轮随机正反序计时，每次用包含 16 次发射的 CUDA graph。
每个形状汇总 65 轮中逐轮相除的时间比，取中位数。未锁定设备时钟。

## 与直接编译默认版比较

`llvm_default µs` 为默认版的每次发射时间中位数。其他各列的分母都是
同一轮的 LLVM 默认版。`native` 为 CUDA 对照，`auto` 和 `tuned` 在
该 CUDA 参考上只改变控制码。所有 `_copy` 列都是对应版本的独立加载。
P10 至 P90 是同一形状内 `llvm_tuned/llvm_default` 的轮间分位数。

| kernel | CTA | llvm_default µs | native | auto | tuned | base_short | waits_long | waits_short | grouped_long | llvm_tuned | native_copy | llvm_tuned_copy | llvm_default_copy | llvm_tuned P10–P90 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| short_mix | 64 | 0.95 | 0.916 | 0.994 | 0.904 | 1.001 | 0.989 | 0.988 | 0.981 | 0.990 | 0.907 | 0.989 | 1.009 | 0.929–1.063 |
| short_mix | 128 | 0.96 | 0.926 | 0.996 | 0.921 | 0.992 | 0.981 | 0.981 | 0.959 | 0.983 | 0.926 | 0.972 | 1.000 | 0.904–1.047 |
| short_mix | 256 | 1.01 | 0.931 | 1.004 | 0.920 | 1.005 | 1.007 | 1.007 | 1.009 | 1.009 | 0.932 | 1.007 | 1.005 | 0.975–1.036 |
| short_mix | 384 | 1.03 | 0.984 | 1.017 | 0.986 | 0.997 | 1.035 | 1.016 | 1.039 | 1.029 | 0.987 | 1.030 | 0.996 | 0.968–1.081 |
| short_mix | 512 | 1.07 | 0.990 | 1.074 | 0.990 | 0.999 | 1.073 | 1.076 | 1.077 | 1.078 | 0.985 | 1.081 | 1.002 | 1.041–1.128 |
| short_mix | 640 | 1.15 | 1.001 | 1.003 | 0.997 | 0.998 | 1.049 | 1.056 | 1.054 | 1.048 | 0.995 | 1.056 | 0.993 | 0.999–1.101 |
| short_mix | 768 | 1.18 | 1.012 | 1.081 | 1.027 | 1.002 | 1.075 | 1.085 | 1.078 | 1.078 | 1.022 | 1.079 | 1.003 | 1.040–1.118 |
| short_mix | 1024 | 1.38 | 1.016 | 1.060 | 1.003 | 1.001 | 1.022 | 1.028 | 1.023 | 1.024 | 1.010 | 1.023 | 1.007 | 0.981–1.080 |
| short_mix | 2048 | 2.02 | 0.975 | 1.074 | 0.996 | 1.002 | 1.017 | 1.025 | 1.019 | 1.019 | 0.975 | 1.019 | 1.004 | 0.988–1.058 |
| short_mix | 4096 | 3.07 | 1.043 | 1.030 | 1.044 | 1.002 | 1.001 | 0.998 | 1.002 | 1.000 | 1.044 | 1.002 | 1.001 | 0.989–1.012 |
| short_mix | 32768 | 65.84 | 1.006 | 1.002 | 1.011 | 1.000 | 1.006 | 1.006 | 1.007 | 1.006 | 1.011 | 1.003 | 0.998 | 1.001–1.012 |
| 几何均值 |  |  | 0.981 | 1.030 | 0.981 | 1.000 | 1.023 | 1.024 | 1.022 | 1.024 | 0.980 | 1.023 | 1.002 |  |

## 按字段分组比较

每行的前两项比较是否采用分组记分牌，接下来两项比较是否缩短
LDG 间隙。后面三项只改变 IMAD 间隙。最后一列则把三个改变合并后
与原始 LLVM 默认版比较。各列均直接由同轮样本相除得到。

| CTA | waits_long/llvm_default | waits_short/base_short | grouped_long/waits_long | llvm_tuned/waits_short | base_short/llvm_default | waits_short/waits_long | llvm_tuned/grouped_long | llvm_tuned/llvm_default |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 64 | 0.989 | 0.984 | 0.997 | 1.000 | 1.001 | 0.996 | 1.009 | 0.990 |
| 128 | 0.981 | 0.997 | 0.992 | 0.998 | 0.992 | 0.999 | 1.003 | 0.983 |
| 256 | 1.007 | 1.003 | 0.999 | 1.003 | 1.005 | 1.007 | 0.998 | 1.009 |
| 384 | 1.035 | 1.009 | 0.997 | 1.007 | 0.997 | 0.984 | 1.002 | 1.029 |
| 512 | 1.073 | 1.079 | 1.002 | 1.004 | 0.999 | 0.999 | 1.003 | 1.078 |
| 640 | 1.049 | 1.063 | 1.003 | 0.997 | 0.998 | 1.003 | 1.000 | 1.048 |
| 768 | 1.075 | 1.076 | 1.001 | 0.999 | 1.002 | 1.002 | 1.002 | 1.078 |
| 1024 | 1.022 | 1.020 | 0.999 | 0.998 | 1.001 | 1.004 | 1.001 | 1.024 |
| 2048 | 1.017 | 1.023 | 1.001 | 0.998 | 1.002 | 1.004 | 0.999 | 1.019 |
| 4096 | 1.001 | 0.999 | 1.003 | 1.002 | 1.002 | 1.000 | 0.999 | 1.000 |
| 32768 | 1.006 | 1.006 | 1.000 | 1.001 | 1.000 | 0.999 | 1.000 | 1.006 |

在 512 个 CTA 下，保持原 IMAD 间隙和改用短 IMAD 间隙时，
只换记分牌得到的时间比分别为 1.073 与 1.079。
此处 `llvm_tuned/llvm_default` 在五个种子各自的中位数范围为
1.073 至 1.090。把分母换为 CUDA 原生版本后，合并 65 轮得到 1.087。
这个测量与主套件的 1.116 有差别，两个实验的其他候选和批大小也不同。
独立加载的两个调优版在本轮此形状下的时间比为 0.998。

在 768 个 CTA 下也能看到相似差距。到 4096 个 CTA 时，
只改变记分牌的两个时间比变为 1.001 和 0.999。
自动调度器保留了原有的窄加载策略。

检查 `--dump-dir` 输出的 SASS 可见，分组方案把第 17 至 23 号的
七条 LDG 放在同一写屏障 SB5 下，第 30 号 IMAD 等待 SB5。
默认版这里的 SB5 仅覆盖第 17、18 号两条 LDG，
第 19、21、23 号加载上另有等待。这组测量能定位差异来自记分牌
布局和等待位置，尚不能确定具体硬件队列的占用情况。

## 用编辑接口复现

在提交 `18e72e1d` 上，[编辑示例](scoreboard_edit.py) 从 `--schedule tuned`
出发，以一条 `{"op":"scoreboards","policy":"conservative"}` 编辑改变
等待分组。预览后用 `expected_revision` 校验候选，重新编译、验证并回放。
两份 cubin 的 SHA256 分别与上文 `llvm_tuned` 和 `base_short` 相同。
寄存器分配、指令顺序和复用标记保持一致。候选静态 stall 总和增加了
3 个周期，实际耗时还取决于动态等待。

这次在同一台 5090 上使用 `validate` 独立采集了
[五个种子的样本与正确性记录](scoreboard-edit-5090.json.gz)。
每个种子用 31 轮随机正反序配对，每张 CUDA graph 发射 16 次。
同一对内的地址与输入相同，两个版本都核对了 CPU 参考、只读输入和保护区。
每个版本、形状、种子组合还在计时区间外检查了 64 次 graph 输出，
其中包括两次预热。未锁定频率。本轮的候选数量和检查方式与上文不同。

下表时间为每次发射的微秒中位数。时间比为各轮候选与原版耗时之比，
在每种网格的 155 个配对样本上汇总。分母均为分组版。

| CTA | 分组 µs | 保守 µs | 时间比中位数 | P10 至 P90 | 各种子中位数范围 |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 512 | 1.191 | 1.148 | 0.9620 | 0.9013–1.0188 | 0.9474–0.9806 |
| 768 | 1.340 | 1.247 | 0.9299 | 0.8765–0.9774 | 0.9200–0.9356 |
| 4096 | 3.446 | 3.381 | 0.9854 | 0.9521–1.0211 | 0.9703–0.9959 |

在 768 个 CTA 上差异最明显。另两个形状的 P10 至 P90 跨过 1。
该接口保留两种策略，调用方可按实际网格做配对测试。

```sh
e=experiments/sm120_schedule
for seed in 317 841 1297 1961 2213
do
    python3 "$e/scoreboard_edit.py" --gpu --seed "$seed" --dump-dir "build/narrow-$seed"
done
python3 -m sassllvm build/narrow-317/short_mix.ll --schedule tuned \
    --scoreboards conservative --emit cubin -o build/short_mix.cubin
cmp build/short_mix.cubin build/narrow-317/short_mix.cubin
```

省略 `--gpu` 即可在 CPU 上复核存档散列并导出补丁。

## 复核

重新采集时在仓库根目录运行，使用上面给出的编译器和 CUDA 版本。

```sh
e=experiments/sm120_schedule
out=$(mktemp -d)
python3 "$e/compare_llvm.py" --suite narrow_loads --replicas --verify-only
for seed in 317 841 1297 1961 2213
do
    python3 "$e/compare_llvm.py" --suite narrow_loads --replicas --pairs 13 --batch 16 \
        --seed "$seed" --json "$out/$seed.json"
done
python3 "$e/summarize.py" "$out"/*.json --archive "$out/narrow-13.4.json.gz"
```

用以下命令直接复核仓库中的数据。第二条命令按组比较硬件等待和计算间隙。
每个时间比独立从同一轮采样得到。

```sh
cd experiments/sm120_schedule
python3 summarize.py --relative-to llvm_default narrow-13.4.json.gz
python3 - <<'PY'
import gzip, json
from summarize import row, summarize
runs = json.load(gzip.open('narrow-13.4.json.gz'))
pairs = [
    ('waits_long', 'llvm_default'), ('waits_short', 'base_short'),
    ('grouped_long', 'waits_long'), ('llvm_tuned', 'waits_short'),
    ('base_short', 'llvm_default'), ('waits_short', 'waits_long'),
    ('llvm_tuned', 'grouped_long'), ('llvm_tuned', 'llvm_default'),
]
tables = {b: summarize(runs, relative_to=b, emit=lambda *cells: None) for _, b in pairs}
row('CTA', *(f'{a}/{b}' for a, b in pairs))
row(*['---:'] * (len(pairs) + 1))
for key in tables['llvm_default']:
    row(key[1], *(f'{tables[b][key][a]:.3f}' for a, b in pairs))
PY
```
