# semu

semu 在 CPU 上解码和执行 NVIDIA Hopper SM90、Blackwell SM100 和 SM120 的 SASS。
同一进程可以加载多个架构的 cubin。每个内核自带目标架构，每次启动独立选择执行模式。
三架构首个里程碑的测试范围、真机证据和未通过用例见[实施记录](../SIM_PLAN.md#多架构里程碑-m1)。

| 模式 | 适用场景 | 执行方式 |
|---|---|---|
| `--precise`（默认） | 定位数值差异、回放真机样本 | 按目标架构解释浮点修饰、转换和矩阵累加。精度证据按指令和输入类型记录 |
| `--fast` | 大网格、吞吐量测试 | 按 32 位掩码执行 32 路 warp，结合宿主 SIMD、CPU 工作线程和可选 LLVM ORC JIT。允许浮点结果有差异 |
| `--mechanism` | 排查过早读写、漏等屏障、竞争和死锁 | 在正确性模式算术上模拟发射、依赖、异步完成与部分微架构时序。周期数用于诊断，不能直接预测真机耗时 |

## 首次运行

在仓库根目录执行。核心库和 CLI 需要 C++20 和 CMake 3.20 以上，下面使用 Ninja。
构建使用提交到 [generated/](generated/) 的表，无需 CUDA 驱动、GPU 或 Python。

```bash
cmake -S semu -B semu/build -G Ninja -DCMAKE_BUILD_TYPE=Debug
cmake --build semu/build -j4
ctest --test-dir semu/build --output-on-failure
SEMU=semu/build/cli/semu
"$SEMU" capability --arch=sm100
"$SEMU" disasm --arch=sm90 0x794d 0x000fea0003800000
"$SEMU" load tests/m2_smoke.cubin
```

[随仓库提供的示例](../tests/m2_smoke.cu) 计算 `y = x * 2 + 1`。下例在模拟全局内存中放入两个
FP32 值 1 和 2，随后预留 8 字节作为输出。参数依次为两个 64 位字节偏移 0、8 和元素数 2。

```bash
for mode in precise fast mechanism; do
  "$SEMU" run --"$mode" --summary \
    --global=0000803f000000400000000000000000 \
    --param-hex=0000000000000000080000000000000002000000 \
    tests/m2_smoke.cubin k 1 32
done
```

三次输出的 `global` 都应为 `0000803f00000040000040400000a040`，末尾两个 FP32 值为 3 和 5。
使用 `--global-file` 和 `--global-out` 可以传递二进制镜像。去掉 `--summary` 后还会返回各 lane 的寄存器。
命令行参数放在 cubin 路径之前。运行 cubin 时，模拟器从 ELF 读取目标架构。
`--arch` 用于查看能力表或直接解码指令字，省略时兼容原 SM120 用法。

## 指令覆盖

| 目标 | ISA 变体 | 功能级 | 解码级 | 参数在常量区 0 的起点 |
|---|---:|---:|---:|---:|
| SM90 | 1589 | 1048 | 541 | `0x210` |
| SM100 | 1380 | 902 | 478 | `0x380` |
| SM120 | 1414 | 912 | 502 | `0x380` |

按编码变体计数，包含别名、图形指令及语义待确认的形式。用
`semu capability --arch=sm90 --json` 查看逐行状态。功能级表示有执行路径，个别修饰符和非法组合仍会报错。
TMA 和 MXQMMA 有实验性执行路径，公开能力等级仍为解码级。OMMA 保留 `gpu_waiver`，
QMMA 的 E3M2 和 E2M3 保留 `user_skip`。这些标记不提供真机一致性保证。
三代均支持 [CTA 命名屏障的状态字和 warp 结果](docs/NAMED_BARRIERS.md)。
`R2B` 的执行路径复现计算内核报错。SM100、SM120 机制模式还区分 fixed 和 MIO 的发射等待。
[SM90 验证报告](docs/H800.md)记录了 H800 通道的 280 个基础配置及两个追加配置。
SM90 的[寄存器 GATHER 和 SCATTER](../notes/sm90/data/register_permute/README.md)
以及 [GENMETADATA 和 SPMETADATA](../notes/sm90/data/sparse_metadata/README.md)
已经过 H100 与 H800 SXM5 对照。H100 另测了从索引生成、数据压缩到
`HMMA.SP` 和 `IMMA.SP` 的两条 2:4 矩阵链路。SM100 的同名形式仍只解码。
[B200 实验手册](docs/B200.md)包含真机测量结果、屏障和双 CTA 缩放的离线回放命令。

### 检查实际 cubin 中的指令

在仓库根目录执行以下命令。单独的 cubin 只需 CPU。扫描主机库时还需本地
`cuobjdump`，按批次提取目标架构的镜像。工具只读取代码段，不加载库或启动内核。

```bash
python3 semu/tools/audit_compute.py --strict tests/m2_smoke.cubin
python3 semu/tools/audit_compute.py --probe semu/build-rel/cli/semu_probe \
    --batch-size 64 --json "$CUDA_HOME/lib64/libcublasLt.so" > coverage.json
```

汇总按 16 字节指令槽计数。全零填充单列。`--strict` 遇到非零非法编码、歧义或
缺少执行处理函数时返回非零。JSON 每个变体列出首个样本的镜像、代码段、段内 PC、
原始指令字、处理函数是否存在及公开能力等级。静态扫描包含不可达代码和填充，
无法证明运行时的数值、控制流或同步正确性。检查稀疏矩阵布局可用
[`audit_sparse.py`](tools/audit_sparse.py)。

### 回放本机 PyTorch 的预编译内核

[`torch_kernels.py`](tests/torch_kernels.py) 用 `cuobjdump` 提取本机
PyTorch 2.13.0+cu130 的 CUDA 镜像，按符号查找 ATen 内核，在 CPU 上构造参数和参考数据。
它不导入 PyTorch，也不需要可用的 GPU。每种架构包含 14 个用例，覆盖 AMP 缩放、
多张量原地反缩放、向量加法、两种 Softmax 和 LayerNorm。三种模式都比较完整内存镜像，
包括只读输入和保护区。机制模式遇到寄存器冒险时终止。

```bash
# TORCH_CUDA 指向本机 torch/lib/libtorch_cuda.so
python3 semu/tests/torch_kernels.py --cli semu/build-rel/cli/semu "$TORCH_CUDA"
python3 semu/tests/torch_kernels.py --cli semu/build-rel/cli/semu \
  --arch sm100 --mode mechanism --case add_d "$TORCH_CUDA"
```

也可传入已提取的 cubin 文件，或配置 CMake 时加
`-DSEMU_TORCH_CUDA_LIBRARY="$TORCH_CUDA"` 启用 `torch_kernels` 测试。
ATen 模板符号、按值传参的结构和线程块大小都与 PyTorch 版本有关。
其他版本缺少指定实例时工具会列出未找到的用例。

## 开发与验证

- [使用手册](docs/USER_GUIDE.md) 介绍启动参数、内存、调试、性能统计和故障诊断。
- [C++ 示例](docs/API_EXAMPLES.md) 介绍如何集成 `semu_core`、选择目标并接入内存后端。
- [Triton 和 Gluon 回放](docs/TRITON.md) 介绍离线编译、上游 pytest 和捕获样本的验证范围。
- [性能后端](docs/FAST_BACKEND.md) 记录 SIMD、JIT、回退条件和基准方法。
- [机制模式](docs/MECHANISM.md) 与[异步内存](docs/ASYNC.md) 说明记分牌、发射顺序、竞争、TMA 和集群。
- [矩阵](docs/MATRIX.md)、[向量浮点](docs/FP_VECTOR.md)和[打包运算](docs/PACKED.md)记录数值模型与验证边界。

完整门禁使用 Python、NumPy 和从仓库原始 ISA 文件提取的 JSON。首次生成或原始文件变更后运行提取器，
再配置 CMake 以注册依赖数据库的测试。L1TEX 参考检查还需要相邻的 `../arch/l1tex`，
其他位置可用 CMake 参数 `-DL1TEX_ARCH_DIR=...` 和同名环境变量指定。

```bash
for sm in 90 100 120; do python3 "tools/parse_sm${sm}.py"; done
cmake -S semu -B semu/build
cmake --build semu/build -j4
bash tools/run_semu_cpu_gate.sh semu/build
```

修改 ISA 生成器或数据库后，用 `python3 semu/tools/gen_isa.py --shapes` 和
`python3 semu/tools/gen_capability.py` 更新表。CTest 的 `isa_regen` 和 `manifest_regen`
会检查再生成结果。可选的 CUDA 工具链回放使用 `-DSEMU_ENABLE_CUDA_TOOL_TESTS=ON`，
Triton 回放使用 `-DSEMU_ENABLE_TRITON_TESTS=ON`。两套回放都可以在没有 GPU 的环境运行。
