# sm_120 直出 BF16 HGEMM 的循环与寄存器

[输入 IR](../../llvm-sass/examples/bf16_hgemm.ll) 使用四个标量 FP32 累加器 PHI。
每个 CTA 只有一个 warp，每轮沿 K 前进 16 个元素，计算 C 的 16 × 8 块。
A、B、C 均为连续行主序 BF16，最后写回时做一次舍入。
按 `(C, A, B, N, K)` 传参，使用 `grid=(N//8, M//16)` 和 `block=(32,)`。
M、N、K 分别为 16、8、16 的正整数倍，矩阵元素数小于 2³²，指针按 16 字节对齐。
内核使用 768 字节静态共享内存。

## 生成结果

固定原始标量 IR、默认指令排序和 `--schedule tuned`，各版本均未手工绑寄存器。
[实测归档](bf16-hgemm-5090.json.gz) 保存四版完整 SASS、提交号、输入与输出散列及每轮时间。
各阶段都重新编译并逐字节核对过计时用的 cubin。

| 版本 | 变化 | 静态指令 | K 循环 | 循环 MOV | 出口 MOV | 峰值活跃 GPR 字数 | 最高编号 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `4b334c4a` | 原始后端 | 84 | 36 | 13 | 4 | 26 | R26 |
| `a3fc3e6f` | 保留入口的地址缩放 | 84 | 32 | 13 | 4 | 28 | R29 |
| `8c63dddf` | 恢复四字累加器 PHI | 74 | 23 | 4 | 4 | 28 | R28 |
| `7c7cad57` | 共用回边和出口的等值字 | 66 | 19 | 0 | 0 | 28 | R29 |

统计含循环分支和三条谓词恒假的 LDS，均无 spill。峰值按分配器的活跃组计数，
最高编号包含对齐造成的空洞。两列都未做硬件分配粒度取整。

1. [SharedAddress](../../llvm-sass/SharedAddress.cpp) 保留循环外的四个地址缩放，
   在共享访问中折叠常量位移。两条依赖 K 索引的全局地址计算仍在循环里。
2. [TuplePHI](../../llvm-sass/TuplePHI.cpp) 按前驱和字序重建完整寄存器组。
   初始值在入口打包，HMMA 的四字结果直接送回 PHI。多用途、已绑定或换序的标量保留原路径。
3. [分配器](../../sassllvm/allocation_phi.py) 核对已排序的定义、读取和出口前驱，
   允许同一结果的回边快照和出口切片共用位置。旧累加器保留独立活跃区间。
   本例的最后一次读取允许 HMMA 原地更新 R0–R3，两条出口转换直接读取 R1、R0 和 R3、R2。
   出口有旁路、旧值还要读取或字序不匹配时，相关搬运可能保留。
   单前驱 LCSSA 转发也能识别。计数器的搬运由现有着色和拷贝合并消掉。

## RTX 5090 配对计时

2026 年 12 月 28 日，驱动 615.71.10。四版在相同地址上运行，
[CUDA Graph 计时器](timing.py) 每次随机排列四版，再按相反顺序测量并取平均。
每版预热两个图。随机种子 47、131、983 各测 17 轮。
单次耗时是 51 个样本的中位数，变化是每轮最终版相对原版耗时变化的中位数。
负数表示耗时缩短。

| M × N × K | 每图启动数 | 原版 µs | 最终版 µs | 耗时变化 | P10 至 P90 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 512 × 512 × 16 | 64 | 1.919 | 1.942 | +1.10% | 0.00% 至 +1.88% |
| 512 × 512 × 128 | 32 | 6.950 | 6.978 | +0.43% | +0.02% 至 +0.87% |
| 512 × 512 × 512 | 16 | 22.021 | 22.017 | +0.00% | −0.28% 至 +0.21% |
| 1024 × 1024 × 1024 | 8 | 164.160 | 164.222 | +0.03% | −0.27% 至 +0.30% |

短 K 略慢，大 K 的差别落在本次测量波动内。指令减少没有带来稳定加速。
输入每轮都等待搬运完成，只有一条 HMMA。后端保留了这条同步路径，未插入软件流水线。
计时覆盖这一个整块内核和这四种尺寸。

输入为 −32 到 32 之间的整数除以 8。每个乘积和中间和都是 1/64 的整数倍，
在这些尺寸下可精确累加。用主机 FP32 乘积舍入到 BF16 作参考，在计时区间外
核对每个图的输出和前后 256 字节保护区。另用
[逐次 HMMA 参考模型](../../tools/hmma_model.py) 对不同指数的有限 BF16 输入
[逐位验证](../../tests/sassllvm/test_bf16_hgemm.py)，包括 K=1024 和开启 spill 的配置。

## 复核

在仓库根目录[构建后端](../../llvm-sass/README.md#build-and-run)后，运行以下命令。
第一组命令只使用 CPU，导出四个阶段的 SASS，严格回编，比较当前输出与实测版本。

```sh
mkdir -p build/bf16-hgemm
python3 - <<'PY'
import gzip, hashlib, json
from pathlib import Path
from assembler import assemble_kernel
from sassllvm import compile_ir

with gzip.open("experiments/sm120_schedule/bf16-hgemm-5090.json.gz") as f:
    record = json.load(f)
src = Path(record["source"]).read_bytes()
assert hashlib.sha256(src).hexdigest() == record["ir_sha256"]
for name, stage in record["stages"].items():
    text = stage["sass"]
    code = assemble_kernel(text, arch="sm120", strict_deps=True).code
    assert hashlib.sha256(code).hexdigest() == stage["cubin_sha256"]
    Path(f"build/bf16-hgemm/{name}.sass").write_text(text)
image = compile_ir(src, schedule_mode="tuned")
assert hashlib.sha256(image.cubin).hexdigest() == record["stages"]["exit_views"]["cubin_sha256"]
Path("build/bf16-hgemm/bf16_hgemm.cubin").write_bytes(image.cubin)
PY
```

以下命令检查共享指针宽度、PHI 顺序、回边干涉以及设备上的矩阵结果。

```sh
PYTHONPATH=.:tests/sassllvm SASSLLVM_GPU=1 python3 -m unittest -v \
  test_shared_address test_tuple_phi test_allocation_exit test_bf16_hgemm
```
