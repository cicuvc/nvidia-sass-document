# sm_120 直出后端验证记录

2026 年 12 月 28 日，编译器版本 `18e72e1d`，记分牌复核脚本版本 `cf258a86`。
设备为 NVIDIA GeForce RTX 5090，驱动 615.71.10。
以下命令从仓库根目录运行。编译与回放只需 CPU。
硬件验证需可用的 sm_120，计时需独占测试卡。

## 先编译一个内核

这是独立构建的 LLVM 23 目标。C++ 侧运行 GlobalISel 和各个目标 pass，
Python 侧接收虚拟指令，完成排序、分配、控制码求解、校验和编码。
系统的 `llc` 保持原样。输入可以是文本 IR 或 bitcode，每次选择一个入口。
指令流从 LLVM 直接进入本仓库的 SASS 汇编器，全程不生成 PTX。
`llvm.nvvm.read.ptx.sreg.*` 是 LLVM 的 intrinsic 名称。

构建前将 LLVM 23 的 `bin` 目录加入 `PATH`，以便找到 `llvm-config`
和 `llvm-tblgen`。这台机器可用
`export PATH=/opt/LLVM-23.1.0-Linux-X64/bin:$PATH`。
已经有 `build/llvm-sass/sass-llc` 时可直接执行下方的 Python 命令。

```sh
cmake -S llvm-sass -B build/llvm-sass -G Ninja \
  -DCMAKE_BUILD_TYPE=Release -DLLVM_DIR="$(llvm-config --cmakedir)"
cmake --build build/llvm-sass -j6

python3 -m sassllvm llvm-sass/examples/vadd.ll --schedule tuned -o build/vadd.sass
python3 -m sassllvm llvm-sass/examples/vadd.ll --schedule tuned \
  --emit cubin -o build/vadd.cubin
python3 -m sassllvm llvm-sass/examples/vadd.ll --emit check -o build/vadd.check.json
```

[构建和支持范围](README.md) 包括从 LLVM 源码构建的方法。
`build/llvm-sass/sass-llc` 单独运行时输出带有虚拟寄存器的 JSON。
用 `python3 -m sassllvm` 可以得到物理 SASS、完整控制码和可加载映像。
`--dump-mir` 将各阶段的 LLVM MIR 输出到标准错误，便于定位问题。

