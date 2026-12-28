# RTX 5090 上同地址全局原子加的等待

[测试入口和重现命令](README.md) 使用单独的
[LLVM IR](ticket_overlap.ll) 与 [CUDA 参考](ticket_overlap.cu)。
每个线程连续执行四次全局原子加一，一个 warp 内每组相邻线程共用一个计数器。
组大小为运行时参数，在 1、2、4、8、16、32 六种争用程度下每个版本执行
完全相同的机器码。每个 warp 的旧值总和有确定的 CPU 参考，每次启动
把全局计数器恢复到零。

2026-12-28 在提交 `c5ebd9c2be75a8d22d57ae256fbb05d402b8dcac` 上用
`git archive` 固定源码，单独复制同期的 `sass-llc`。
`sass-llc` 可执行文件的 SHA256 为
`30b14afa0a98faa8b9c682591d2116d5b4a50735c157408d2a10d0e01030dbe6`。

## 单独观察等待的效果

`llvm_tuned` 保留直接生成的控制码。为让下一条指令能够等待前一条
指令声明的写屏障，`spaced` 给前三条请求保留至少两个周期。
`paired` 从 `spaced` 出发，第三条请求等待第二条的写屏障。
`serial` 也从 `spaced` 出发，后三条请求各等待上一条的写屏障。
数字仅适用于该程序及其记分牌分配。屏障号可以复用，一次等待可能覆盖
同一屏障上的多个请求。除上述等待位和必要的 stall 外，每条机器码都相同。

计时输入是全零的计数器数组，所有候选在同一条流上使用相同的计数器地址。
配对前后检查全部输出、输入复原和两侧保护区。每个形状使用种子 317、841、1297、1961、2213，
每个种子随机正反序测量 13 轮，每张 CUDA graph 有六次发射。
各形状的时间比为同一轮两个时间的比值中位数。未锁定设备时钟。

实测使用 NVIDIA GeForce RTX 5090，驱动 615.71.10，CUDA 13.4.59。
四次原子加使用的写屏障依次是 SB0、SB0、SB2、SB2。如下表所示，
`paired` 给第三条请求增加的一次等待实际覆盖前两次原子加。
第四条请求始终保留对读屏障 SB1 的等待。最后将计数器清零的原子加
不在这四条指令中，它的控制码始终相同。

| 版本 | 四条原子加的 stall | 第二条 req | 第三条 req | 第四条 req |
| --- | --- | --- | --- | --- |
| llvm_tuned | 1, 1, 2, 2 | 无 | 无 | SB1 |
| spaced | 2, 2, 2, 2 | 无 | 无 | SB1 |
| paired | 2, 2, 2, 2 | 无 | SB0 | SB1 |
| serial | 2, 2, 2, 2 | SB0 | SB0 | SB1 与 SB2 |

## 在什么时候值得等待

以 `spaced` 为分母，`serial` 的时间比在 18 个形状中从 0.625 到 1.359。
仅看几何均值 0.994 很容易错过两个方向上的差异。

- 每组 32 个线程、1024 个 CTA 时，三次等待使时间减少约 37.5%。
  同一行只加中间一次等待也能减少约 25.5%。
  这个负载下五个种子的 `serial/spaced` 中位数均在 0.618 至 0.630。
  如果计入把两处 stall 从 1 增大到 2 的变化，
  `serial/llvm_tuned` 的配对中位数为 0.622。
- 同样的争用程度在 8192 个 CTA 下减少约 12.5% 的用时。
  换成 64 个 CTA 后时间比为 1.005，轮间波动覆盖 1。
- 每个线程独享一个计数器、64 个 CTA 时，等待使时间增加约 35.9%。
  这说明即使知道每个线程的四条指令访问相同地址，
  仍需要考虑线程之间是否共用计数器和发射规模。
  该实验没有改变自动调度器的默认等待策略。

## 时间比与波动

