# 均匀循环回边实测

2026-12-28，NVIDIA GeForce RTX 5090，驱动 615.71.10。
[探针](check_backedge.py) 使用手写 SASS、五个随机种子、每个种子
11 轮正反序配对、每批 8 次执行。每个形状的时间比是 55 次配对比值的
中位数，分母为改动前 `tuned` 策略产生的控制码。各形状等权计算几何均值。
[实验方法](README.md#均匀分支回边) 说明累加器、控制码和输出核对方式。

## 观察结果

[乘加链](gb202-backedge.json.gz) 使用提交 `b44d124` 的调度器。
24 个循环体中有 14 个在回边分支求出了一个周期的等待，即 W1。
[短循环](gb202-backedge-short.json.gz) 和 [起点对齐](gb202-backedge-alignment.json.gz)
使用提交 `722b14b`，调度器与前者一致。短循环包括 2–11 个独立累加器各做
一次乘加，以及部分各做两次乘加的组合。起点对齐实验在循环体之前添加
0–7 条 NOP，遍历取指行内的八个位置。每个循环包含八个累加器各做四次乘加。
三个矩阵在每个测量轮次中的程序字节都通过了预先构建的 SHA256 核对。

下表仅统计原本为 W1 的循环。Y 表示控制码里的 END_GROUP 位。

| 实验 | W1 循环体数 | CTA | W1 Y1 | W5 Y1 | W6 Y1 | W6 Y0 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 乘加链 | 14 | 64 | 1.0001 | 1.0009 | 1.0003 | 1.0005 |
| 乘加链 | 14 | 1024 | 0.9679 | 0.9607 | 0.9611 | 0.9790 |
| 短循环 | 32 | 64 | 1.0007 | 1.0009 | 1.0003 | 1.0002 |
| 短循环 | 32 | 1024 | 0.9436 | 0.9179 | 0.9177 | 0.9319 |
| 起点对齐 | 16 | 64 | 1.0002 | 1.0007 | 1.0007 | 0.9998 |
| 起点对齐 | 16 | 1024 | 0.9789 | 0.9739 | 0.9740 | 0.9868 |

W5 Y1 和 W6 Y1 耗时非常接近。采用 W6 Y1 后，短循环的高并发形状全部
更快，时间比范围为 0.803–0.966。低并发形状的差异较小。原本等待更多
周期的循环效果不一，例如 W3 的 `FFMA_3x8` 在 1024 个 CTA 上慢约 1%。

## 使用条件

[回边优化](../../assembler/loop_timing.py) 在可选 `grouped` 合成阶段
运行，保留默认策略和合法性验证标准。仅在整个 CFG 的并行执行历史上界为
1、没有显式完成协议、循环由一个基本块组成、回边为无额外谓词的
`BRA.U UPq` 且原控制为 W1 Y0 时考虑改成 W6 Y1。块内至少要有两个
各自读写自身的独立普通 FFMA 或 IMAD 累加器。仅允许额外的统一整数
计数、统一谓词比较和独立的 HFMA2 常量准备。不得有循环内 scoreboard
claim，允许循环头等待初值。需要保持发射组开放的约束优先。

对三个矩阵的 72 个配置重新调度后，62 个 W1 结果与实测的 W6 Y1 映像
逐字节一致，另 10 个保留原映像。所有变体再次通过 GPU 校验。
[单元测试](../../tests/asm_construct/test_loop_timing.py) 覆盖分歧、
交叉依赖、其他间隙和对既有 W1 控制码的验证。

## 复现

直接重算上表和逐形状数据。

```sh
python3 experiments/sm120_schedule/summarize.py experiments/sm120_schedule/gb202-backedge*.json.gz
```

重跑旧策略时可将更新后的探针与原始调度器放在临时目录中。
以下命令同时保留仓库根目录作为已有依赖的搜索路径。

```sh
out=$(mktemp -d)
git archive 722b14b -- assembler experiments/sm120_schedule sassdbg | tar -x -C "$out"
cp experiments/sm120_schedule/check_backedge.py "$out/experiments/sm120_schedule/"
for matrix in chains short alignment; do
    for seed in 317 841 1297 1961 2213; do
        PYTHONPATH="$PWD" python3 "$out/experiments/sm120_schedule/check_backedge.py" \
            --suite "$matrix" --seed "$seed" --pairs 11 --batch 8 \
            --json "$out/$matrix-$seed.json"
    done
done
python3 experiments/sm120_schedule/summarize.py "$out"/*.json
```