| 想尝试的功能 | 从这里开始 |
| --- | --- |
| Clang 只生成 LLVM IR，内联 FFMA 直接写 SASS | [SAXPY](examples/saxpy.cu) 和 [命令](README.md#clang-as-an-optional-ir-frontend) |
| 约束寄存器对、局部临时寄存器和读写同号 | [fixed.ll](examples/fixed.ll)，用 `--kernel group` 或 `--kernel tied` 选入口 |
| 静态私有数组和溢出共用栈帧 | [private.ll](examples/private.ll)，试用 `--max-regs 4 --spill` |
| 异步搬运、共享内存矩阵加载和 BF16 矩阵乘加 | [staged_mma.ll](examples/staged_mma.ll) |
| 动态 K 循环，BF16 输入输出及 FP32 累加 | [bf16_hgemm.ll](examples/bf16_hgemm.ll) 和 [四版 SASS 与 5090 实测](../experiments/sm120_schedule/bf16-hgemm-results.md) |
| 观察分支、循环 PHI 和不同线程分批退出 | [loop.ll](examples/loop.ll) 和 [逐路径估时](../sassllvm/EDITING.md) |
| 调整选指、排序、值绑定和单个操作数 | [编辑协议](../sassllvm/EDITING.md#requests-and-revisions) 和 [寄存器分配](../sassllvm/ALLOCATION.md) |

## 一次修改选指、排序和寄存器

```sh
python3 llvm-sass/examples/edit_vadd.py
diff -u build/vadd.sass build/edit-vadd/vadd.pinned.sass
```

[示例客户端](examples/edit_vadd.py) 启动交互进程，从 `inspect` 中找出
计算全局线程编号的 IMAD，以及前两条计算输入地址的 IMAD.WIDE。
它交换 IMAD 的两个乘数，调换两条地址计算的顺序，再将第一个地址
固定到寄存器对。预览拒绝从 R11 起始的方案，接受 R10、R11。
确认会话版本未变化后，客户端提交第二个方案，并在新进程中回放。
输出文件包括可审阅的补丁、物理 SASS 和两份逐字节一致的 cubin。
上面的 `diff` 会显示指令和控制码的变化，预期退出码为 1。
固定寄存器是为了演示约束，可能增加寄存器用量。

## 在 agent 会话中复现一次优化

```sh
python3 -m sassllvm.editor_optimize --objective cycles --latencies '{"*":12}' \
  --rounds 3 --budget 20 --report build/fib.report.json -o build/fib.patch.json \
  -- llvm-sass/examples/loop.ll --schedule tuned --emit cubin -o build/fib.cubin
python3 -m sassllvm llvm-sass/examples/loop.ll --schedule tuned \
  --patch build/fib.patch.json --emit cubin -o build/fib.replay.cubin
cmp build/fib.cubin build/fib.replay.cubin
```

该版本先改变加法选指，再按寄存器压力重新排序。给定上述延迟假设，
循环估计从每次 22 周期降到 21，静态 stall 总和从 43 降到 41。
假设中的 12 周期仅用于演示。实测需另用测试数据和设备计时。
在 5090 上验证了 1,024 个线程的 Fibonacci 结果，原映像与回放映像一致。
同轮检查还包括向量加法的原版、改选指和记分牌版、固定寄存器版及其回放，
以及内联 SASS 的 SAXPY。每个样本有 16,001 个有效元素，
末块保留越界线程，输入和输出保护区均完好。

接入自有 agent 时运行 `python3 -m sassllvm kernel.ll --interactive`，
按行发送 JSON 对象。先发 `{"op":"inspect"}` 获取站点和版本。
`preview` 可以批量试验，`fill` 查找能填入空隙的指令，`check` 报告限制依赖。
用 `apply` 同时提交基准和候选版本，再用 `{"op":"patch","checked":true}`
导出补丁。每次更改都会复核相关分配和控制码。换编译器后若基准版本变化，
应重新预览。默认关闭执行权限。只对可信内核和输入开启
`--allow-execution semu` 或 `--allow-execution gpu`，再发送 `validate`。

## 回归方法

循环优化版本 `7c7cad57` 从独立 Git 归档重新构建，开启下方 GPU、压力、
计时选项和 semu 后，674 项全部通过，零跳过。Clang、GCC 和启用断言的 LLVM
构建对 BF16 HGEMM 生成了逐字节相同的 cubin。下方原始里程碑的回归数字
对应文首列出的版本。

```sh
ctest --test-dir build/llvm-sass --output-on-failure
SASSLLVM_GPU=1 SASSLLVM_STRESS=1 SASSLLVM_TIMING=1 \
  python3 -u -m unittest discover -s tests/sassllvm -v
PATH=/usr/bin:/bin CUDA_VISIBLE_DEVICES='' python3 \
  experiments/sm120_schedule/replay_direct.py --dump-dir build/replay --check-scoreboards
```

测试使用 [semu](../semu/README.md) 时会查找 `semu/build/cli/semu`。
也可以设置 `SASSLLVM_SEMU`。测试 Clang 前端需将对应的 Clang 放在 PATH 中。
未打开设备、长时或计时选项时，相应测试会跳过。

- 本机 Clang 23 Release 构建，Python 3.11.2，启用 GPU、压力、计时和
  semu 相关测试。659 项全部通过，零跳过，用时 325 秒。
- Git 归档中用 GCC 12.2、LLVM 23.0.0git 静态库、Python 3.12.2
  重新构建，纯 CPU 运行 474 项通过，185 项按配置跳过。
- 在该 GCC 构建和启用断言的 LLVM 源码构建上分别开启 `SASSLLVM_GPU=1`，
  两套均有 633 项通过、26 项长时或计时测试按配置跳过。
- 使用同一套 LLVM 库，在 CPU 测试中收集的 570 组成功选指输入上，
  Clang 与 GCC 构建输出的 JSON 逐字节相同。另从本机 LLVM
  `fad60465c` 构建了启用断言的版本。8 组窄位宽计数、饱和减法和
  带溢出标志的运算因 LLVM 版本而存在标志或合法化序列差异。
- 42 个基准入口和 22 个示例入口在上述三套构建之间选指一致。
  循环选指补丁和窄加载记分牌补丁也都跨构建回放成功。
  三套构建运行 `edit_vadd.py` 得到相同的补丁、物理 SASS 和 cubin。
  42 组基准的默认、调优两种 cubin 共 84 份，逐一匹配计时归档的
  SHA256。重新读入磁盘上的 SASS，开启 `strict_deps` 回编也全部匹配。
- 对上述 84 份输出各试验另外两种记分牌策略。
  [CPU 复核](../experiments/sm120_schedule/README.md#只重建-llvm-直接输出)
  中 168 次切换全部完成预览、应用、严格回编、补丁回放和原版本恢复，
  其中 60 次改变了 cubin 字节。

## 浮点专项

```sh
m=experiments/sm120_math
python3 "$m/check_seeds.py"
python3 "$m/check_bounds.py"
for mode in default tuned
do
    python3 "$m/check_fp32.py" --schedule "$mode"
    python3 "$m/check_fp32.py" --schedule "$mode" --all-sqrt
    python3 "$m/check_fp64.py" --schedule "$mode"
done
```

- 两种调度策略各自检查 FP32 平方根全部 2³² 个输入位型。
  另对 FP32 除法和平方根分别抽测 50,331,648 个输入，对 FP64 两个操作
  分别抽测 16,777,216 个输入。未发现与参考结果的差异。
  [单精度](../experiments/sm120_math/reference.c)和
  [双精度](../experiments/sm120_math/reference64.c)比较器允许算术结果
  中 quiet NaN 的符号和负载不同。抽测未穷举所有除法输入组合。
- [FP64 推导和种子区间](../experiments/sm120_math/binary64.md)
  记录了规格化、最后一位校正及次正规数处理的依据。
- [显式舍入测试](../tests/sassllvm/test_explicit_math.py) 用整数构造
  精确参考，52 种 FP32、FP64 加法、乘法和 FMA 形式各测 512 组有限输入，
  两种调度共 53,248 个设备结果。另测负号、立即数和禁止合并的两次舍入。

## 5090 性能与边界

[同版本对照](../experiments/sm120_schedule/snapshot-results.md) 共有
45 个内核、123 个形状。下表两组覆盖范围重叠。数字是候选耗时除以
同轮 CUDA 参考耗时。每个形状取 51 个配对比值的中位数，再跨形状
取几何均值。只用 CUDA 编译器生成对照样本，未对 ptxas 做逆向或调试。

| 对照范围 | 内核 / 形状 | 默认 | tuned | tuned P10 至 P90 | 最大时间比 |
| --- | ---: | ---: | ---: | ---: | --- |
| 固定 CUDA 物理指令，只重算控制码 | 41 / 111 | 1.040 | 1.000 | 0.993–1.012 | 1.056，global_tickets |
| LLVM IR 直出完整内核 | 37 / 107 | 1.007 | 1.001 | 0.986–1.018 | 1.116，short_mix |

- [双精度除法与平方根](../experiments/sm120_schedule/fp64-residual-results.md)
  单独测了 12 个形状，调优版相对 CUDA 的几何均值为 0.941，
  最慢的形状是 64 个 CTA 的 `sqrt64x4`，比值 1.094。
- [窄加载编辑](../experiments/sm120_schedule/narrow-results.md#用编辑接口复现)
  在 768 个 CTA 上保留调优版的运算间隔，切换为保守记分牌后，
  候选与原版时间比为 0.930。网格和争用程度会影响等待的收益，
  也可参照[原子操作实验](../experiments/sm120_schedule/ticket-results.md)。
- [RF 读银行与复用](../sassllvm/ALLOCATION.md#validation) 默认启用。
  1,024 组单 warp 独立算术布局的读重叠估计平均绝对误差为
  每条指令 0.02374 个时钟周期。该估计只覆盖文档列出的算术窗口。
  写回时序、缓存返回和跨 warp 争用仍需要实测。写回偏好、GPR 溢出及重物化
  分别通过 `--writeback-aware`、`--spill`、`--rematerialize` 开启。

## 已知限制和原仓库回归

目前仅支持 sm_120。设备函数需内联，`--prepare` 可处理直接的非递归
调用和适合提升的私有对象。可扩展向量、动态栈、任意设备调用 ABI、
任意分歧路径上的集合操作尚未支持。内联 SASS 需声明操作数、临时寄存器和
副作用。编辑器能验证的等价改写有明确边界，超出支持范围的改写会被拒绝。

独立的 `python3 tools/run_tests.py --serial-first --verbose -j5`
运行了 200 个汇编器测试脚本，193 个成功退出。该套件还依赖 NumPy、
`python3 tools/parse_sm120.py` 生成的数据库和部分本地 cubin 样本。
在起点 `cc57225e` 使用相同数据库、cubin 样本和命令，184 个脚本
中 177 个成功退出。两个版本的 184 个共同脚本退出状态逐项一致，
本分支增加的 16 个脚本全部通过。下列 7 个脚本在两个版本均失败，
未修改它们的断言或样本。

| 失败脚本 | 观察 |
| --- | --- |
| `test_sassdbg_m10`、`test_sassdbg_m11c`、`test_sassdbg_m11d`、`test_sassdbg_m11g` | 原 `m2_smoke.cubin` 上未收到入口报告，或目标在分发器准备完成前退出。 |
| `test_jmp` | 测试子进程为绝对 JMP 提供相对标签，解析器在发射前拒绝。 |
| `test_tmap_helper` | 3 个张量描述符与驱动生成结果的第 2 号字第 21 位不同。 |
| `test_usetmaxreg` | 6 项运行时寄存器池预期不符。两个版本生成的 18 份测试 cubin 散列一致。 |
