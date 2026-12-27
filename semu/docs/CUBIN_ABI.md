# CUDA 入口、参数与常量寻址

## 复查一个 kernel

从 CPU 上的 `semu inspect kernel.cubin` 获取入口、各参数的 ordinal、字节偏移和长度。
`--param-hex` 的起点是第一个参数字节。按偏移写入小端字节并保留对齐空洞。
模拟器按目标架构把参数区放到 `c[0]` 中，SM90 从 `0x210` 开始，SM100/120
从 `0x380` 开始。此处描述的是普通 CUDA 计算 kernel 的已验证布局。

[PTX 的 .entry 规范](https://docs.nvidia.com/cuda/parallel-thread-execution/#kernel-and-function-directives-entry)
规定了普通参数区的上限，PTX 8.1 起在 sm_70 及以上可达 32,764 字节。
`.texref`、`.samplerref`、`.surfref` 通过符号绑定，
不占普通参数字节。用法见 [CUDA arrays](USER_GUIDE.md#cuda-arrays)。

### ELF 证据

以下字段来自 CUDA 13.1 与 13.4 的 `nvcc -cubin`、`cuobjdump -elf`、
`cuobjdump -sass` 和 ELF 原始字节对照。PTX 规范只给出程序接口和容量，
未规定这些 ELF 位域。可用 [nvcc_params.py](../tests/nvcc_params.py) 复现。

- 入口的符号类型是 `STT_FUNC`，`st_other & 0x10` 表示 `STO_ENTRY`。
  无可见性修饰的 PTX `.entry`、`.visible`、`.weak` 分别产生
  `STB_LOCAL`、`STB_GLOBAL`、`STB_WEAK`。加载器要求可执行的
  `.text.<name>`，新增的局部和弱入口还要求从同名段的起点开始。
  设备端辅助函数缺少 `STO_ENTRY`，不会作为启动入口公开。
- `EIATTR_PARAM_CBANK` 是 8 字节记录，依次为符号索引 u32、参数基址 u16、
  参数区长度 u16。`EIATTR_CBANK_PARAM_SIZE` 以 HVAL 重复该长度。
- 两类参数记录都是 12 字节 SVAL，依次为符号索引 u32、参数序号 u16、
  相对参数区的偏移 u16、标志 u32。新旧格式用记录编号区分。
  样本中，总长 4,352 字节时产生旧记录，4,353 字节时产生 V2。
  加载器不根据长度推测记录版本。
- 对普通参数，`EIATTR_KPARAM_INFO`（`0x17`）
  的标志高 16 位为 `(size << 2) | 1`。
  `EIATTR_KPARAM_INFO_V2`（`0x45`）的低 16 位直接给出长度。
  更高两个字节分别承载指针目标对齐的以 2 为底的对数和地址空间。
  例如 `.u64 .ptr.global.align 16` 的标志为 `0x04040008`，长度为 8。
  当前 `KernelParam` 接口仅保留序号、偏移和长度。
- 不透明参数的偏移为 `0xffff`。在 V2 中，三类标志
  `0x06000000`、`0x07000000`、`0x08000000` 分别对应纹理、表面、采样器。
  加载器用符号表验证具体类型。合法的普通参数序号可以有空洞。

### 高地址与负位移

对于 16 位直接地址，`cuobjdump` 会把高地址显示成负数。例如 SM100 的
`LDC R9, c[0][-0x7c88]` 访问第 `0x8378` 字节，正好是 32,764 字节参数块的最后
一个 32 位参数。执行器只把 `ldc__RaRZ` 和 SM90 `uldc_const__RCR` 的直接位移
按无符号 16 位解释。SM100/120 的 `LDCU` 用自己的编码。

寄存器相对访问需要保留有符号位移。以 64 KiB `__constant__` 数组为例，
三代目标均出现 `LDC.64 c[3][-8]` 的直接访问，以及以 `0x10000 + tid * 4`
为基址再加 `-0x80` 的索引访问。后者使用 32 位模加。fast 模式中未由广播
路径直接接受的负位移回退到同一常量执行器。此处的验证依赖编译器实际发射
和源程序的 CPU 期望结果，未额外测量硬件对非法地址的处理。

## 离线核对

```sh
python3 semu/tests/nvcc_params.py --cli semu/build/cli/semu \
  --nvcc /usr/local/cuda-13.4/bin/nvcc --keep /tmp/semu-params
python3 semu/tools/audit_abi.py /tmp/semu-params/sm90_ptx_4340/kernel.cubin
```

每套编译器共编译 6 份 cubin，涵盖 3 种架构、每种 5 个 CUDA C++ 聚合参数
kernel、5 个 PTX 入口及 1 个常量表 kernel。分别用 precise、fast、mechanism
（hazards=trap）检查全部输出字节。两套编译器各通过 99 次回放。
`semu_test_cubin` 另覆盖入口越界、记录长度、非法符号、重复序号、重叠、
超出参数区与声明的常量段、参数基址错误和不一致的长度。

[audit_abi.py](../tools/audit_abi.py) 与 [audit_compute.py](../tools/audit_compute.py)
共用目标筛选和分批解包。前者统计入口绑定、设备及函数 EIATTR、重定位和被引用的未定义符号，
后者解码指令并汇总 handler 覆盖率。两个工具均无需启动 GPU。
静态统计针对 ptxas 的主 `.symtab` 和命名节布局，排除调试重定位。
`--json` 为每组保留首个镜像和节名，便于回到原始 cubin。
外部引用计数是重定位记录数，即使运行时分支跳过该调用，记录也会存在。

```sh
python3 semu/tools/audit_abi.py --cuobjdump /usr/local/cuda-13.4/bin/cuobjdump \
  --batch-size 32 --json "$SITE_PACKAGES/torch/lib/libtorch_cuda.so" >abi.json
```
