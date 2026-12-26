# Constant memory 研究交接 · GB202 / QMD 5.0

> 2026-12-27 更新：[bindless LDC / LDCU 实测](LDC_CX.md)。普通 CUDA launch 已验证同一 warp 通过两个 UR 对读取两个独立的 device buffer。

更新于 2026-12-26。工作区基线为 `4de9301`，包含未提交的修改。接手时先看
`git status --short -- launchprobe` 和 `git diff -- launchprobe`。若换工作区，确认
[实测记录](CB0_VA.md)和[离线检查脚本](tools/check_cb0_va.py)也在，新文件不会出现在普通 `git diff` 里。

**已解决的问题**是 driver 把 CB0 写到哪里、QMD 如何表示该地址，参数 DMA、
CB0 描述符与 kernel `LDC` 读值是否在同一次普通 launch 中逐字节一致，以及逻辑
参数长度/4 B 搬运长度/QMD 16 B 对齐之间的区别。用户 `__constant__` 也已确认由
QMD CB3 槽绑定到独立 GPU VA，符号更新直接覆写该 VA 而不改 QMD；该 VA 还能
通过 D2H memcpy 与 kernel `LDG.E` 直接读取。运行中的覆写实验又证明该 VA 就是
`LDC c[0x3]` 的后备：不失效时 LDC 保持旧值，`CCTL.C.IVALL` 后读到新值，而
`CCTL.U`/默认 D-cache 失效无效。证据见
[参数闭环实验](CB0_PARAMS.md)、[尺寸扫描](CB0_SIZES.md)和
[CB0/CB3 区分实验](CB0_CONST.md)、[直接读取实验](CB0_ALIAS.md)、
[LDC 运行中覆写实验](CB0_LDC_CACHE.md)。
进一步的手工 QMD 注入已能把 QMD slot 0 与 slot 3 同时改为独立的
`cudaMalloc` 缓冲区，并成功启动 kernel；5/5 独立进程通过，证明 SM 常量路径并非
只能读取 GSP driver bank。见 [QMD 自定义 constant buffer](CB0_QMD_CUSTOM.md)。
修复后的 [from-scratch 提交实验](CB0_FROM_SCRATCH.md)又移除了 reference launch
模板：kernel SASS、custom CB0/CB3、QMD 与完整命令段均由进程构造，5/5 成功。
剩余两个独立边界是：(1) 当前仍由 tracer 写 pushbuffer、GPFIFO/GPPut 并敲
doorbell，可继续尝试完全脱离预加载 tracer；(2) 物理页归属与 SM 内部转换必须
有能关联同一分配的独立物理证据，不能由 `CU_MEMORYTYPE_DEVICE`、VA 相等、
直接读取或 custom constant 读取成功推导。前述普通 launch 实验
没有改写或重放提交；QMD 自定义实验按用户要求使用仓库已有的 `injectraw` 路径，
只注入隔离进程构造的 QMD，且缓冲区地址来自正常 `cudaMalloc`，没有操作驱动或固件，
也没有把离线解码地址作为测试输入。

## 1. 先看证据，再读历史

