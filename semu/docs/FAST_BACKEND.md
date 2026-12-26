# semu 性能模式与 32 路向量后端

`--fast` 默认使用 SIMD。普通 CPU 构建无 LLVM 依赖。选择 `--fast-backend=scalar` 可在保留相同浮点策略的条件下对照逐指令解释器。启用 LLVM 后，`--fast-backend=llvm` 将支持的算术块编译为本机代码。常量和全局访存仍由 C++ 调用 `MemoryService`。只运行一次的小内核通常适合默认 SIMD，长循环或同进程重复 launch 才有机会摊薄编译时间。

## 执行边界

- `fast::Program` 在 launch 时从解码结果创建不可变执行计划，同一 launch 的 worker 共享。每个 CPU 执行线程在栈上使用自己的临时寄存器块，每个寄存器是 32 个 32 位元素，谓词是 32 位掩码。只读入先读后写的寄存器，每个改动的寄存器只写回一次。带条件写的目的寄存器保留未执行 lane 的原值。读高低寄存器对时先读完源，支持目的与源重叠。
- 最大块长为 128 条 SASS。直接分支的目标、控制流、访存以及不能安全合并的指令通常会分块。ISETP 可在块尾产生单个谓词。部分 warp 只回写活跃 lane。如果同一 warp 的其他 PC 组也可运行，或剩余指令额度不足整个块，解释器逐条执行。单步、轨迹、热点采集、L1TEX、L2 和 race 检查避免批量执行。正确性模式和机制模式不走这些快速路径。
- 如果直接回跳只包围可向量化的纯算术和有限的计数、比较操作，后端最多连续执行 64 次迭代再让出调度。支持 SM90 常见的 ISETP 加条件 BRA，以及 SM100 和 SM120 常见的 UIADD3、UISETP 加 BRA.U。每次迭代更新循环携带的谓词，首次分歧时按 lane 写回 PC。自动展开的循环可能在算术之间穿插计数和比较。只有在旧计数值没有提前被读、谓词未被后续算术使用、比较的源不会被覆写时才调整它们的执行顺序。
- 性能模式只把可确认的操作数组合降低为向量代码。当前覆盖常见 MOV/MOV32I、IADD/IADD.64、IADD3、IMAD（含 .WIDE/.HI）、LEA.LO、IABS、LOP3.LUT、SEL、ISETP、FSEL、FADD、FMUL、FFMA、I2F/I2FP 的 S32/U32 到 F32 近偶舍入、F2I.S32.F32.TRUNC（含 NTZ），以及 HFMA2 清零、HADD2.F32 的半精度扩展和 F2FP.PACK_AB 的 FP16/BF16 舍入到最近偶数。带输出进位、复合谓词和隐式常量内存引用等复杂变体交回公共处理器。
- 普通 SIMD 使用可向量化的固定长度循环。x86 编译器支持函数级目标属性时，运行时检测 AVX2 与 FMA 并选择对应版本。LLVM ORC 将一个寄存器表示为 `<32 x i32>` 或 `<32 x float>`，将选择条件表示为 `<32 x i1>`，宽乘加在 `<32 x i64>` 中计算。JIT 代码只能访问寄存器、uniform 寄存器和掩码数组。一次提交至多 16 个块给 LLVM，合并批内重复块。进程内缓存最多 32 个不同的块，以完整操作数、修饰符及浮点检查策略匹配。机器码由缓存和活动执行计划共享持有，缓存淘汰后其他 worker 仍可继续执行旧计划。编译失败或缺少 LLVM 时可退回 SIMD。
- `--fast-fallback=exceptional` 是默认浮点策略。LLVM 在提交任何写回前检查活跃 lane 的 FP32 算术输入和结果。遇到 NaN、Inf 或非零次正规数时，整个块从原始输入交给 SIMD，只有异常 lane 调用精确算术。所有策略都会在宿主 FP32 转 S32 前检查范围，保证超界和非数不触发未定义行为。无法直接实现的舍入与刷新修饰符走公共处理器。`modifiers` 保留修饰符回退，`none` 放宽这些限制。性能模式不承诺与 GPU 逐位相同。
- 无动态地址的 LDC、LDCU、ULDC 每次只读取一次常量。对连续生效的 lane，普通 LDG.E/STG.E 在地址检查后合并传输，支持每 lane 自然对齐的 1、2、4、8、16 字节，步长为元素宽度的 1 到 4 倍。带步长访问只传输指定元素，保留间隙字节。稀疏掩码、不规则地址、强顺序、非默认描述符、特殊缓存策略、跨设备路由和越界访问走逐 lane 路径。越界合并请求在写入前失败，随后公共处理器按 lane 顺序重试以保留此前可见的部分写入和首个故障。多 worker 通过同一个内存服务同步，快速路径不持有全局内存裸指针。

CLI 的 `fast_stats` 中，`simd_instructions`、`jit_instructions`、`broadcast_instructions`、`coalesced_instructions` 均按动态 warp 指令计数。LLVM 拒绝提交并重跑时仅计入 SIMD。循环中的标量计数指令、统一比较和回跳只计入总动态指令数。浮点的 `fast_fp_ops`、`precise_fallback_ops`、`ignored_modifier_ops` 按 lane 计数。

## 构建与复测