[原始配对时间](ticket-waits-13.4.json.gz) 中每个形状有 65 轮。
`lanes_N` 表示每 N 个线程共用一个计数器。`spaced µs` 是该版本每次发射
的时间中位数，其他版本均以同轮的 `spaced` 为分母。
`native` 是独立编译的 CUDA 参考，三个 `_copy` 列是对应映像的独立加载。
最后一列给出 `serial/spaced` 在该形状内的 P10 与 P90。

| kernel | CTA | spaced µs | native | llvm_tuned | paired | serial | native_copy | serial_copy | llvm_tuned_copy | serial P10–P90 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| lanes_1 | 64 | 1.29 | 0.984 | 1.010 | 1.195 | 1.359 | 0.998 | 1.308 | 1.006 | 1.233–1.463 |
| lanes_1 | 1024 | 2.63 | 0.913 | 1.002 | 1.011 | 0.991 | 0.947 | 0.985 | 1.007 | 0.945–1.057 |
| lanes_1 | 8192 | 11.19 | 0.993 | 1.000 | 0.998 | 1.000 | 0.989 | 1.000 | 0.998 | 0.993–1.012 |
| lanes_2 | 64 | 1.32 | 0.990 | 1.006 | 1.164 | 1.272 | 0.979 | 1.289 | 0.996 | 1.180–1.379 |
| lanes_2 | 1024 | 2.67 | 0.908 | 0.995 | 1.005 | 1.003 | 0.878 | 1.003 | 1.005 | 0.974–1.035 |
| lanes_2 | 8192 | 10.54 | 0.970 | 1.000 | 1.010 | 1.096 | 0.968 | 1.097 | 0.998 | 1.087–1.103 |
| lanes_4 | 64 | 1.50 | 0.864 | 0.998 | 1.066 | 1.142 | 0.863 | 1.146 | 1.005 | 1.066–1.299 |
| lanes_4 | 1024 | 3.18 | 0.944 | 1.009 | 0.982 | 0.987 | 0.946 | 0.999 | 0.978 | 0.939–1.030 |
| lanes_4 | 8192 | 13.63 | 0.971 | 1.000 | 0.973 | 0.999 | 0.971 | 0.999 | 1.000 | 0.992–1.007 |
| lanes_8 | 64 | 1.69 | 0.984 | 0.980 | 1.003 | 1.085 | 0.979 | 1.104 | 1.001 | 0.963–1.165 |
| lanes_8 | 1024 | 3.58 | 0.958 | 0.999 | 0.970 | 1.005 | 0.959 | 0.995 | 1.004 | 0.956–1.059 |
| lanes_8 | 8192 | 16.33 | 0.944 | 1.000 | 0.953 | 0.917 | 0.946 | 0.917 | 1.000 | 0.912–0.929 |
| lanes_16 | 64 | 3.24 | 0.958 | 1.005 | 1.003 | 1.024 | 0.958 | 1.023 | 1.010 | 0.993–1.084 |
| lanes_16 | 1024 | 6.77 | 0.990 | 1.003 | 0.880 | 0.837 | 0.996 | 0.841 | 1.001 | 0.819–0.853 |
| lanes_16 | 8192 | 34.48 | 0.978 | 1.002 | 0.951 | 0.904 | 0.978 | 0.904 | 1.000 | 0.899–0.909 |
| lanes_32 | 64 | 8.63 | 0.979 | 1.001 | 1.003 | 1.005 | 0.984 | 1.004 | 1.002 | 0.978–1.031 |
| lanes_32 | 1024 | 18.80 | 0.944 | 1.004 | 0.745 | 0.625 | 0.947 | 0.622 | 1.001 | 0.613–0.634 |
| lanes_32 | 8192 | 84.67 | 0.975 | 1.002 | 0.941 | 0.875 | 0.974 | 0.875 | 1.002 | 0.869–0.880 |
| 几何均值 |  |  | 0.958 | 1.001 | 0.987 | 0.994 | 0.958 | 0.994 | 1.001 |  |

在 18 个形状中，`serial_copy/serial`、`llvm_tuned_copy/llvm_tuned`
与 `native_copy/native` 的最大比值分别为 1.017、1.012 和 1.033。
比较 CUDA 和任一直接 LLVM 版本时，还需计入地址计算、寄存器布局
等影响。这里固定的物理指令仅指四个直接 LLVM 版本。
`lanes_32` 使用运行时参数控制争用，和 [主套件](snapshot-results.md) 的
常量版 `global_tickets` 有不同的地址计算及收尾代码。