| 判断 | 证据和适用范围 |
|---|---|
| CB0 的基址等于 896 B inline DMA 的目标 VA | RTX 5090，驱动 615.71.10，CUDA 13.1。8 个进程各预热一次、正式启动一次，16/16 逐位相等 |
| 相邻高字同时含地址与大小 | [NVCEC0 QMD 5.0 公开定义](https://github.com/NVIDIA/open-gpu-doc/blob/master/classes/compute/clcec0qmd.h#L257-L269)给出位宽。实测高字段覆盖 `0x1fc…0x1ff`，其中只有 VA[39:38] 发生变化 |
| 参数紧跟预置区 | 本例参数 DMA 为 24 B，起点 `base+0x380`，末尾下一字节 `base+0x398`。预置区内 `+0x348/+0x350` 两个 64 位值与这对边界相等。CB0 大小向上对齐到 16 B，得到 `0x3a0` |
| kernel 能看到的内容 | [Phase 9](NOTES.md#L379) 另一次实验报告 224/224 dword 恒等。此次 16 次对照检查了提交字段，正式 kernel 另有算术输出自检，未在每次 launch 回读整份 CB0 |
| 参数 DMA 内容进入 kernel | [参数闭环实验](CB0_PARAMS.md)：48 B 结构体 + 8 B 输出指针，`KPARAM_INFO`、同次提交 56 B inline DMA、13 个 `LDC/LDCU` 回读值 16/16 一致；三个 wire-only 字节进入 DMA 但未被 kernel 读取 |
| 参数长度与对齐分层 | [尺寸扫描](CB0_SIZES.md)：17 种 ABI 大小 × 4 进程，68/68 通过。逻辑长度精确等于 ABI，inline payload 按 4 B 补齐，CB0 边界精确到参数末尾，QMD 大小是 `align16(896+N)` |
| 用户 `__constant__` | [CB0/CB3 实验](CB0_CONST.md)：4 进程全部通过。`.nv.constant3/user_const` 16 B 由 QMD slot 3（`+0xc0/+0xc4`，valid `+0xe8[12]`）绑定；模块加载和 `cuMemcpyHtoD` 更新同址覆写，CB3 描述符跨更新不变，kernel `LDCU.128 c[0x3][URZ]` 回读更新前后值 |
| 直接读取 `__constant__` | [直接读取实验](CB0_ALIAS.md)：`cuModuleGetGlobal` VA 等于 QMD CB3；同一 VA 经 `cuMemcpyDtoH`、`LDG.E` 和 `LDCU.128 c[0x3]` 三路读取，更新前后一致。CUDA 报告 `CU_MEMORYTYPE_DEVICE` 与精确 16 B address range |
| LDC 的缓冲区身份与 cache | [LDC 运行中覆写实验](CB0_LDC_CACHE.md)：5 进程 × 4 模式 20/20。host 经 API VA 覆写后，`none/U/D` 模式下同 kernel 第二次 LDC 仍是旧值；只有 `CCTL.C.IVALL` 后读到新值，同时 D2H 始终看到新值 |
| QMD 绑定自有 constant buffer | [QMD 自定义实验](CB0_QMD_CUSTOM.md)：手工 QMD 的 slot 0/3 分别指向独立 `cudaMalloc` buffer；只用自定义 CB3、只用自定义 CB0、两者同时自定义均成功。两者同时模式下 5 个独立进程 5/5，kernel 读到 custom CB3 并通过 custom CB0 的输出指针写回 |
| From-scratch 命令段 | [from-scratch 提交实验](CB0_FROM_SCRATCH.md)：不再复用正常 launch 段；assembler 生成 7 条 SASS，自行构造 custom CB0/CB3、QMD 与 208-dword 段，经 `injectraw` 提交，5/5 得到 `cafebabe 12345678 a5a55a5a deadbeef` |
| 物理页和内部转换 | `CU_MEMORYTYPE_DEVICE` 与 VA 相等仍只确认驱动地址空间映射。显存或系统内存、物理页地址、实际 VA 位宽、SM 内部转换和缓存路径均未据此确定 |

[旧交接](CONTEXT.md)与[实验日志](NOTES.md)中关于 38 位截断、双重映射和
GSP 专属常量域的推论已撤回。早期实验固定高位 `0x1fe`，实际绑定的地址可能
与待测 buffer 不同。失败记录不能证明哪一类内存一定不可读，也不能据此认定
所有历史故障都由高位引起。旧版 `0x24` 偏移说法同样已更正。

## 2. 解码时容易混淆的三个起点

1. **命令段**中方法 `0x318` 的 98 个数据字包含两个 QMD 目标地址字和 96 个 QMD 字。
   取 `record["data"][2:]` 后再使用下列字节偏移。QMD 自己的目标 VA 与 CB0 VA 分开记录。
2. **384 B QMD** 中 `+0x38[23:16]` 应为 `0x50`，`+0xe8[0]` 表示 CB0 有效。
   版本不符时先核实该版本的字段定义。用无符号数解码，C/C++ 中先转为 64 位再移位。
3. **CB0 镜像**的 `+0x380` 才是本例参数区。不要把该偏移套到 sm_90，
   其参数基址为 `0x210`，见 [Hopper LDC](../notes/sm90/instr/ldc.md#L188)。

```python
lo, hi = qmd[0xa8 // 4], qmd[0xac // 4]  # qmd 为小端 uint32 数组
base = ((hi & 0x7ffff) << 38) | (lo << 6)
size_bytes = (hi >> 19) << 4
```

例子：`lo=0xc3f8a000`，`hi=0x01d001fc`，得到 `base=0x7f30fe280000`，
参数 DMA 指向 `0x7f30fe280380`。8 个进程的原始字段见 [样本表](CB0_VA.md)。

## 3. 优先离线复核

以下命令从仓库根目录进入 `launchprobe/`。这台机器上原抓包暂存于
`/tmp/cb0-check.Us0li7Au`，不在 Git 中，清理临时目录后需重新采集。

```bash
cd launchprobe
python3 tools/check_cb0_va.py /tmp/cb0-check.Us0li7Au/0[1-8]
```

原批次末行应为

```text
n=16 matched=16 low_only=0 fixed_1fe=4 high=0x1fc,0x1fd,0x1fe,0x1ff
```

新批次的高位分布和固定 `0x1fe` 的命中数可变。检查全部匹配且高位确有变化。
若要重复本次对 bit 38 和 39 的覆盖，需观察到全部四种组合。每进程的两次提交
共享高位，不能按 16 个独立高位样本统计。

## 4. 必要时重新采集普通 launch

在 `launchprobe/` 下运行以下 Bash。选取本机唯一一张 RTX 5090，临时编译
[tracer](src/nvtrace.c) 和 [multilaunch](target/multilaunch.cu)。追踪器使用进程内
映射保护和信号处理，仅对本测试进程设置 `LD_PRELOAD`。不要把它导出到整个 shell。

```bash
(
  set -euo pipefail
  gpu=$(nvidia-smi --query-gpu=name,uuid --format=csv,noheader |
        awk -F ', ' '$1 == "NVIDIA GeForce RTX 5090" {print $2}')
  [[ "$gpu" == GPU-* && "$gpu" != *$'\n'* ]] || { echo "需要唯一的 RTX 5090"; exit 1; }
  d=$(mktemp -d /tmp/cb0-check.XXXXXXXX)
  echo "$d"
  gcc -O2 -fPIC -Iinclude -Isrc -shared -o "$d/libnvtrace.so" \
      src/nvtrace.c src/doorbell_trap.c src/mini_decode.c -ldl -lpthread
  /usr/local/cuda/bin/nvcc -arch=sm_120 -O2 -o "$d/ml" target/multilaunch.cu
  for i in 01 02 03 04 05 06 07 08; do
    mkdir "$d/$i"
    timeout 30s env CUDA_VISIBLE_DEVICES="$gpu" LD_PRELOAD="$d/libnvtrace.so" \
        NVTRACE_OUT="$d/$i/log" NVTRACE_DUMP_DIR="$d/$i" \
        NVTRACE_TRAP=1 NVTRACE_TRAP_ALL=1 "$d/ml" 1
  done
  python3 tools/check_cb0_va.py "$d"/0[1-8]
)
```

每个进程应输出 `sync: no error` 和 `N=1: OK (0 bad)`。脚本只识别本次
896 B + 24 B、每段一个后续 QMD 的布局。驱动 615.71.10 在 DMA **之前**还发了
两个 setup QMD。找不到匹配段时先用 [parse_seg.parse](tools/parse_seg.py) 查看
方法顺序和长度，保留失败样本。不要用待验证的地址相等条件筛选 QMD。

## 5. 建议的后续研究顺序

1. ~~**同一次 launch 核对参数内容。**~~ 已完成，见
   [CB0_PARAMS.md](CB0_PARAMS.md)。48 B 结构体 + 8 B 指针，共 56 B；ELF
   `KPARAM_INFO`、DMA 字节和 kernel 回读 16/16 一致。原说明保留如下：沿用普通
   launch，在自有参数结构内放入可区分轮次和字偏移的标记，kernel 把参数值回写到
   独立输出。对照 cubin 的
   [KPARAM_INFO](../notes/CUBIN_STRUCTURE.md#L347)、参数 DMA 字节与回读结果，
   记录实际使用的 SASS 读取指令。逐轮核对每个有效字段，跳过未定义的填充字节。
2. ~~**检验大小与对齐。**~~ 已完成，见 [CB0_SIZES.md](CB0_SIZES.md)。1–64 B
   的 17 种 ABI 大小 × 4 进程全部通过，确认逻辑长度、4 B payload 与 16 B QMD
   对齐是独立层次。当前脚本写死了 24 B，扩展时保留原批次作为回归样本。不要从
   单一大小推断通用舍入规则。
3. ~~**区分 CB0 与用户常量。**~~ 已完成，见 [CB0_CONST.md](CB0_CONST.md)。
   参考 [cubin ELF 笔记](../notes/sm90/arch/cubin_elf.md#L42) 和
   [reloc_demo.cu](../tests/reloc_demo.cu)，先确认目标架构实际生成的 section
   和 SASS。用自有 `__constant__` 符号和正常 CUDA API 更新内容，比较更新前后的
   已同步读值与描述符。单独记录模块加载、符号更新、kernel 启动三个阶段。
4. **物理归属另列问题。** 若没有能关联到同一分配的独立证据，保留“未知”。
   地址前缀、高低位相等及缓存延迟都不足以单独证明物理页类型。

每次交接保留 GPU、驱动、CUDA、QMD 版本、样本数、失败样本及可重跑命令。
将公开格式、实际变化过的位、由观察推断的机制分开写。

## 6. 已有工作区改动

[Makefile](Makefile) 与 [cblaunch.cu](target/cblaunch.cu) 在本轮复核前已有未提交修改。
其中 `CB_VA_PAIR` 分支涉及两个设备分配和手工提交，使用 `0x1ff` 处理受限地址范围。
该掩码只覆盖 9 位。通用离线解码以公开的 19 位为准。本轮没有运行或验证这个分支，
也没有用它产生上面的统计。后续单独验证了 `cblaunch` 默认路径和新增的
`CB_KERNEL=qmdconst` / `CB0_CUSTOM` / `CB3_CUSTOM` 路径；旧 `CB_VA_PAIR` 仍保持
未验证状态。复现前面普通 launch 统计只用 `multilaunch 1`，无需旧注入流程。

参数闭环新增且未提交的文件为 [target/paramcheck.cu](target/paramcheck.cu)、
[tools/check_cb0_params.py](tools/check_cb0_params.py) 和
[CB0_PARAMS.md](CB0_PARAMS.md)。检查脚本要求同时传入由同一源码编译的
`paramcheck.cubin`；它保留对 `KPARAM_INFO`、`PARAM_CBANK`、实际 SASS load 覆盖、
同次提交字节和 GPU 回读的独立核对。

尺寸扫描新增且未提交的文件为 [target/sizecheck.cu](target/sizecheck.cu)、
[tools/check_cb0_sizes.py](tools/check_cb0_sizes.py) 和
[CB0_SIZES.md](CB0_SIZES.md)。它保留原 24 B/56 B 样本，不修改旧检查脚本的
硬编码断言。

用户常量实验新增且未提交的文件为
[target/constprobe.cu](target/constprobe.cu)、
[target/constprobe_kernel.cu](target/constprobe_kernel.cu)、
[tools/check_cb0_const.py](tools/check_cb0_const.py) 和
[CB0_CONST.md](CB0_CONST.md)。它使用普通 CUDA Driver API，并为模块加载、符号
更新和两次 launch 分别写日志标记与独立 GPU 回读。

直接读取实验新增且未提交的文件为
[target/constalias.cu](target/constalias.cu)、
[target/constalias_kernel.cu](target/constalias_kernel.cu) 和
[CB0_ALIAS.md](CB0_ALIAS.md)。所有地址只来自 `cuModuleGetGlobal`。

运行中 LDC 覆写实验新增 [tools/probe_ldc_live.py](tools/probe_ldc_live.py) 与
[CB0_LDC_CACHE.md](CB0_LDC_CACHE.md)。assembler 增加默认关闭的
`user_constants=` 选项，以显式生成 `.nv.constant3`；对应回归为
[test_user_constant.py](../tests/asm_construct/test_user_constant.py)。

QMD 自定义 constant buffer 实验扩展了
[target/cblaunch.cu](target/cblaunch.cu) 的 `CB_KERNEL=qmdconst` 路径，并新增
[target/qmdconst_kernel.cu](target/qmdconst_kernel.cu) 与
[CB0_QMD_CUSTOM.md](CB0_QMD_CUSTOM.md)。`CB0_CUSTOM=1` / `CB3_CUSTOM=1`
分别替换 QMD slot 0 / slot 3；默认路径不变。

from-scratch 提交修复了 [target/construct.cu](target/construct.cu) 和
[tools/gen_construct_kernel.py](tools/gen_construct_kernel.py)，记录在
[CB0_FROM_SCRATCH.md](CB0_FROM_SCRATCH.md)。它仍使用 `injectraw` 完成最终
pushbuffer/GPFIFO/doorbell 提交。