以下命令从仓库根目录执行。没有 LLVM 时去掉 `SEMU_ENABLE_LLVM` 和 `LLVM_DIR` 两项，基准会省略 LLVM 组。

```bash
LLVM=/opt/LLVM-23.0.0git-Linux-X64
B=semu/build-rel
cmake -S semu -B "$B" -G Ninja -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_CXX_COMPILER="$LLVM/bin/clang++" -DCMAKE_C_COMPILER="$LLVM/bin/clang" \
    -DSEMU_ENABLE_LLVM=ON -DLLVM_DIR="$LLVM/lib/cmake/llvm"
cmake --build "$B" --target semu semu_test_simd semu_bench_simd
ctest --test-dir "$B" -R '^simd$' --output-on-failure
# 参数依次为 grid.x、block.x、worker 数、循环体长度和采样轮数
taskset -c 2 "$B/tests/semu_bench_simd" 8 128 1 512 21
```

已有 `triton_replay.py` 的离线样例可直接作为 `bench_simd.py` 的位置参数。生成样例需要 Triton，重放只需 Python 标准库。可选的 `--saxpy` 用 nvcc 编译固定的 `out[i] = 2*a[i]+b[i]`。`--loop` 和 `--unrolled` 编译同一内核，执行 255 次 `x = fma(x, -1, y)`。前者禁用循环展开，后者保留 nvcc 的默认策略。整个流程不运行 GPU 代码。

```bash
D=$(mktemp -d)
python3 semu/tools/triton_check.py --compile-only --keep "$D" --arch 120 \
    --case add509_0 --case affine --case integer --case fp16_fp32 --case fp32_fp16 \
    --case fp32_i32 --case i32_fp32
taskset -c 2 python3 semu/tests/bench_simd.py --build "$B" --samples 51 \
    --workers 1 --saxpy 120 "$D"/sm120/{add509_0,affine,integer,fp16_fp32,fp32_fp16,fp32_i32,i32_fp32}
taskset -c 2 python3 semu/tests/bench_simd.py --build "$B" --samples 21 \
    --workers 1 --loop 90 --loop 100 --loop 120 \
    --unrolled 90 --unrolled 100 --unrolled 120
# 对指定的逐元素样例复制输入和逐元素参考输出，保留末尾越界保护区
taskset -c 0-3 python3 semu/tests/bench_simd.py --build "$B" --samples 11 \
    --workers 4 --size 16381 --saxpy 120 "$D"/sm120/{add509_0,affine,integer}
```

基准先用保存的 `expected.bin`、输入和保护区验证 scalar，再逐次比较各后端的全部 GPR、谓词、uniform 寄存器、PC、退出状态、动态指令数、浮点统计和全局内存。适用于确定性的内核。每轮轮换运行顺序，前 3 轮作为预热。计时包括 `Interpreter::run_result` 构建执行计划、初始化 CTA、调度和执行，排除 cubin 加载、解码、输入复制和结果核对。各组使用 `--fast-fallback=none`。`first_ms` 包含该组首次执行的开销，LLVM 首次编译包括为相应批次创建 ORC 实例。`median_ms`、`p10_ms`、`p90_ms` 使用同一进程的后续样本。CLI 每次作为独立进程启动时不共享 JIT 缓存。

## 本地实测

Intel Core Ultra 9 285K，Linux x86-64，Clang/LLVM 23.0.0git，Release，固定 CPU 2，1 个 worker。下表是 SM120 离线 cubin 的一次测量，前四项为 509 元素。LLVM 首次列的单位为毫秒，其他时间均为微秒。加速比基线为相同提交、同等数值策略的 scalar。数据反映 CPU 模拟吞吐，不能换算为 GPU 周期。

| 内核 | scalar 中位 μs | SIMD 中位 μs | SIMD P10–P90 μs | LLVM 首次 ms | LLVM 热态中位 μs | SIMD 加速比 |
|---|---:|---:|---:|---:|---:|---:|
| Triton masked_add | 240.3 | 74.8 | 73.5–75.7 | 13.72 | 74.0 | 3.21× |
| Triton affine | 256.9 | 80.8 | 79.1–81.4 | 14.59 | 79.5 | 3.18× |
| Triton integer | 250.4 | 95.0 | 93.5–96.2 | 11.79 | 93.5 | 2.64× |
| nvcc SAXPY | 204.1 | 69.6 | 68.7–70.8 | 14.13 | 69.2 | 2.93× |
| Triton FP16 → FP32 | 152.7 | 94.1 | 93.1–95.7 | 18.88 | 93.1 | 1.62× |
| Triton FP32 → FP16 | 144.4 | 80.3 | 78.9–81.4 | 15.73 | 78.3 | 1.80× |

masked_add 的 352 条动态 warp 指令中有 128 条算术向量指令、96 条直接常量访问、48 条合并全局访存。上述两种转换内核将相邻两个元素分到同一 lane，跨 lane 地址带步长，合并全局访存计数为 0。

纯算术长链对向量后端更有利。上述 512 条 FFMA 合成基准每次执行 16,608 条 warp 指令，热态中位数分别为 scalar 6.44 ms、SIMD 0.225 ms、LLVM 0.155 ms，LLVM 首次为 15.66 ms。多线程收益取决于 CTA 数、调度和状态收集成本。短内核建议按实际 grid 和 worker 数重测。