## 用交互接口得到相同的四个 cubin

在计时版本之后，[编辑接口](../../sassllvm/EDITING.md) 增加了
`min_stall` 和 `wait_for`。以下代码在 `1006ac87` 上复核。
它从 LLVM IR 开始，按指令 ID 设置约束，导出 JSON 补丁并在新会话重放。
四组生成结果与计时归档中的对应 cubin 逐一匹配。
可以在仓库根目录运行，不会发射 GPU 内核。

```sh
python3 - <<'PY'
import gzip, json
from hashlib import sha256
from pathlib import Path
from sassllvm import select_ir
from sassllvm.editor import Session

folder = Path("experiments/sm120_schedule")
kernel = select_ir((folder / "ticket_overlap.ll").read_bytes())
with gzip.open(folder / "ticket-waits-13.4.json.gz") as f:
    measured = json.load(f)[0]["cases"]["lanes_32"]["direct"]
for variant, waits in (("llvm_tuned", None), ("spaced", ()), ("paired", (1,)), ("serial", (0, 1, 2))):
    s = Session(kernel, order_strategy="default", schedule_mode="tuned")
    if waits is not None:
        rows = s.dispatch({"op": "check"})["rows"]
        ids = [r["id"] for r in rows if r["mnemonic"] == "ATOMG"][:4]
        edits = [{"op": "min_stall", "id": i, "cycles": 2} for i in ids[:3]]
        edits += [{"op": "wait_for", "producer": ids[j], "id": ids[j + 1]} for j in waits]
        result = s.dispatch({"op": "apply", "base": s.revision, "edits": edits})
        assert result["ok"], result.get("error")
        patch = s.dispatch({"op": "patch", "checked": True})["patch"]
        fresh = Session(kernel, order_strategy="default", schedule_mode="tuned")
        replay = fresh.dispatch(json.loads(json.dumps(patch)))
        assert replay["ok"] and fresh.compiled.cubin == s.compiled.cubin
    digest = sha256(s.compiled.cubin).hexdigest()
    print(variant, digest)
    assert digest == measured[variant]["sha256"]
PY
```

`waits` 中的 0、1、2 分别表示在第一和第二、第二和第三、第三和第四次
原子加之间等待。每个约束通过对应生产者和使用者的指令 ID 指定，
无需在补丁里写死 SB 编号。这里的散列比较要求同一份机器码。
换用产生不同物理指令的新编译器时，应重新校验各候选的输出和耗时。

## 复核方法

在仓库根目录执行。第一条汇总命令隔离额外等待，第二条包含设置两个周期
等待距离的代价，第三条以 CUDA 参考为分母。

```sh
cd experiments/sm120_schedule
python3 summarize.py --relative-to spaced --focus serial ticket-waits-13.4.json.gz
python3 summarize.py --relative-to llvm_tuned --focus serial ticket-waits-13.4.json.gz
python3 summarize.py ticket-waits-13.4.json.gz
```

从仓库根目录重新采集时使用同一版本的后端和 CUDA 工具。

```sh
out=$(mktemp -d)
e=experiments/sm120_schedule
python3 "$e/check_ticket_waits.py" --verify-only
for seed in 317 841 1297 1961 2213
do
    python3 "$e/check_ticket_waits.py" --pairs 13 --batch 6 --seed "$seed" --json "$out/$seed.json"
done
python3 "$e/summarize.py" --relative-to spaced --focus serial "$out"/*.json
```

使用提交 `a2ae069c` 或更新版本的汇总工具，可以再检查副本相对各自
原件的差异。以下命令在归档所在的目录中运行。

```sh
python3 summarize.py --overview ticket-waits-13.4.json.gz \
    --ratio serial/spaced --ratio paired/spaced --ratio serial/llvm_tuned \
    --ratio serial_copy/serial --ratio llvm_tuned_copy/llvm_tuned --ratio native_copy/native
```
