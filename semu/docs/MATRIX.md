# 矩阵指令的执行模型和验证范围

模拟器从目标 SM 的 SASS 编码选择指令变体。PTX 形状、机器指令和硬件精度是三项
不同的验证对象。同一条 PTX 指令可能编译成多条 SASS，还可能调用软件例程。
例如本次 CUDA 13.1 的 SM100 稀疏 FP8 用例经由函数调用、分组 SHFL 和半精度
HMMA.SP 执行。诊断差异时先用 `cuobjdump -sass kernel.cubin` 确认实际路径。

## 执行范围

`semu capability --full` 中的 `decode-only` 也包含尚未纳入稳定执行范围的实验变体。
本节记录具体可运行的组合。MXQMMA、部分 HMMA、QMMA 和 OMMA 编码仍带有
`experimental matrix form` 说明。

| 范围 | 实现和依据 | 仍需验证或未实现 |
| --- | --- | --- |
| MOVM、LDSM、STSM | [矩阵搬运](../src/interpreter/common/matrix.cpp) 实现 8×8 半字转置、字节转置、窄位解包、共享内存寻址和多寄存器搬运。共享内存访问受每个 warp 的上界约束，进入异步拷贝检查、竞争检查和调试记录。 | MOVM 和 LDSM 的窄位扩展排列在 GB202 上测得，SM90、SM100 沿用。未覆盖全部非规范地址和部分活跃 warp。 |
| HMMA、QMMA、OMMA | [warp 乘加](../src/interpreter/common/tensor.cpp) 按物理行、列和 K 从全 warp 取片段，收齐后写回，允许 D 与源重叠。支持 TF32、F16、BF16、混合 FP8、字节容器的 FP6/FP4、密装 FP4、整数索引的累加器、FP16/FP32 输出，以及稀疏和逐块缩放的对应变体。 | E6M9 按指数和尾数位宽建模。FP16 输出直接按最近偶数舍入，临界值已在 GB202 和 SM90 上抽查，SM100 沿用模型。OMMA 的 E0M3 与单 warp 的稀疏 REGOFFSET 返回不支持。 |
| IMMA、BMMA、DMMA | 有符号或无符号字节乘加、SAT、位积计数、双精度乘加。DMMA 分别处理 A、B、C 的绝对值和取负，按 K 顺序调用支持 `.RN/.RM/.RP/.RZ` 的 FP64 FMA。 | SM90 的 RN 消去样本符合按 K 递增的结果，内部流水与其他舍入方向仍待验证。二进制乘加按 AND+POPC 执行，其他 PTX 形式由编译器分解。 |
| MXQMMA、UTCMXQMMA | 按有符号字节乘积之和乘 2⁻¹²，叠加 E8M0 块缩放。数值单位来自 [GB202 的 0x40 探针](../../tests/asm_construct/test_tier_b_sm120.py)，负数和边界见下文。 | 对齐时的保护位数、非一致输入的内部归约和 B200 行为仍属推断。 |
| HGMMA、IGMMA、BGMMA、QGMMA、WARPGROUP、WARPGROUPSET | [Hopper 执行器](../src/interpreter/common/warpgroup.cpp) 让四个相邻 warp 在同一乘法 PC 会合。首个 warp 提供共享内存描述符，寄存器片段来自各 warp。支持 SS、RS、SR 的对应编码，分别记录 ARRIVE 和 DEPBAR 的计数。稀疏支持 TID 与选择器为 0 的 REGOFFSET。位置依据 [H100 行列探针](../../notes/sm90/instr/hgmma.md)。 | 四个 warp 到齐时计算数值。机制模式检查未等待的累加器读取，并能复现 [SR BGMMA 在短 ARRIVE 后读到部分旧 B](../../notes/sm90/data/bgmma_sr/README.md)。实际逐周期的读写端口时序仍未知。 |
| LDTM、STTM、UTCSHIFT、UTCCP | [TMEM](../src/interpreter/common/tmem.cpp) 按 CTA 懒分配 128×512 个 32 位单元。实现六种寄存器排列、16 位打包、共享内存到 TMEM 的复制与广播、FP4/FP6 解包。每组 32 行独立上移，末行保留。依据 [LDTM](../../notes/sm100/instr/ldtm.md) 和 [UTCSHIFT](../../notes/sm100/instr/utcshift.md) 探针。[未分配列](#sm100-独占分配和物理列边界)仍按物理边界检查。 | 机制模式检查每个访问的 32 位单元，不模拟 TMEM bank 争用、真实异步完成时刻或跨 SM 物理共享。 |
| UTCATOMSWS、UTCLDSWS、UTCSTSWS、UTCBAR | 每 32 列一个分配单元，支持 FIND_AND_SET、AND、OR、CAS 及失败后由机器码重试。UTCBAR 连接 mbarrier 到达、事务完成、多播和机制模式的 release 事件。 | [B200 上 UTCLDSWS](../../notes/sm100/instr/utcldsws.md) 在分配和 UTCSTSWS 后均读零。当前同样读零，UTCSTSWS 不改变可见分配位图。两个 CTA 的 FIND_AND_SET 使用共同空闲区间。2CTA 的 AND、OR 和 CAS 按 rank 顺序合并两个位图，寄存器对的顺序及硬件排队策略尚待实测。 |
| UTCHMMA、UTCIMMA、UTCQMMA、UTCOMMA | [UMMA 执行器](../src/interpreter/common/umma.cpp) 处理 [指令与内存描述符](../../notes/sm100/arch/tcgen05_descriptors.md)、TMEM 或共享内存 A、转置、稀疏索引、A/B 缩放、D 缩放、行禁写、权重驻留模式的列掩码和列偏移。2CTA 按相邻 cluster rank 配对，A 按行、B 按列拆分。 | 2CTA 的组合形式和跨 CTA 可见性未在 B200 全量测量。保留与丢弃操作数的规则仅覆盖下述证据，缺少逐周期寿命、冲突和停顿模型。 |

[PTX ISA 9.7.16.5.15 和 9.7.16.5.16](https://docs.nvidia.com/cuda/parallel-thread-execution/)
将 `ldmatrix` 和 `stmatrix` 的显式地址空间限定为当前 CTA 的共享内存。Triton 3.7.1
的双 CTA 张量描述符用例在 rank 1 把高字节保留到 LDSM 和 STSM，例如
`0x01000400`、`0x01000480`。执行器先验证 rank 属于本 CTA，再取本地偏移进行
边界、依赖和竞争检查。远端 rank 会在任何行写回前报告非法访存。

机制模式将 LDTM、STTM、UTCCP、UTCSHIFT 和 UMMA 的实际 TMEM 字地址
交给依赖检查器。UMMA 区分 A、缩放和稀疏元数据读取、C 累加、D 回写及 ASHIFT，
只报告实际参与的 C 和 D 行。使用驻留槽时跳过对应的 A 读取。双 CTA 操作以发射者
记录指令，逐个 CTA 检查各自的 TMEM。UTCBAR 等待前序操作后异步更新 mbarrier。
这一路径依赖时延模型，详见 [机制模式](MECHANISM.md)。

稀疏乘法读取显式提供的元数据。TF32 每对选一项，半字和字节每四项选两项，
密装 FP4 每四对选两对。元数据按位宽采用不同的 lane 和半字布局。
[下文](#hopper-稀疏元数据)列出了 Hopper 的两种布局、实测范围和仍缺少实证的辅助指令。

SM100 按发射 warp 区分 A 保留槽和四个 B 缓冲区。WS 丢弃一个缓冲区会保留
其余三个，穿插 AS 操作后清除同一 warp 的 B 缓冲区。实现将
`FENCE.VIEW.ASYNC.S` 或 `FENCE.VIEW.ASYNC.T` 视作清空 AS 保留槽的边界。
该近似来自 [AS 覆写实验](../../notes/sm100/arch/tcgen05_as_collector_retention.md)、
[WS 覆写实验](../../notes/sm100/arch/tcgen05_ws_collector_retention.md) 和
[两种模式交错](../../notes/sm100/arch/tcgen05_collector_crossmode.md)。
实验序列还包含完成等待和覆盖源数据，不能据此单独断言硬件上的 fence 会清空保留槽。

### SM90 功能对照

[H800 通道的整核对照](H800.md)包括 118 个单 warp PTX 用例和
24 个 WGMMA 流水线用例。与 NumPy 参考比较完整内存，输入采用能精确表示的整数。
共享操作数在 CTA 同步前通过 `fence.proxy.async.shared::cta` 向异步代理发布。
核对的是完成所有组后的结果，未对采样、覆盖或回写时刻做测量。

`operators/match-all` 和 `operators/match-groups` 还验证了单 warp 的
`movmatrix.sync.aligned.m8n8.trans.b16`。两组输入共 64 个源字，每字两个半字。
输出与主机按行列交换后重新打包的结果相同。未验证窄位扩展形式。

四种原生 DMMA 形状另用 4,288 个双精度结果检验顺序和融合。
[消去探针](../../notes/sm90/instr/dmma.md#sm90-cancellation-and-fusion-controls)
依次在 K 的各处抵消大累加器，保留下来的位与顺序执行 RN FMA 一致。

`half/rounding` 复用下文 [GB202 的 40 KiB 输入](#gb202-的-fp16-累加与输出)。
SM90 的精确和机制模式均与设备上的 4,096 个 FP16 结果逐位相同。
与 GB202 比较，FP16 K8 和 K16 各 1,024 个值均相同，E4M3 K32 有 168 个不同，
E5M2 K32 有 188 个不同。ptxas 12.9 在 SM90 上先用 F2FP 解开 FP8，再用
HMMA 分段累加、HADD2 加上 C。GB202 样本使用原生 QMMA。不同指令序列引入了
额外的舍入点，不能据此推断同一条 HMMA 的硬件舍入规则在两代间改变。

### Hopper 稀疏元数据

cuSPARSELt 0.8.1 的 Hopper 代码会用到 `HGMMA.SP.REGOFFSET`、
`IGMMA.SP.REGOFFSET` 和 `QGMMA.SP.REGOFFSET`。普通 PTX 的
`wgmma.mma_async.sp` 在本次使用的 nvcc 版本下都生成 `SP.TID`。
两者取相同的压缩 A 和未压缩 B，`Re` 中的元数据位置不同。
[H100 探针](../tests/h100_sparse_layout.py) 先编译并验证 TID 对照，
然后只改动六条 WGMMA 指令的 bit 74，保留选择器 `id=0`。

探针把压缩 A 填成连续的 `(1, 2)`，B 的每列只在一组四个位置写入
`(1, 4, 16, 64)`。该列点积唯一确定元数据选择的两个位置。
TF32 的 A 填 1，B 每组填 `(1, 4)`。128 个线程的元数据各有八个半字节，
总计 1024 个来源。对 2:4 稀疏用四个六进制数位编码来源，每位依次映射到
`0x4, 0x8, 0xc, 0x9, 0xd, 0xe` 六个合法组合。对 TF32 用十个二进制数位，
每位映射到 `0x4` 或 `0xe`。探针把每个点积打包成一个字节，输出顺序保留
线程号和累加寄存器号，因而可以直接反查每个选择来自哪个线程的哪个半字节。

对一个 warp 的局部行号 `r=0..15` 和压缩后的元素序号 `k`，
REGOFFSET 的测量结果如下，除法向下取整。

```text
packed = 32 / element_bits
word   = k / packed
lane   = 4 * (r % 8) + word % 4
field  = (2 * (word / 4) + r / 8) * packed + k % packed
shift  = field * (element_bits == 32 ? 4 : 2)
```

从该 lane 的 `Re` 取 `shift` 起的两位。半字和字节把它解释为每组四项内的
位置，TF32 由低两位的 0 和 2 区分每对中的第一项和第二项。
[执行器](../src/interpreter/common/warpgroup.cpp) 按压缩元素取值，
离线参考按未压缩分组和每个字节内的半字节位置生成结果。

实测使用 nvcc 13.1.115 的 10,488 字节 `sm_90a` cubin，在一张 Modal H100
上只启动一次，单 CTA、128 线程，共执行 30 条 warpgroup 乘法。
FP16、BF16 各 4 条 SS，TF32 10 条 RS，三种都用 N=8。
S8、E4M3、E5M2 各 4 条 SS，使用 N=16。输入 25,600 字节，输出 21,504 字节，
连同边界哨兵在内一次上传和一次下载各 47,424 字节。全部输出与上式一致，
脚本固定了实测输出的 SHA-256
`805f4297213f5572c9b6bb05d7d46dd50e253b2f2f6d95be2b9941489ff0546c`。
本次未测非零选择器、单 warp 的 REGOFFSET 或其他芯片。

以下命令只在 CPU 上回放。用 nvcc 13.1 和 13.4 各编译一次，
TID 与 REGOFFSET 的精确、性能和机制 trap 模式合计 12 次均通过，
每次 4,728 次 warp 发射。另对 [nvcc 的 10 个稀疏流水线用例](../tests/wgmma_cases.py)
保持原始稠密乘积对照，只把 TID 输入元数据重新排列为 REGOFFSET 并将选择器清零。
这部分覆盖 N=32 到 256、双转置、混合 FP8、FP16 输出和混合符号的整数饱和累加。
每种工具链各 30 次回放均通过。这些宽矩阵只做了离线验证。

```sh
python3 semu/tests/h100_sparse_layout.py --cli semu/build/cli/semu
```

仅在需要重新采样时显式指定 `--sparse`。下列命令会调用一次付费 H100，
使用上述规模，并把真机回读结果保存在新目录。

```sh
modal run semu/tests/h100_smoke.py::main --sparse --out /tmp/semu-h100-sparse --cli semu/build/cli/semu
```

#### SM90 的寄存器稀疏压缩

[H100 上的两个单 CTA 实验](../../notes/sm90/data/sparse_metadata/README.md)
把四条寄存器指令的结果直接送入稀疏矩阵乘法。两组都使用 TID 选择器 0，
通过两次 `SHFL.BFLY` 将四个 lane 产生的不同字段并入元数据寄存器。

- **FP16**。`GENMETADATA.MAXABS.F16.U2.1G` 选绝对值最大的两项，按原位置
  升序编码。`GATHER` 用这两个位置取值。另一条路径改用 `U8.SORTIDX`，
  按比较值排序，64 个 lane 有 23 个改变了顺序。`SPMETADATA` 和
  `SCATTER.SP` 分别将索引和数据恢复到前一条路径的顺序。
  `HMMA.SP.16832.F32` 消费恢复后的数据，256 个结果与稠密参考逐位相同。
- **INT8**。64 个 lane 覆盖八个位置的全部有序索引对。同组只有一个命中时按
  索引高位选压缩槽，重复命中时按低位选槽，数据保留第一个源。
  用 `RZ` 初始化空槽后，`SPMETADATA` 和 `SCATTER.SP` 的输出送入
  `IMMA.SP.16864.S8.S8`，256 个结果与稠密参考一致。对补零后的稠密数据
  做 `GENMETADATA.MAXABS` 有 56 个元数据字节不同。索引与对应数据必须配套使用。

CPU 可运行 `python3 semu/tests/sparse_metadata.py --cli semu/build-rel/cli/semu`。
两个矩阵核重复使用部分行和 K 片段，检验了压缩值与索引的配对。
其他布局和选择器仍以各自的专门用例为准。

#### 在库中核查稀疏编码

[静态扫描工具](../tools/audit_sparse.py) 调用本地 `cuobjdump` 分批提取 cubin，
遍历非空 `.text`，用目标架构的 `semu capability` 和 `semu_probe` 筛选并解码，
不执行库中的指令。把 `CUSPARSELT_LIB` 设为本地 `libcusparseLt.so.0` 的文件路径。

```sh
cmake --build semu/build --target semu semu_probe
python3 semu/tools/audit_sparse.py "$CUSPARSELT_LIB" --cli semu/build/cli/semu --probe semu/build/cli/semu_probe
```

本轮对 `nvidia-cusparselt-cu13` 0.8.1 使用 CUDA 13.1 的工具。静态计数包含重复指令和
填充槽，不代表运行频率。SM100 行的大量镜像只包含元数据，UMMA 的运行时指令
描述符也不能仅凭 opcode 判断是否稀疏。

| 架构 | cubin | 非空代码段 | 16 字节槽 | 显式 SP.TID | 显式 SP.REGOFFSET |
| --- | ---: | ---: | ---: | --- | --- |
| SM90 | 116 | 5,410 | 21,211,416 | HMMA 45,312，IMMA 9,600 | HGMMA 10,752，IGMMA 6,304，QGMMA 19,184 |
| SM100 | 560 | 37 | 21,856 | 未观察到 | 未观察到 |
| SM120 | 146 | 807 | 1,342,280 | HMMA 6,912，IMMA 5,760，QMMA 17,920 | 未观察到 |

36,240 条 REGOFFSET 的选择器全为 0。其中 HGMMA 有 10,432 条 SS 和 320 条 RS。
本轮未观察到寄存器指令 [SCATTER](../../notes/sm90/instr/scatter.md)、
[GATHER](../../notes/sm90/instr/gather.md)、
[BITEXTRACT](../../notes/sm90/instr/bitextract.md)、
[GENMETADATA](../../notes/sm90/instr/genmetadata.md) 或
[SPMETADATA](../../notes/sm90/instr/spmetadata.md)。其中 BITEXTRACT 在 SM90
仍只解码。另四条的执行语义来自[手工汇编的寄存器探针](../../notes/sm90/data/register_permute/README.md)
和[端到端压缩实验](#sm90-的寄存器稀疏压缩)。SM100 上的同名形式仍限于解码。
TMA 的 [GATHER4 和 SCATTER4](ASYNC.md) 走独立的张量访存路径。
这个统计只描述所选库和版本，其他库、JIT 代码或编译选项仍可能使用不同编码。

另用 CUDA 13.4 的 `cuobjdump` 扫描了本地 CUDA 13.1 和 13.4 的 cuBLAS、
cuBLASLt、cuSPARSE、cuSOLVER 及 cuFFT。Python 包还提供了
`nvidia-cublas` 13.1.1.3、`nvidia-cusparse` 12.6.3.3、
`nvidia-cudnn-cu13` 9.20.0.48 的预编译引擎和上表的 cuSPARSELt。
CUDA 13.1 的 cuFFT 没列出这三个目标的 ELF，工具在标准错误中单独记录。
下表按文件累计，未对跨版本重复代码去重。

| 架构 | cubin | 非空代码段 | 16 字节槽 |
| --- | ---: | ---: | ---: |
| SM90 | 6,885 | 81,541 | 130,296,896 |
| SM100 | 6,229 | 61,404 | 65,599,960 |
| SM120 | 7,042 | 68,313 | 78,955,512 |

20,156 个镜像中的显式 SP 数量与单独扫描 cuSPARSELt 一致。没有单 warp
REGOFFSET 或上述寄存器辅助指令。复现时将 `NVIDIA_LIBS` 设为包含
`cu13`、`cudnn` 和 `cusparselt` 的 Python 包目录。
`--batch-size` 默认每次提取 16 个镜像，临时空间充裕时可以提高。

```bash
python3 semu/tools/audit_sparse.py --cuobjdump /usr/local/cuda-13.4/bin/cuobjdump --batch-size 144 \
  /usr/local/cuda-{13.1,13.4}/targets/x86_64-linux/lib/lib{cublas,cublasLt,cusparse,cusolver,cufft}.so \
  "$NVIDIA_LIBS"/cu13/lib/lib{cublas,cublasLt,cusparse}.so.[0-9]* \
  "$NVIDIA_LIBS"/cudnn/lib/libcudnn_engines_precompiled.so.9 \
  "$NVIDIA_LIBS"/cusparselt/lib/libcusparseLt.so.0
```

在 PyTorch 2.13.0 的 `libtorch_cuda.so` 上另用
[整库扫描](../tools/audit_compute.py) 统计 `hmma_sparse_` 类。
SM90、SM100、SM120 各有 5,120 条。三者首个样本都来自 CUTLASS 的
`SparseGemmWithEpilogueVisitor`，解码为 `HMMA.SP.16816.F32.TF32`，
`spformat=0`、`id=0`、元数据 R2，C 和 D 都从 R4 开始。
[单元测试](../tests/test_matrix.cpp) 保留三条原始机器码，以逐列隔离的
B 验证 A 的每对 TF32 取其一，并覆盖累加器原位回写。
[PTX 测试](../tests/ptx_matrix.py) 对相同默认布局生成随机稀疏矩阵。
这些是静态类计数和 CPU 指令回放，未在硬件上执行这批库内核。

```sh
python3 semu/tools/audit_compute.py --probe semu/build/cli/semu_probe --batch-size 96 \
  --cuobjdump /usr/local/cuda-13.4/bin/cuobjdump --json "$TORCH_LIB/libtorch_cuda.so" > torch-isa.json
python3 semu/tests/ptx_matrix.py --cli semu/build/cli/semu --filter 'sp.*k16.*tf32' \
  --mode precise --mode fast --mode mechanism
```

### SM100 转置与共享内存布局

[PTX ISA 9.5 的表 62 和 67](https://docs.nvidia.com/cuda/parallel-thread-execution/)
规定 TF32 转置仅可使用 128 B swizzle 和 32 B 粒度。一个 512 B 单元包含四个 K 行，
每行横跨 32 个 M 或 N 元素，同一行内的四个 32 B 分组按 K 的低两位异或重排。
[CUTLASS 的 Layout_MN_SW128_32B_Atom](https://github.com/NVIDIA/cutlass/blob/main/include/cute/atom/mma_traits_sm100.hpp)
也将 K 维分成每四行一组。普通 16 B 粒度的布局每八行换一次步长。

[离线测试](../tests/tcgen05_cases.py) 先排齐所有 M 或 N 单元，再放下一组 K 行，
使两个方向的步长不同。按八行步进的旧实现从第二个 K 单元开始读错，
TF32 的稠密和稀疏回放在三种模式都出现差异。改为四行后六项均逐字节通过。
在 [B200 采集](../../notes/sm100/data/b200/README.md)中，单 CTA 和双 CTA 的
TF32 稠密、稀疏及 A/B 同时转置样本均与独立构造的布局逐字节相符。
SM100 的缩放 A 只验证 32 行布局。PTX ISA 9.5 表 52、53 下的目标限制
将 128 行布局的描述符位 26 限定于 sm_107f 及同族更高架构。

### SM100 双 CTA 的缩放因子

B200 上最初不匹配的六个矩阵用例都是双 CTA 的 MXFP8。旧测试将每份 B 缩放
因子跟随 B 数据按 N 对半拆分。旧执行器也按数据的归属取缩放，所以离线对照
未能发现这个问题。用单位乘数固定未缩放输出为 32，再逐项改变缩放字的
E8M0 指数，可以从 D 直接读出选中的 CTA、分区、lane、列和字节。

对从第 0 行开始的 32 行布局，以 D 的物理行 `r` 选择分区 `p = r / 32`。
SFA 和 SFB 都取自写 D 的 CTA。若 `i` 是该 CTA 的逻辑行号，`j` 是当前
分区内从 0 开始的 D 列号，两个字的 TMEM 坐标如下，除法均向下取整。

| 因子 | 行 | 列 |
|---|---|---|
| SFA | `32*p + i%32` | `baseA + i/32` |
| SFB | `32*p + j%32` | `baseB + j/32` |

描述符选择字内的起始字节。M128 稠密双 CTA 的 D 每行宽 N/2，分区 0、1
存前半列，2、3 存后半列。M256 稠密和稀疏样本中每行宽 N，四个分区都需要
完整的 SFB。B 数据仍按列分给两个 CTA。机制模式检查各分区实际使用的缩放字。

[回归测试](../tests/b200_scales.py)逐项核对 6 个原始输入、42 个定位实验和
33 个复验的初始及结果内存摘要。原始输入先核对紧凑缓冲区，再展开相同的
TMEM 内容供新内核读取。复验包括修正后的六组输入以及 N 为 96、128、256
的独立预测。三个模式共 243 次回放。未验证非零起始行或其他格式的所有组合。

```bash
python3 semu/tests/b200_scales.py --cli semu/build-rel/cli/semu \
    --mode precise --mode mechanism --mode fast
```

### SM100 TMEM 复制与半精度回写

`UTCCP.4dp256bit` 复制四行，每行八个 32 位字。以行 `r` 为起点时，四个目标为
`r`、`r+32`、`r+64` 和 `r+96`。例如用 `r=31` 补回移位后各分区的末行。
`warpx2::02_13` 将 64 行重复两遍，`warpx2::01_23` 先将前 32 行重复两遍，
再将后 32 行重复两遍。布局依据 [CUTLASS 复制描述](https://github.com/NVIDIA/cutlass/blob/main/include/cute/atom/copy_traits_sm100.hpp)
和 [TVM 的 tcgen05.cp 布局表](https://tvm.apache.org/docs/tirx/tile_ops/tcgen05_cp.html)。
B200 的 `copy_views` 和 `copy_views_pair` 逐字节复现了这些布局。
带填充的 FP6 和 FP4 在这里仅验证搬运与解包。

[CUDA 用例](../tests/tcgen05_kinds.cu) 的 `copy_views` 和 `copy_views_pair`
各自执行 18 种 [tcgen05.cp](https://docs.nvidia.com/cuda/parallel-thread-execution/#tcgen05-instructions-tcgen05-cp)。
六种形状与广播方式分别对原始位、带填充的 FP6 和 FP4 执行复制。
按 [PTX 解压布局](https://docs.nvidia.com/cuda/parallel-thread-execution/#tcgen05-data-movement-instructions)
图 198，UTCCP 把 4 位浮点格式解包到目标字节的第 5 至 2 位。

双 CTA 版本为两个 rank 生成不同的随机共享内存内容，只由 rank 0 发射 UTCCP 和
UTCSHIFT。第一次 UTCBAR 后双方都要通过 mbarrier 等待，完成集群会合后才会复用
屏障。发射 warp 连续执行移位和四行补写，双方等第二阶段完成后各自读回 128×72
个 32 位字。CUDA 13.1 和 13.4 均编出了全部 36 种 UTCCP，三模式及机制模式的
三种 hazard 策略均通过 CPU 对照。

`half_accumulate` 用 STTM 将半精度 C 拆分到 16 列，取自 TMEM
的 A 参与 `D = C/8 - A×B`，禁写行保留 C。LDTM 将 16 列重新打包到八个字。

同一组 [CUDA 用例](../tests/tcgen05_kinds.cu) 还按
[PTX 描述符](https://docs.nvidia.com/cuda/parallel-thread-execution/#tcgen05-instruction-descriptor)
选择 FP16 输出，覆盖 F16×F16、E4M3×E5M2、E2M3×E3M2。
`--all-pairs --all-ws --filter _d16_` 分别包含普通乘加 24 项和稀疏权重驻留乘加 36 项。
读回时每次 LDTM 使用 `pack::16b`，只核对 TMEM 每列的低 16 位。

F16×F16 向量把压缩 A 中每四个元素的首个值乘以 257。输入均可用 FP16 精确表示，
整数点积在 FP32 内也精确。稀疏权重驻留测试先把点积写为 FP16，再将 A 取负，
按列掩码累加同一批乘积。这样可以直接观察第一次写回的舍入误差。
在 12 个 F16×F16 用例中，43,008 个启用第二次乘加的元素有 8,036 个非零残差。
[NumPy 参考](../tests/tcgen05_cases.py)逐次转为 FP16，未启用的列仍保留第一次结果。
B200 对照了其中 20 个 `_d16_` 配置，包括 F16×F16 和 E4M3×E5M2 的
单 CTA、双 CTA 及单 CTA 稀疏权重驻留样本。它们都匹配该舍入模型。
E2M3×E3M2 的算术仅做离线验证。

[TMEM 交叉布局测试](../tests/tmem_transfers.py) 覆盖 5 种 PTX 形状、全部合法
寄存器长度及有无 16 位打包，共 74 项。先用 `32x32b.x1` 写入带行列标签的数据，
按被测布局读出，再用另一套寄存器标签反向写入，最后通过 `32x32b.x1` 读取整块。
两次结果分别与独立 NumPy 排列比较，避免互逆的排列错误互相抵消。
`unpack::16b` 后只校验每列的低半字。行列依据见
[B200 交叉布局测量](../../notes/sm100/instr/ldtm.md)。

[STTM 单段测量](../../notes/sm100/instr/sttm.md) 还记录了单独连续发射
`16dp32bit_t16_t31.x64.EXPAND16BIT`、`x128` 时的 CUDA 719 错误。
此测试使用 ptxas 将 `16x32bx2` 编译成两个半段，第二段有单独的列偏移。
单段报错的必要条件仍未知，当前不将这项故障推广到所有成对形式。

### SM100 稀疏权重驻留乘加

[稀疏 WS 测试](../tests/tcgen05_kinds.cu) 用
[PTX 的 `tcgen05.mma.ws.sp`](https://docs.nvidia.com/cuda/parallel-thread-execution/#tcgen05-mma-instructions-mma-ws-sp)
连续执行两次乘加。第一次从共享内存填充 B 缓冲区 2，第二次复用并释放它。
A 取自共享内存或 TMEM。两次都从 TMEM 取稀疏元数据 E。第一次覆盖 D，第二次
累加到 D，按列掩码每四列启用两列。M 为 128、64、32 时，输出依次分为
1、2、4 个分区，每个分区的掩码起点不同。

`--all-ws` 包含 120 个稀疏组合。N 取 64 或 128，七种输入对分别为同格式的
F16、BF16、TF32，以及 U8×S8、E4M3×E5M2、E2M3×E3M2、E2M1×E4M3。
其中 84 项采用 FP32 或 INT32 输出，另 36 项选择上文的三种 FP16 输出组合。
默认抽取 20 项。K 在 TF32 下为 16，半字格式为 32，字节格式为 64。
[NumPy 对照](../tests/tcgen05_cases.py) 先展开 A 再计算普通矩阵乘法，
对启用的列执行第二次加法或减法。每次 LDTM 读取八个字，对应八列或十六列。
M 小于 128 时，各分区使用相同的 E，每 16 行重复一次。现有
[元数据布局图](https://docs.nvidia.com/cuda/parallel-thread-execution/#tcgen05-sparse-matrices-sparsity-selector)
不足以区分这一情况下各分区的独立物理副本。模拟器取第一份 E，
未校准消费其余副本的时序。

CUDA 13.1 和 13.4 分别离线编译，这 120 个组合在三种运行模式下均与对照一致。
CUDA 13.1 的机器码还在机制模式下分别以 `report`、`stale`、`trap`
回放，每种策略共 154,248 次发射，均未报 hazard 或 race。B200 抽测其中 16 个
`_ws_sp_` 组合，完整内存映像均与离线对照相同。

```sh
python3 semu/tests/nvcc_matrix.py --cli semu/build/cli/semu --all-ws \
  --arch 100 --filter '_ws_sp_' --mode precise --mode fast --mode mechanism
```

### SM100 双 CTA 路径

[两个 CTA 的 CUDA 探针](../tests/tcgen05_pair.cu) 覆盖两次分配及反序释放、
两个 CTA 分别从各自共享内存执行 UTCCP、256×16×16 的 UTCHMMA、
向两个 CTA 多播的 UTCBAR。每个 CTA 写入独立输出区，避免结果相同的覆盖掩盖错误。
模拟器在更新任何一侧 TMEM 之前检查两个来源，使用每个 warp 的共享内存上界。
[矩阵测试](../tests/test_matrix.cpp) 还检查只对一侧缩短共享内存时没有部分写入。

两侧的共享内存读都由发射 UTCCP 或 UMMA 的 warp 排序。读取对端时，竞争检测使用
发起方的时钟和对端的共享内存地址域。对端同号 warp 的执行进度不代表发起方看到了哪些写入。
[双 CTA 顺序测试](../tests/matrix_peer_order.py) 只改变读入前的集群到达语义。
release 到达时两个算例都没有竞争，relaxed 到达时分别报告对端 4096 和 4352 字节的冲突。
测试同时比较完整输出，包含两个 CTA 的结果。

Triton 3.7.1 的 Gluon 多播测试还会把 TMEM 分配地址放在之后供 TMA 写入的临时区。
在 16 CTA 的两个布局中，原始 PTX 使用 `fence.mbarrier_init.release.cluster` 和
`barrier.cluster.arrive.relaxed`，每组仍报告 3072 条 STS/LDS 与 UTMALDG 的冲突。
[受限栅栏](https://docs.nvidia.com/cuda/parallel-thread-execution/index.html#parallel-synchronization-and-communication-instructions-membar)
只发布 mbarrier 初始化操作。
将同一 PTX 的[集群到达](https://docs.nvidia.com/cuda/parallel-thread-execution/index.html#parallel-synchronization-and-communication-instructions-barrier-cluster)
改成 release 后，两组的报告都清零且输出逐字节一致。这是离线模型对偏序的判断，
未测量实机发生错误的概率。

[PTX TMEM 布局 F 和 C](https://docs.nvidia.com/cuda/parallel-thread-execution/#tcgen05-data-path-layout-organization)
只使用每个 32 行分区中的 16 行。单 CTA 的 M=64 测试令 D 和稀疏元数据 E
从第 16 行起，双 CTA 的 M=128 稀疏测试从第 0 行起。两组都让全 warp
执行 LDTM，只有对应的一半线程写入全局内存。离线测试还核对另一半输出缓冲区
的哨兵字节，避免错误的线程掩码或行映射被相同的结果掩盖。

[混合类型探针](../tests/tcgen05_kinds.cu) 将 A 按行、B 按列分给两个 CTA。
偶数 rank 发射一条双 CTA 乘加并多播完成消息。两侧分别读取自己的 TMEM，
再由 [NumPy 参考](../tests/tcgen05_cases.py) 检查所有输出以及未写入的全局缓冲区。
根据 [PTX ISA 的双 CTA 布局](https://docs.nvidia.com/cuda/parallel-thread-execution/)，
256×64 输出每侧占 128 行。128×64 稠密乘法的每侧再按 N 对半分开，
各占 64 个物理行。128×64 稀疏乘法在每个 32 行分区只占低 16 行，
对应的稀疏元数据也按同样的行位置填充。SM100 的缩放稀疏乘法在双 CTA 下要求 M=256。

四个 warp 分别写入自己的缩放分区。B200 的[双 CTA 缩放对照](#sm100-双-cta-的缩放因子)
表明各分区能选用不同数值。机制模式对起始行 0 的布局检查全部四份数据与在途写入的依赖。

CUDA 13.1 的 `AT_ENTRY_FRAGMENT_TMEM_CTA2_V2` 对应入口片段编号 7。
[入口状态](../src/interpreter/common/cta.cpp) 为共享内存偏移 `0x48` 的
单到达 mbarrier 设置偶数 rank 初相位 1、奇数 rank 初相位 0。这个约定由
[分配器探针](../../tests/utcatomsws_test.cu) 的编译结果推断。偶数 rank
通过首次 PHASECHK、申请相邻两块位图的共同空闲列，再向奇数 rank 登记 4 字节
事务并通过 STAS 发布索引。奇数 rank 等待完成后向偶数 rank 确认，两侧各自
切换 `0x50` 的期望相位。释放时每个 CTA 单独执行 AND。该模型验证了生成的
CUDA 代码可重复使用这套协议，入口字的真实编码尚无硬件读回。

### SM100 独占分配和物理列边界

[已有的 B200 记录](../../notes/sm100/arch/tcgen05_alloc_exclusive.md)表明
TMEM 分配位图不控制 LDTM、STTM 的访问权限。裸 STTM 可写第 0、300、511 列，
第 512 列和 0xffff 列报 CUDA 700。模拟器检查整个片段是否落在 512 列内。
初始值按零处理，真机只验证过第 0 列的首次读取。

CUDA 13.4 的 `tcgen05.alloc.exclusive` 生成不带 ALIGN 的
`UTCATOMSWS.FIND_AND_SET`。请求寄存器和返回索引都以 32 列为单位，
UP 谓词表示是否成功。模拟器按索引递增寻找连续空闲区，2CTA 取两侧共同的空闲区。
[单元测试](../tests/test_matrix.cpp)直接发射编译器生成的机器码，检查
3、3、1、3 个单位的请求依次获得索引 0、3、6、7，及两次请求 16 个单位时
第二次返回失败。任意碎片下的分配顺序和双 CTA 结果仍属模型推断。

以 CUDA 13.4.59 编译[分配探针](../../tests/tcgen05_alloc_exclusive.cu)，
`alloc_excl96_twice` 的实际列数立即数为 0x200。第一次分配占满 512 列，
第二次在 SASS 重试循环中耗尽离线测试的 2000 条指令预算。
在临时 cubin 中将分配与释放的列数立即数一并改为 0x60，返回列号 0 和 96。
该对照与 B200 上已有的单 CTA 结果一致。模拟器按原始机器码执行，
不会根据 PTX 源文件或函数名修正请求。

## 数值模型

[定点引擎](../src/tensor/tensor.cpp) 沿用 [FDA 参考](../../tools/hmma_model.py)。
正确性及机制模式先求乘积、按公共指数对齐，保留 25 位小数。整数和输出为 FP32 时
向零截断，输出为 FP16 时直接按最近偶数舍入。密装 FP4 的 GDFS 每 16 项求和，
使用 35 位小数。UE4M3 以整数尾数及
指数对参与缩放，避免先舍入各组再相加。精度证据包括
[原有真机向量](../tests/test_tensor.cpp) 和 [Hopper FDA 实验](../../notes/sm90/arch/hmma_fda_model.md)。
混合格式、TF32、UE4M3 和其他新增组合沿用相应模型，尚无覆盖全部边界的真机逐位结论。

### FP16 和 BF16 稠密 HMMA 的向量实现

[稠密 `HMMA.16816.F32`](../src/interpreter/common/matrix_fast_hmma.cpp) 支持 FP16 或 BF16 输入，
在支持 AVX2 的 x86 主机上按八列同时计算。先读完 A、B、C 再回写 D，
允许目的寄存器覆盖任一输入。稀疏、其他形状以及跨越 RZ 的寄存器组走通用实现。

正确性和机制模式使用整数向量求公共指数、尾数积及对齐后的和。
16 个乘积对齐后，绝对值之和的上界可放进带符号 32 位。下表数值由编译时断言检查。

| 输入 | 最大整数尾数 | 16 项绝对值之和的上界 |
| --- | ---: | ---: |
| BF16 | 255 | `16 × 255² × 2^(25−14) = 2,130,739,200` |
| FP16 | 2,047 | `16 × 2047² × 2^(25−20) = 2,145,387,008` |

C 的最大贡献另有 `2^26−4`，最后一步先扩成 64 位再相加。
各项先对绝对值移位再加符号，和
[标量 FDA](../src/tensor/tensor.cpp) 共用
[向零截断及次正规数处理](../src/tensor/fda.hpp)。零乘积也参与求最大指数，
零 C 不参与。NaN 和无穷输入交给标量 FDA。两种模式均不增加性能模式的计数。

性能模式仍按 K 模 8 分组，以宿主 FP32 分别乘、加，不改变归约顺序。
指定 `--fast-fallback=exceptional` 后，先筛出超范围 A 所在行、B 所在列及
C 或 D 异常的单元。只对并集中的输出使用整数 FDA。遇到非有限输入时整条
指令转交通用实现，由它逐项决定回退。FP16 的零和正规数用整数移位转为宿主 FP32，
保留零的符号。未开启异常检查时，FP16 次正规或非有限输入使用通用路径的半精度转换。
C++ 单测可以把
`RunOptions::fast_backend` 设成 `FastBackend::kScalar` 复查任一种模式。
CLI 仅在性能模式使用 `--fast-backend=scalar`。用
`-DSEMU_ENABLE_X86_SIMD=OFF` 构建会同时关闭这里和通用矩阵路径的专用 x86 内核。

[矩阵单测](../tests/test_matrix.cpp) 以三种模式对比完整寄存器文件、回退计数、
下溢、整数和跨 32 位边界、非有限数及输入输出重叠。正确性模式遍历每种格式
全部 65,536 种 A 元素编码。另在 Core Ultra 9 285K、Clang 23 Release 上
做了随机复核。表中列出向量结果与相应 CPU 标量结果逐位一致的输出数。

| 输入 | 正确性模式 | 性能模式 | 其中采用精确回退 |
| --- | ---: | ---: | ---: |
| BF16 | 6,273,152 | 1,506,560 | 1,079,293 |
| FP16 | 6,273,152 | 1,505,536 | 1,126,252 |

FP16 的性能样本取自 [Triton 形状扫描](../tests/triton_matrix.py) 的 SM120
十种 `dense_fp16_*`，固定 CPU 20，1 个工作线程，每个内核取 13 次的中位数。
开启异常检查后，相比原 SIMD 实现，完整内核吞吐提高到 2.12 至 3.46 倍。
在 [基准](../tests/bench_simd.cpp) 的本地副本中将 `fx::options` 返回值的
`mode` 设为 `ExecutionMode::kPrecise`，仅保留标量和 SIMD 组。
正确性模式的向量吞吐为同版本标量的 3.16 至 5.58 倍。

BF16 的性能样本来自 Triton SM100 `batched_mxfp_matmul`，保留原始参数和缓冲区，
将 grid 缩到 2 个 CTA，每个 CTA 128 个线程。3,354,176 次 warp 发射中有
131,072 次上述 HMMA。固定 CPU 20 和 1 个工作线程，在同一组其他对象上
替换 HMMA 实现，改动前后分别测 2、3 次。开启异常检查后，完整内核的 SIMD
中位耗时由 1,434 ms 降到 521 ms，LLVM 由 1,417 ms 降到 525 ms。
两组运行的标量中位耗时分别为 4,284 ms 和 4,288 ms。所有寄存器快照、
全局缓冲区和各 PC 的发射次数都一致。主机负载和代码版本会影响耗时。
以下命令可在保存有 `launch.json`、`kernel.cubin`、`initial.bin` 和
性能标量结果 `expected.bin` 的回放目录上复测。

```sh
cmake --build semu/build --target semu semu_test_matrix semu_bench_simd
ctest --test-dir semu/build -R '^(matrix|tensor_differential)$' --output-on-failure
taskset -c 20 python3 semu/tests/bench_simd.py --build semu/build \
  --checked --workers 1 --samples 3 "$case"
```

### 性能模式与 H100 对照

[矩阵性能路径](../src/interpreter/common/matrix_fast.cpp) 只在 `--fast` 启用。
F16、BF16、TF32、FP8、FP6 和 FP4 乘加把 B 展开成同一 K 的
列连续排列，A 每行转换一次。先对 K 下标模 8 相同的乘积求和，再按序合并八组。
稀疏 A 按元数据选择 B 中的 K。
标量后端逐列执行，SIMD 和 LLVM 后端共用该内核，支持 AVX2 的 x86 处理器一次算八列。
AVX2 路径中 K 为 16、32 的内层循环使用编译期常量，保留相同的归约顺序。
未转置、无需填充的完整 16 字节共享行可一次性展开到逻辑输入矩阵，
仍对每行进行共享窗口、机制 hazard 和观察事件处理。
寄存器中的 4、8、16、32 位元素通过位偏移定位，稠密布局直接按 K 取数。
标准 HMMA.16816 的 FP16 和 BF16 直接从解码字段读取寄存器及 C 的统一谓词，
索引寄存器和稀疏变体继续按各自形态取操作数。
转换或累加的中间值经过宿主 FP32 舍入，严重相消时也可能与 FDA 不同。
六种字节格式共用 [F2FP 转换规则](../src/interpreter/common/packed_float.hpp) 建表。
[单元测试](../tests/test_matrix.cpp) 按输入格式的次正规、NaN 和无穷编码检查回退，
并逐项验证 6×256 个原始字节的乘积与定点模型一致。

带块缩放的乘法分别求出每组 16 或 32 项的乘积和。MXFP8 的 1X、MXFP4 的
2X 和 4X 使用 E8M0 时，先相加 A、B 的无偏指数，再缩放该组结果。这样可以
处理一侧指数 127、另一侧 −127 的输入。NVFP4 的 4X 使用 UE4M3 时，先将两个
缩放系数解码为 FP32 后相乘。稀疏选择器先从 B 中取出参与本组计算的元素。
FP4 的各组先分别缩放，再按 FP32 顺序相加，相消时与 GDFS 的定点累加可能不同。

`--fast-fallback=exceptional` 是 C++ 库默认策略。遇到 NaN、无穷、次正规输入或结果、
半精度输出低于最小正规数或位于两个半精度数的正中间时，对受影响的输出调用正确性路径。BF16 和 TF32 非零操作数的
无偏指数若超出 −63 到 60，也保守回退，以避免宿主乘积下溢或归约上溢。
缩放向量含特殊编码、UE4M3 次正规数或 E8M0 合并指数在 −94 到 90 之外时也会回退。
DMMA 使用宿主双精度 FMA，按每项乘加判断特殊值。定向舍入在 `exceptional` 和
`modifiers` 策略下交给正确性路径。CLI 的 `--fast` 默认使用 `--fast-fallback=none`，
跳过特殊值检查，允许忽略 DMMA 定向舍入。

[整数性能路径](../src/interpreter/common/matrix_fast_integer.cpp) 先计算字节点积，
再与正确性路径共用[饱和、回绕和定点缩放规则](../src/tensor/matrix_integer.hpp)。
AVX2 下用两个带符号的 16 位字段容纳任意 S8 或 U8 配对，通过 VPMADDWD
同时处理八列。稀疏 A 遵循当前行的元数据，逐对选取 B。支持 AVX-VNNI 的处理器
对至少 32 列的稠密字节输入可使用 VPDPBUSD，把有符号 A 平移 128 或将无符号 B
平移 −128，再按行和列减去偏移造成的额外项。BMMA、BGMMA 的 AND+POPC 用半字节
查表后按字节累计，每个字节计数至多 64。缺少 AVX2 时使用可移植循环。
这些路径执行精确整数运算，不增加近似浮点计数。

SM100 的 TMEM 输出在同一物理行内连续。[UMMA](../src/interpreter/common/umma.cpp)
可以一次写回当前分区的一行，保留 D 行禁写、2CTA 和 WS 的物理位置映射。
只在 SIMD 或 LLVM 性能后端已完成向量归约且无需逐元素处理时采用此路径。
FP16 输出、D 缩放、S2_6 定点缩放、需要饱和的整数累加和 `exceptional` 策略下的浮点运算
仍逐项处理。未启用累加时不读原 D。

本轮在 Core Ultra 9 285K 上固定 CPU 6，Clang 23 Release 编译。仅将
`umma.cpp` 替换为整行写回前的实现，其余对象相同。使用
[基准脚本](../tests/bench_simd.py) 的 `--summary --workers 1 --samples 19`，
两个版本各测三轮，取每轮中位数的中位数。表中是完整内核在 SIMD 后端的时间，
包括指令解释、搬运和矩阵运算。LLVM 后端同组吞吐为原来的 1.19 至 1.51 倍。
这些单核样本受主机负载影响，不代表多核吞吐或硬件时延。

| SM100 布局用例 | 逐元素写回，ms | 整行写回，ms |
| --- | ---: | ---: |
| `dense_bf16_128x128x64x4_10` | 1.0370 | 0.7626 |
| `dense_fp32_128x128x64x4_11` | 1.6273 | 1.0714 |
| `dense_fp8e4nv_128x128x64x4_00` | 0.8364 | 0.7019 |
| `dense_bf16_128x256x32x8_11` | 1.4825 | 1.2047 |
| `dense_fp16_256x128x64x8_11` | 2.0605 | 1.5096 |

[warp MMA 和 WGMMA 的寄存器写回](../src/interpreter/common/matrix_fast.hpp)
使用同一向量结果。每处理一个 16×8 子块的一行，就从四个 lane 各收集相邻两个
C 寄存器。整行计算完毕后按相同映射分发到临时寄存器，在所有输入读完后再提交 D。
因此 C 和 D 允许重叠。寄存器路径沿用上述整行写回的回退条件。

按相同方法对 SM90 和 SM120 各复测七个用例，选取上表的五组布局和
`dense_fp16_128x128x64x4_01`、`dense_i8_128x128x64x4_01`。SM90 的
SIMD 整个内核吞吐为原来的 1.13 至 1.51 倍，SM120 为 1.04 至 1.16 倍。
其中 `dense_fp32_128x128x64x4_11` 在 SM90 从 1.4512 ms 降至 0.9640 ms，
在 SM120 从 3.6357 ms 降至 3.1475 ms。该组性能测量关闭浮点异常回退。

带块缩放的 FP32 输出同样按行处理。SM100 的两个 CTA 分别提供 B 的一部分列，
读入时按逻辑顺序拼接两段缩放系数。SM120 每行的八个系数取自 warp 片段。
各个 K 分组仍按顺序累加。E8M0 合并指数超出 −126 到 127 或缩放结果非有限时，
整行保留原始 C，交给标量性能路径逐项计算，以避免改变 NaN 符号和载荷。

在上述相同环境与测量方法下，对 `mx_fp4`、`mx_fp8e4nv` 和 `mx_fp8e5` 的
`128x128x128x4`、`128x256x128x8` 六种组合只替换写回相关对象，
用三个后端相互核对结果。SM100 整个内核的 SIMD 吞吐为逐项写回版本的
1.37 至 1.68 倍，LLVM 为 1.36 至 1.67 倍。SM120 两个后端都为 1.09 至
1.18 倍。SM100 的 `mx_fp8e5_128x256x128x8` 在 SIMD 上由 2.2443 ms
降至 1.3386 ms。对照的 `dense_fp16_64x128x32x4_01` 和
`dense_i8_128x128x64x4_01` 在两个架构的 SIMD 时间变化均小于 1%。

[H100 采样归档](../tests/data/h100_random.npz) 包含如下三组矩阵的 FP32 输出。
正确性和机制模式均逐字节一致。Clang 23 Release 下的标量、SIMD、LLVM 性能后端
在这三组输入上彼此逐字节一致。表中误差仅对应本轮样本，其他输入需另行估计。

| [离线回放用例](../tests/h100_reference.py) | 输出数 | 性能模式与 H100 数值不同的个数 | 最大绝对误差 |
| --- | ---: | ---: | ---: |
| `dot_bf16_128x64x32` | 8192 | 1941 | 1.907349×10⁻⁶ |
| `dot_fp16_64` | 4096 | 3277 | 7.629395×10⁻⁶ |
| `dot_fp16_tn_64x64x32` | 4096 | 2885 | 3.814697×10⁻⁶ |

```bash
python3 semu/tests/h100_reference.py --cli semu/build/cli/semu
python3 semu/tests/matrix_precision.py --cli semu/build/cli/semu
python3 semu/tests/matrix_precision.py --cli semu/build/cli/semu --sweep --backend simd
```

[独立数值回归](../tests/matrix_precision.py) 使用 NumPy 按乘积的公共指数对齐，
将绝对值小于 2³³ 的整数和向零舍入。它先复算上表采样，再离线编译三架构的
64×64×64 与 128×64×64 Triton 算子，使用不含特殊值的随机输入。
A 和 B 的类型组合包括 FP16、BF16、TF32 和 E4M3、E5M2 的四种配对。
本轮 `cuobjdump` 对每个架构的七个 cubin 静态计数。SM90 有 16 条 HGMMA 和
8 条 QGMMA，SM100 有 16 条 UTCHMMA 和 8 条 UTCQMMA，SM120 有 128 条
HMMA 和 64 条 QMMA。21 个算例的正确性和机制模式都与参考逐字节一致。
标量、SIMD、LLVM 三种性能后端的最大绝对误差为 4.768372×10⁻⁶，其中四种 FP8 配对
的最大值为 1.430512×10⁻⁶。默认测试标量和 SIMD。启用 LLVM 的构建可追加
`--backend scalar --backend simd --backend llvm` 覆盖三个性能后端。
另外六个 128×64×128 算例用每 32 项一个 E8M0 缩放系数的 E4M3 和 E5M2。
SM90 编译结果先展开为 BF16，每 16 项归约一次，性能模式最大绝对误差
2.384186×10⁻⁶。SM100、SM120 每 32 项归约一次，最大值均为 1.430512×10⁻⁶。
正确性和机制模式均通过逐字节比较。这些结果只对照编译后的算子和该数值模型，
尚未测量 SM100 或 SM120 是否在所有边界与 H100 相同。

`--sweep` 额外执行每架构 68 个[布局测试](../tests/triton_matrix.py)，包含 50 个稠密
算例和 18 个 MXFP4、MXFP8 算例。M 从 16 到 256，N 从 16 到 256，K 从 32 到
256。它在各类型间轮换 A 和 B 的四种转置组合，每个 CTA 使用 1、2、4 或 8 个 warp。
这些输入为整数和适中的 2 的幂，性能模式也须逐字节相同。机制告警和数值比较分开输出。

### 直接运行 Gluon 矩阵测试

[Triton 离线插件](../tools/pytest_offline.py) 可以直接执行 Triton 3.7.1 源树中的
`python/test/gluon/test_core.py`。[Gluon 选择器](../tools/pytest_gluon.py) 按 pytest
参数选择测试，沿用上游的内核、随机输入、跳过条件、参考值和容差。只需在仓库根目录
把 `TRITON_SRC` 指向对应版本的源码，并使用安装了同版本 Triton、PyTorch 和 pytest
的 Python 环境。

```bash
export TRITON_SRC=../triton-3.7.1
export CUDA_VISIBLE_DEVICES="" PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 OMP_NUM_THREADS=1
python3 -m pytest -q -p no:cacheprovider \
  -p semu.tools.pytest_offline -p semu.tools.pytest_gluon \
  --semu-bin=semu/build/cli/semu --semu-target=sm100 --device=cpu \
  --semu-map-cuda --semu-workers=1 --semu-gluon-matrix --semu-gluon-cluster16 \
  "$TRITON_SRC/python/test/gluon/test_core.py"
```

- `--semu-gluon-matrix` 选择一或两个 CTA 的矩阵运算。SM90 还执行 WGMMA 的同步和异步用例，
  SM100 还覆盖 TMEM 搬运、M64、缩放和多播提交。SM120 执行上游支持的三种 MMA v2
  输入和一个 FMA 点积。
- `--semu-gluon-cluster16` 只适用于 SM90 和 SM100，选择 4×4 集群。可以单独使用，
  也可如上与小集群合并。按上游参数定义，`two_ctas` 表示一次乘加的协同 CTA 数，
  与整个集群的 CTA 数分开选择。
- 在 SM90 和 SM100 上，每组各选择 160 个 `test_mma_shared_inputs` 参数组合。
  A 和 B 各有 0、32、64、128 字节四种 swizzle，分别配合 FP8、TF32 和八种
  FP16 输入转置及累加类型组合，轮换 warp 分布和分块形状。另包含整组
  `test_tma_mma_shared_inputs`。给命令加 `--collect-only` 可核对选中的测试。
- `--semu-map-cuda` 映射显式 PyTorch CUDA 设备参数、设备编号 0 和
  `Tensor.to("cuda")` 到主机。`torch.cuda.get_device_properties("cuda")` 返回带
  `(virtual)` 标识的虚拟设备属性。`--semu-sm-count=N` 让持久化调度器和模拟器使用
  相同的 SM 数，默认值为 1。Triton 和 Gluon 使用不同的张量描述符类，
  [启动参数展开](../tools/pytest_capture.py) 依据签名里的 `tensordesc` 类型识别两者，
  会为共享存储的视图保留各自偏移。可以用 `--semu-dump=DIR` 保存离线现场。

#### 用较小矩阵运行 SM100 教程

[离线教程测试](../tests/gluon_tutorials.py) 直接导入 `TRITON_SRC` 指向的 Triton 3.7.1
源码。沿用前面的环境变量，在仓库根目录运行以下命令，可增加
`--semu-execution=fast` 或 `--semu-execution=mechanism --semu-trap`。

```bash
python3 -m pytest -q -p no:cacheprovider -p semu.tools.pytest_offline \
  --semu-bin=semu/build/cli/semu --semu-target=sm100 --semu-map-cuda \
  --semu-workers=1 semu/tests/gluon_tutorials.py
```

- 教程 11 的四个非流水线版本复用上游的输入、参考算法、容差和跳过条件。
  选用 `M=128, N=max(128,BLOCK_N), K=512`，保留全部分块形状和五种输入组合。
  这涵盖 MXFP8 和 MXFP4 交叉相乘、NVFP4、连续尺度、重排尺度及 UTCCP。
  260 个参数组合中 212 个有效，48 个由上游跳过。
- 教程 10 用 UTCCP 初始化累加器，检查两种分块下的 `A @ B + C`。
  教程 09 和 10 都用 `M=256, N=384, K=768`。索引读取和输出写入要求整块，
  因此这里的 M 和 N 均为 128 的倍数。
- 教程 09 用 TMA 依次按随机行号收集输入、散写输出，覆盖四个分块和流水级数组合。
  精确和机制模式采用独立的 [NumPy FDA 对照](../tests/matrix_precision.py)，
  按每 16 项累加并转 BF16，检查全部 98,304 个输出。性能模式用范围为
  `[-7, 7]` 的整数作为 BF16 输入，让任意顺序的 FP32 累加都精确，再逐项检查 BF16。
  在精确模式相同的随机样本上，每组有 45 个输出与 PyTorch CPU 的 BF16 矩阵乘结果
  不同，其中 23 个超出教程的容差，四组都与 FDA 模型完全相符。此处只验证了模型一致性。

#### SM100 单屏障流水线的阶段回绕

[Triton 3.7.1 教程 11](https://github.com/triton-lang/triton/blob/v3.7.1/python/tutorials/gluon/11-tcgen05-mma-scaled.py#L1245-L1286)
提供了一个对完成时间敏感的例子。保持上面的环境变量，下面的命令在 CPU 上复现
一次等待。测试预期以动态指令上限退出，便于检查停滞时的寄存器和屏障。

```bash
PYTHONPATH="$TRITON_SRC/python/tutorials/gluon:${PYTHONPATH:-}" \
python3 -m pytest -q -p no:cacheprovider -p semu.tools.pytest_offline \
  --semu-bin=semu/build/cli/semu --semu-target=sm100 --semu-map-cuda \
  --semu-workers=1 --semu-instruction-limit=120000 \
  "$TRITON_SRC/python/tutorials/gluon/11-tcgen05-mma-scaled.py" \
  -k 'test_mma_scaled_pipelined and pipelined-mxfp8-mxfp8-128-128-640'
```

此处 `BLOCK_N=256`，给尺度保留 TMEM 空间后，累加器仅有一个槽。教程也令
`mma_bars` 和两个轮换计数器共用这个长度。它先后发出两组乘加及提交，然后才等待
第一组。下表取自 Triton 自带的 ptxas 13.1.80 生成的 cubin，记录 warp 0 的执行。
精确模式的 `UTCBAR` 在发射时立即通知屏障。

| PC | 有效操作 | 共享内存 0x35620 处的阶段位 |
| --- | --- | --- |
| 0xd50 | `SYNCS.EXCH.64` 初始化，期望到达数为 1 | 0 |
| 0x1620 | `UTCBAR [UR6]` | 1 |
| 0x2020 | `UTCBAR [UR10]` | 0 |
| 0x2090 | `SYNCS.PHASECHK.TRANS64.TRYWAIT`，`R4=0` | 0，谓词为假 |

[PTX 的主阶段规则](https://docs.nvidia.com/cuda/parallel-thread-execution/#parallel-synchronization-and-communication-instructions-mbarrier-primary-phase)
要求在下一阶段收到到达事件前，前一阶段至少有一次等待返回成功。
[`tcgen05.commit`](https://docs.nvidia.com/cuda/parallel-thread-execution/#tcgen-async-sync-operations-commit)
异步通知完成，故第二次提交的发射与第二次到达可能相隔很久。若这一间隔足够长，
第一次等待就能观察到阶段 1。精确模式和性能模式不保证复现此时间窗口。
本例没有在 B200 上实测，不能由这次回绕推断硬件也会停滞。

精确模式中，原版 `warp-specialized` 分支的 23 个 `M=N=128` 有效组合全部通过。
原版 `pipelined` 分支的 5 个 `K=128` 用例通过，其余 18 个达到指令上限。
两组独立的临时对照均通过 23 个用例。第一组保持 256 列和单累加器，只把 MMA
完成屏障、初始化与失效循环以及生产和消费计数器的轮换长度改为 2。第二组把
`BLOCK_N` 改为 128，原代码随之使用双累加器与双屏障。对照没有改动上游源树，
也没有调整模拟器的等待条件。

[机制模式](MECHANISM.md) 按 B200 证据估算 UMMA 服务与完成时刻，
让 mbarrier 在指令发射后异步更新。启用 trap 后，原版
`pipelined` 和 `warp-specialized` 各 23 个有效用例均通过，分别还有两个上游跳过。
寄存器和 TMEM 依赖均未告警。打开共享内存竞争检查后，每个原版
`warp-specialized` 用例仍有 889 条同值写重叠。例如，本轮 cubin 在
PC `0x1ed0` 和 `0x3730` 分别将 `0x01000202` 和 `0x03030303` 写到共享地址
`0x35658`，PC `0x1ee0` 和 `0x1ef0` 写到 `0x18400` 和 `0x18408`。
每个写入点都有四个 warp 的多个线程在 BAR.SYNC 前写同一地址。
同值使最终数据一致，不能据此消除竞争告警。

### 单侧缩放点积的消去误差

在 Triton 3.7.1 的 `test_core.py::test_scaled_dot` 中，本轮有三个 SM90 用例各有一个
输出超过上游的 `atol=1e-5` 和 `rtol=0.01`。上游使用 CPU 上的 PyTorch 矩阵乘法
作对照。三个位置的绝对乘积之和分别约为最终结果绝对值的 63 万、44 万和 81 万倍。
下表中的求和用 `math.fsum`，FDA 列为按实际指令分组得到的 FP32 累加值。
Triton 在存储前显式转 BF16，第一、三行再写入 FP16。

| 形状和缩放侧 | 坐标 | 高精度求和 | FDA | 模拟器输出 | PyTorch CPU |
| --- | --- | ---: | ---: | ---: | ---: |
| 32×64×128，A 为 E4M3 | 20, 10 | −0.0306276083 | −0.02935791016 | −0.029296875 | −0.03051757812 |
| 128×128×64，A 为 E2M1 | 116, 127 | 698.09375 | 697 | 696 | 708 |
| 128×128×64，B 为 E4M3 | 22, 41 | 0.0118317306 | 0.01191282272 | 0.01190185547 | 0.01162719727 |

第一例在模拟器中逐条记录 `HMMA.16816.F32` 的 A 和 B，按数值对回查输入位置。
目标输出所在的 warp 1、lane 17 在 PC `0x1820` 取 K 的
`0,1,4,5,…,28,29`，在 `0x1c40` 取 `2,3,6,7,…,30,31`。后续各 32 项重复
同样的排列。直接按连续 16 项归约会算得 −0.02978515625。另两例的 HGMMA
按连续 16 项归约。上述排列仅适用于这一版编译器和测试形状。

[复现脚本](../tests/matrix_scaled_dot.py) 用 CPU PyTorch 2.13 的固定种子重建原始
输入并校验 SHA-256，再用 NumPy 独立解包、缩放、执行 FDA 对齐与舍入。
默认在 CPU 上为三个目标各编译三个等价的 Triton 内核。也可用 `--dump` 读取
[离线插件](../tools/pytest_offline.py) 保存的六个原始 launch，额外检验三个
辅助格式转换内核。每个目标的两条路径各有 34,816 个点积输出，正确性和机制模式
均与该模型逐位相同。

将上述三组上游原始 cubin 的输入逐字节复核后，在 H100 和 GB202 各运行三个
单 CTA。两台机器各自的 34,816 个元素都与对应目标的模拟结果逐位相同。
脚本保留了两组输出的完整 SHA-256。第三组输出在两台机器间仅有 `(20, 70)`
一处不同，H100 为 45.5，GB202 为 45.75。GB202 这组的 HMMA 用交替二元组，
H100 则按连续 K16 归约。B200 三组的 34,816 个输出均与 H100 逐位相同，
也与 SM100 正确性和机制模式一致。
上游测试保留原容差，SM90、SM100 各有三项超差，SM120 采用上游的较大容差后
仅第一项超差。

```bash
python3 semu/tests/matrix_scaled_dot.py --cli semu/build/cli/semu
python3 semu/tests/matrix_scaled_dot.py --cli semu/build/cli/semu --dump "$SEMU_DUMP"
```

### GB202 短探针

本轮使用本地 RTX 5090、CUDA 13.1 和 `sm_120a`，每次启动 1 个 CTA、
8 个 warp。第一轮用 512 字节测试四种 `QMMA.16832.F32`。第二轮将 BF16 和
TF32 合入同一 [PTX 探针](../tests/tensor_sm120_probe.py)，共 768 字节。
每个 warp 分别重复 A 和 B 的输入元素，记录 lane 0 的 D0。位模式固化在
[矩阵测试](../tests/test_matrix.cpp) 的 `warp_qmma_sm120_measured_specials_and_padding`。

| E5M2 A | E5M2 B | FP32 C | FP32 D |
| --- | --- | --- | --- |
| 7c | bc | 00000000 | ff800000 |
| fc | bc | 00000000 | 7f800000 |
| 7c | 00 | 00000000 | 7fffffff |
| 7c | 3c | ff800000 | 7fffffff |
| 7c | fc | 00000000 | ff800000 |
| 7d | 3c | 00000000 | 7fffffff |
| bc | 7c | 00000000 | ff800000 |
| 7c | 3c | 00000000 | 7f800000 |

E3M2 的 1 编码为 `0x0c`，E2M3 和 E2M1 为 `0x08`。B 固定为 1，C 为 0。
将 A 的编码分别与 `00 40 80 c0 20 01 02 03` 按位或，E3M2 输出
`32 32 32 32 -32 40 48 56`，E2M3、E2M1 均输出
`32 32 32 32 -32 36 40 44`。两高位不影响数值，未缩放的 E2M1
在这组输入上读取了低两位。合法 PTX 会清零这两位。

BF16 的 16 个乘积与 TF32 的 8 个乘积均测得 2⁻¹²⁷ 对应 `00400000`，
2⁻¹⁴⁹ 对应 `00000001`，正负 2⁻¹⁵⁰ 均输出正零。C++ 用定点整数最低位
的指数换算 FP32 次正规尾数，以 2⁻¹⁴⁹ 为单位截断。[独立 Python 模型](../../tools/hmma_model.py)
在这个分支仍以最高位指数计算移位量。测得的 16 个边界值直接作为回归期望。

[差分测试](../../tools/tensor_differential_test.py) 保留含填充位的原始随机字节，
在 Python 侧按实际符号位和无穷乘积符号判定。K32 片段为 C 预留两个填充字，
使四个随机累加器都能参与比较。原有 OMMA 极端输入跳过项仍单独报告。
本轮未更改仓库独立的 Python FDA 模型。

### GB202 的 FP16 累加与输出

[半精度探针](../tests/matrix_sm120_half.py) 的一次启动使用 1 个 CTA、8 个 warp，
总缓冲区 40 KiB。每个线程为每条指令保存两个 D 寄存器，覆盖整块 16×8 输出。
[8 KiB 真机结果](../tests/data/gb202_matrix_half.bin) 依次存放 HMMA.1688、
HMMA.16816、QMMA.16832.E4M3 和 QMMA.16832.E5M2 的全部 4096 个 FP16 元素。
脚本先核对生成输入的 SHA-256，再逐字节对照结果并检查所有输入保持不变。

C 为 1 时，`1 + 2⁻¹¹` 正好落在两个可表示值之间，结果为 `0x3c00`。
再加 2⁻²⁵，结果变为 `0x3c01`。若先转成向零截断的 FP32，最后一项会丢失。
E4M3 的最小非零值为 2⁻⁹，故将 C 放大到 128，以 2⁻¹⁸ 提供同样的相对扰动。
负的 2⁻²⁵ 位于零与绝对值最小的 FP16 次正规数之间，实测输出 `0x0000`。
样本还覆盖不同符号的零、消去、有限值溢出、无穷、NaN 和三组随机片段。
与原来先转 FP32 再转 FP16 的实现相比，直接舍入修正了 60 个临界结果，
统一正零又修正了 7 个。性能模式指定 `--fast-fallback=exceptional` 时，宿主 FP32
结果恰好处于两个 FP16 数的中间也会回退。默认 `--fast` 对这组刻意构造的边界
样本有 73 个差异，其中 66 个为相邻半精度值，7 个为零的符号。这些证据仅覆盖
上述 SM120 编码。

### GB202 的 MXQMMA 有符号定点乘加

[MXQMMA 探针](../tests/matrix_sm120_mxqmma.py) 在一个 32 线程 CTA 中发射 16 条
`MXQMMA.SF.16832.F32.S2_6.S2_6.E8.1X`。每条指令将同一 A、B 编码填入各自的
所有元素，单独设置两个 E8M0 缩放和 C，记录全部 32 个 lane 的 D0。总输出 2048 字节。

`0x40`、`0xc0`、`0x80`、`0xff` 分别对应 1、−1、−2、−1/64。
缩放后 `1 + 127 × 2⁻³⁰` 得到 `0x3f800000`，减法得到 `0x3f7ffffe`。
另测得 2⁻¹⁴⁹ 输出 `0x00000001`，负的 2⁻¹⁵⁰ 输出正零，
`0xff` 缩放输出 `0x7fffffff`，两个最大有限缩放乘零仍能保留非零累加器。
C++ 在有符号整数点积完成后合并缩放和累加器，按 RZ 归一化。
这里沿用 FDA 的 25 个对齐小数位，尚无法从这些样本确定准确位宽。
该样本未覆盖 UTCMXQMMA。OMMA 的 `gpu_waiver` 和 QMMA 原有专项跳过项维持不变。

### GB202 的窄位搬运

[布局探针](../tests/matrix_sm120_layout.py) 只发射一个 32 线程 CTA。输入 640 字节，
输出 57 个寄存器片段，共 1824 个 32 位字。将不同的 10 位编号拆到五个 2 位输入中，
可从输出复原每个元素的来源。探针同时检查有符号扩展、半字转置、字节转置及带填充的
4 位和 6 位解包。脚本用本次真机的完整缓冲区摘要固定期望值，并逐字比较回放结果。

把输入按 lane 顺序展成 64 个半字。对 `MOVM.U2TO4.M864` 和 `MOVM.U4TO8.M832`，
lane `t` 的第 `g` 个输出字使用第 `8*(t/4) + 4*g + t%4` 个半字，除法向下取整。
`LDSM.U2TO4.M832.2` 和 `LDSM.U4TO8.M816.2` 在连续 8 字节行布局中对应
`t + 32*g`。带填充的 `LDSM.U4x16P64TO8` 在 M816 和 MT1616 下均将每个
4 位值放在目标字节低 4 位，高 4 位清零。单独供给 QMMA 的 E2M1 输入对齐规则见上文。
另见 [B200 的 UTCCP 解包对照](#sm100-tmem-复制与半精度回写)。

## 离线复现

以下命令从仓库根目录运行。C++ 单测不需要 CUDA。PTX 和 CUDA 源码测试需要
NumPy 及 CUDA 工具链，本轮使用 13.1，UE8M0 四块缩放用例要求支持 PTX 9.1。
Triton 测试另需 Triton，本轮使用 3.7.1。以下测试仅编译和在 CPU 回放。

```sh
ctest --test-dir semu/build -R '^(tensor|matrix|arch_decoder|predicate|vector_integer|tensor_differential)$' --output-on-failure
python3 semu/tests/tensor_sm120_probe.py --cli semu/build/cli/semu
python3 semu/tests/matrix_sm120_layout.py --cli semu/build/cli/semu
python3 semu/tests/matrix_sm120_half.py --cli semu/build/cli/semu
python3 semu/tests/matrix_sm120_mxqmma.py --cli semu/build/cli/semu
python3 semu/tests/ptx_matrix.py --cli semu/build/cli/semu --mode precise --mode fast --mode mechanism
python3 semu/tests/ptx_matrix.py --cli semu/build/cli/semu --mode precise --mode fast --mode mechanism --selectors
python3 semu/tests/tmem_transfers.py --cli semu/build/cli/semu --mode precise --mode fast --mode mechanism
python3 semu/tests/nvcc_matrix.py --cli semu/build/cli/semu --mode precise --mode fast --mode mechanism
python3 semu/tests/nvcc_matrix.py --cli semu/build/cli/semu --mode precise --mode fast --mode mechanism --all-pairs --filter "tcgen05_kinds.*_pair"
python3 semu/tests/nvcc_matrix.py --cli semu/build/cli/semu --all-ws --filter ws_behavior --mode fast
python3 semu/tools/triton_check.py --cli semu/build/cli/semu --case dot_mxfp4_128x64x128 --case dot_mixed_fp8_64x64x32
```

如需仅复核上述 48 个真机边界结果，可在 SM120 机器上显式运行
`python3 semu/tests/tensor_sm120_probe.py --gpu`。也可用
`python3 semu/tests/matrix_sm120_layout.py --gpu` 复核布局，或
`python3 semu/tests/matrix_sm120_half.py --gpu` 复核 FP16 累加，或
`python3 semu/tests/matrix_sm120_mxqmma.py --gpu` 复核 S2_6。四个脚本在显式指定
`--gpu` 时各启动一个 CTA，不参与默认 CPU 测试。

- [PTX 用例](../tests/ptx_matrix.py) 用独立 NumPy 乘法生成期望值，构造逐行、
  逐组变化的稀疏位置，覆盖 1X、2X、4X 的块缩放和字节选择。SM90、SM100 各 94 项，
  SM120 共 240 项。整数用例覆盖有符号和无符号 4 位、8 位的全取值范围，包含
  SATFINITE 的上下界，以及 1 位元素的 AND 和 XOR 点积。CUDA 13.1 的
  `m16n8k64.s4.s4` 片段展开为字节点积，`m16n8k256.xor.popc` 在 SM90 上用
  `BMMA.168256.AND.POPC` 组合计算，SM100 和 SM120 上用 `IMMA.16832.U8.U8`。
  SM120 的 1X 缩放包含 E4M3、E5M2、E3M2、E2M3 和 E2M1 的全部 25 对输入，
  稀疏与稠密各一组。2X 的 UE8M0 同时覆盖 `kind::mxf4` 和 `kind::mxf4nvf4`。
- `--selectors` 单独枚举 488 个选择器用例。每个架构有 24 个非零稀疏元数据槽，
  SM120 另有 416 个缩放用例。每组在四个 lane 中选择 A 的一个线程对和 B 的一个线程，
  然后枚举满足 1X、2X 或 4X 对齐的字节起点。其余字节全部置零。1X 用 E2M1×E3M2
  遍历位置，其他格式组合见默认测试。4X 的 UE4M3 和 UE8M0 分开测试。
- [nvcc 用例](../tests/nvcc_matrix.py) 将仓内 CUDA 探针编译成 cubin，
  检查每个输出和未触及的哨兵列。默认共 212 项，其中 22 项为双 CTA 混合类型乘加。
  `--all-pairs` 将这 22 项扩充至 92 项，覆盖 M=128 的 42 项和 M=256 的 50 项。
  同时启用 `--all-pairs --all-ws` 时共有 523 项。
  [CUDA C++ WMMA 用例](../tests/wmma_cases.py) 每个架构各有 8 组，包括
  FP16 累加与 FP32 累加、BF16、TF32、FP64、S8 和 U8。网格为 2×2，每个
  CTA 的四个 warp 分别处理四个输出块，每个块沿 K 累加三次。C 和 D 的主序相反。
  每个物理行末尾保留填充，检查错误步长或写越界。CUDA 13.1 生成的函数带有
  `EIATTR_WMMA_USED` 标记。可传 `--filter wmma_matrix` 单独回放这 24 项。
- 24 组 [WGMMA 管线](../tests/wgmma_cases.py)
  使用 CUDA 内嵌 PTX，N 从 8 到 256，覆盖 SS、RS、稀疏选择器 0/1、
  两侧转置和取负、混合 FP8、TF32、BF16、FP16、IGMMA 整数饱和和
  BGMMA 位积计数。饱和用例将初始 C 放在有符号上下界附近。每组两条乘加，连续提交 2 或 4 组，
  分别等待只剩 1 组和全部完成。
- [SM100 乘加类型](../tests/tcgen05_kinds.cu) 用 128×64 输出覆盖 50 组类型及布局组合，
  用 64×64 输出再覆盖 34 组，包含稀疏和稠密两种形式。输入包括 F16、BF16、TF32、INT8、混合 FP8/6/4、
  MXFP8、MXFP4 和 NVFP4。1X 缩放分别测试四个 A、B 字节选择，4X 测试 UE4M3
  和 UE8M0。期望值由 [NumPy 输入生成器](../tests/tcgen05_cases.py)
  先在普通矩阵上展开元数据和缩放，再独立相乘。稠密 WS 扩展枚举 3 个 M、3 个 N、2 种输入和
  8 种模式，共 144 项，参见 [B200 行为记录](../../notes/sm100/arch/tcgen05_ws_behavior.md)。
- [Triton 用例](../tests/triton_matrix.py) 补充两个 warpgroup 的 BF16、TF32、
  INT8、FP64、混合 FP8、转置 FP16、MXFP4 和 MXFP8。相同工作负载在 SM90 上可能
  先升为 BF16，在 SM100 上走 TMEM，在 SM120 上走 warp MMA。
- 这些离线输入以小整数和 2 的幂为主，用于隔离排列、索引、类型选择、
  积累及同步问题。字节一致只说明对应输入和编译结果通过。
  布局参考 [PTX ISA 的矩阵章节](https://docs.nvidia.com/cuda/parallel-thread-execution/)。
  使用 `--keep DIR` 保存 cubin、参数、初始缓冲区及期望值，可用
  [triton_replay.py](../tools/triton_replay.py) 重放单个目录。
