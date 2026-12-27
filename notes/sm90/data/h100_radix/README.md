# H100 寄存器 radix 计数和共享内存原子对照

<!-- notes-status -->
**Status:** active<br>
**Evidence:** sm90-silicon<br>
**Tier confidence:** high<br>
**Last verified:** 2026-12-28<br>
**Probe:** [SASS 生成与分析](../../../../tests/asm_construct/probe_h100_radix.py) · [Modal 入口](../../../../tools/modal_h100_radix.py)

## Conclusion

单 CTA、256 线程时，从寄存器里的有序 16-bit key 提取高 3 bit，生成 one-hot，再累加局部反向 CDF，BMMA、BGMMA RS 和 SR 分别需要约 0.76、0.78、0.83 SM cycles/32 keys。独立地址、无 bank 冲突的 shared atomic 计数为 1.00。两者工作量不同。原子地址已准备好，所得计数已在 shared memory 中。二值矩阵方案还需归约局部结果，实际 Top-2048 还要筛选候选和回收索引。未计入原始 score 的加载、浮点排序键转换或完整 Top-K。

### 逐条和连续发射

下表使用 [timing.tar.xz](timing.tar.xz) 中的 `timing_h100`，驱动返回 NVIDIA H100 80GB HBM3。Modal 指定 H100 的第一次纯指令扫描实际分配到 NVIDIA H200，单独保留在 `timing`，119 个 cubin 与 H100 重跑逐字节一致。该归档的其他批次均为 H100。

| N | RS 单条窗口 | SR 单条窗口 | RS 稳态周期/条 | SR 稳态周期/条 |
|---:|---:|---:|---:|---:|
| 8 | 44 | 52 | 13 | 25 |
| 16 | 48 | 56 | 13 | 25 |
| 32 | 56 | 64 | 16 | 25 |
| 64 | 72 | 80 | 32 | 32 |
| 128 | 104 | 112 | 64 | 64 |

单条窗口含读钟和 DEPBAR。多条共用同一累加器，只在末条提交 gsb0。每 CTA 1 或 2 个 warpgroup 的稳态斜率相同。所测点符合 RS `max(13,N/2)`、SR `max(25,N/2)`。后缀 z 为 LBO=0，zz 为 LBO=SBO=0。所测零步长没有缩短稳态间隔。纯指令计时用全 1 操作数，不能用于判断重复地址是否节约 SMEM 带宽。

`bm` 扫描 BMMA.168256.AND.POPC。每 SMSP 一个 warp 时，同一累加器的 stall 1–8 均算错，9–11 通过，分别为 9–11 cycles。两个 warp/SMSP 时 stall 7–11 通过，SM 总吞吐折算到每 SMSP 约 6 cycles/条。将 2、4、8 组独立累加器轮换，stall 1 即可在单 warp/SMSP 达到 6 cycles/条。多链检查首链第一字和末链最后一字。没有将错误链的时间列为有效吞吐，也没有直接测量 RF 端口使用率。

### 真实阈值模板和编码

`cdf_final` 用恒定的寄存器 key 重复测编码、累加和等待。每 8 或 16 位存放一个 one-hot。模板对第 j 档使用低 j 位为零、其余位为一的掩码，因此 AND+POPC 统计 digit ≥ j 的人数。RS 的 8 列或 SR 每个 warp 的 16 行提供阈值。SR 3-bit 只取其中八行，另外八行重复。SR 的四个 warp 分别提供完整 B，RS 共用一个 B。3-bit 每四个 key 用 2 SHF、2 LOP3、2 PRMT，4-bit 每两个 key 用 4 SHF、1 PRMT。每轮 BGMMA 都 ARRIVE 和等待，BMMA 在最后一次读结果前留出 16 个 NOP。

| 3/4-bit 局部 CDF | 每 128 线程每轮 key 数 | 128 线程 cycles/32 | 256 线程 cycles/32 |
|---|---:|---:|---:|
| BMMA 3-bit | 2048 | 0.906 | 0.756 |
| RS N8 3-bit | 2048 | 1.422 | 0.783 |
| SR N32 3-bit | 4096 | 1.242 | 0.829 |
| SR N64 3-bit | 8192 | 1.059 | 0.829 |
| SR N32 4-bit | 2048 | 2.234 | 1.377 |
| SR N64 4-bit | 4096 | 1.867 | 1.376 |

`encode` 是全 1 模板对照，统计总人数，含第三个 warpgroup。`base` 使用每 lane 固定地址、相邻线程步长 1、2、4 个字，地址互异。ATOMS.POPC.INC.32 和 ATOMS.ADD RZ 均约为 1、2、4 cycles/32 更新。后者在 256 线程时为 1.008、2.001、4.002。独立 SCATTER.THREAD.U8.U4_H0 轮换 16 个目的，约 0.50 cycles/warp instruction/SM。该数只含一次路由。

### 时间口径和读回

每个 cubin 单 CTA 连续运行 12 次，计时去掉首轮。每轮取各 warp lane 0 的最晚结束减最早开始，然后取中位数。两点差分除以轮数差和 128 线程组数。矩阵链 16→128，编码 2→16，原子和 SCATTER 32→256，另有中间长度。纯 BMMA 的 128 线程组每轮发出四条 warp 指令。每 32 个数的周期除数为上表第二列除以 32，原子和 SCATTER 为 4。每个线程的四个 64 位字依次为开始、发射结束、等待结束和两个 32 位检查字。原子在 BAR 和 LDS 读回后结束，BMMA 末尾用固定 NOP，斜率消去固定成本。每次保留所有 warp 首 lane，末次另保留全部线程。`cdf_final` 末次还逐字检查全部 C，36 组均通过。

[废弃的计时对照](rejected_store.tar.xz)保留调试用 `cdf_verified`。该版的时钟 STG 后立即复用 R6:R7 计算 C 的写回地址，发生时钟记录损坏。最终版改用独立 R18:R19。废弃数据不参与统计。

## BMMA operand reuse

[复用探针](../../../../tests/asm_construct/probe_h100_bmma_reuse.py)和[原始计时、读回与 cubin](bmma_reuse.tar.xz)覆盖三个 H100 批次，`bmr1`、`bmr2`、`bmr4` 分别对应 `reuse`、`schedule`、`sweep`，共 256 个用例通过。另存的 `bmr3` 是 Modal 分配的 H200，56 个 cubin 与 `bmr4` 逐字节相同，插入位置扫描得到相同斜率。下表只用 H100。

固定阈值放在 R28:R29，A 每块重新生成。汇编调度字段末位 1、2、3 分别标记 A、B、A+B。下面是循环体中累加到已有 C 的一条指令，nvdisasm 将 B 打印为 `R28.reuse.COL`。

```sass
BMMA.168256.AND.POPC {R64,R65,R66,R67}, {R48,R49,R50,R51}.ROW, {R28,R29}.COL, {R64,R65,R66,R67}, UPT;[7:7:{}:1:0:2]
```

### 独立指令对照

每 SMSP 一个 warp，轮换四条累加链。表中为一条 BMMA 加所列独立指令的整组周期，取 32→128 组的斜率。A 和 B 分别固定或在 6 和 8 组寄存器间轮换，输入位模式均为全 1。每个 `mask` 只改变复用位。

| A / B | 每条 BMMA 后的指令 | 无 | A | B | A+B |
|---|---|---:|---:|---:|---:|
| 轮换 / 固定 | 无 | 6 | 6 | 6 | 6 |
| 轮换 / 固定 | 1 FFMA | 10 | 10 | 7 | 7 |
| 轮换 / 固定 | 2 FFMA | 12 | 12 | 9 | 9 |
| 轮换 / 固定 | 1 IADD3 | 10 | — | 7 | — |
| 轮换 / 固定 | 2 IADD3 | 11 | — | 8 | — |
| 轮换 / 固定 | 2 MOV | 6.5 | — | 6.5 | — |
| 轮换 / 轮换 | 2 FFMA | 12 | 12 | 12 | 12 |
| 固定 / 轮换 | 2 FFMA | 12 | 6.5 | 12 | 6.5 |

三个源寄存器的指令与 BMMA 交错时收益明显。结果与复用缓解读端口争用相符。没有直接测量 RF 流量、缓存容量或命中率。

### 3-bit CDF 的调度

每块 128 线程处理 2048 个 key，表内周期已除以 128 线程组数，再除以 64 即得 cycles/32 keys。每轮检查每个 warp 首 lane 的两个结果字，末轮检查所有线程的全部 C。

| 调度 | 128 线程无复用 | 128 线程 B 复用 | 256 线程无复用 | 256 线程 B 复用 |
|---|---:|---:|---:|---:|
| 原版 `cdf` | 58 | 58 | 48.250 | 48.250 |
| 四块编码后连发四条 `burst` | 53.250 | 53.250 | 50.844 | 50.094 |
| 重复同一输入 `pipe`，第 4 条 SHF 后 | 51 | 49 | 50.438 | 48.438 |
| 变输入 `sweep`，第 4 或 6 条指令后 | 51 | 49 | 50.958 | 48.958 |
| 第 8 或 16 条后 | 49 | 49 | 48.958 | 48.958 |
| 第 10 条后 | 51 | 51 | 50.958 | 50.958 |
| 第 12 或 14 条后 | 53 | 51 | 52.958 | 50.958 |

`cdf` 保留原来的 NOP 和 BMMA stall 4。额外给 PRMT 的固定 R16 查表源加复用，无论 B 是否复用都没有变化。用例名中加 8 表示启用该 PRMT 选项。`burst` 的四条链在计时结束后合并。`pipe` 和 `sweep` 将上一块的 BMMA 插入下一块的 8 SHF、8 LOP3、8 PRMT 之间，稳态去掉 NOP，BMMA stall 1。最后一块单独收尾。`sweep` 按线程编号扰动 key，四块循环。`pipe` 和 `burst` 用 4→20 块差分，另两种用 4→16 块。

单 warpgroup 优先把 BMMA 放在 8 条 SHF 之后，保留 B 复用便于提前到第 4 或 6 条。最佳 49 周期折合 0.766 cycles/32，单靠调度也能达到。两个 warpgroup 时原版已达 0.754。这里仍然只测寄存器编码和局部计数。

离线复核和可选的 Modal 重跑命令如下。最后一行会启动三个付费任务。

```bash
d=$(mktemp -d)
tar -xJf notes/sm90/data/h100_radix/bmma_reuse.tar.xz -C "$d"
python3 tests/asm_construct/probe_h100_bmma_reuse.py "$d"/bmr{1,2,3,4}
for s in reuse schedule sweep; do modal run tools/modal_h100_radix.py --folder "$d/$s" --suite "$s"; done
```

## SR 与 semu 的差异

[functional.tar.xz](functional.tar.xz) 的 `functional` 含三个 nvcc RS 随机、偏斜、全相同分数样本和四个 SASS SR 单次样本。RS 全部通过。SR N32/4-bit、N64/4-bit、N64/3-bit 分别有 128、512、128 个错误字，N32/3-bit 通过。归档中的 w8、w16 表示 one-hot 位数。`control` 中 same 与相应首测 cubin、参数和输入完全相同。32 个对照各运行 12 次。所有 39 个样本的 CPU 期望值均通过 semu precise 和 mechanism。每次 H100 功能读回均保留，重复启动复用输出缓冲区。

| 插入位置或输入 | N64 3-bit 错误启动 | N64 4-bit 错误启动 |
|---|---:|---:|
| same 原始 | 5/12 | 2/12 |
| prebar 在 ARRIVE 前 BAR.SYNC | 0/12 | 0/12 |
| prepad 在 ARRIVE 前 24 个 stall 8 NOP | 1/12 | 0/12 |
| latearrive 在 ARRIVE 后、BGMMA 前相同填充 | 0/12 | 0/12 |
| postpad 在 DEPBAR 后填充 | 6/12 | 2/12 |
| both 前置填充和 BAR，后置填充 | 0/12 | 0/12 |
| prepacked 直接加载 one-hot | 1/12 | 1/12 |
| prepackedbar 直接加载并加前置 BAR | 1/12 | 2/12 |

N32 对照 192 次未复现。N64 的不同 warp 使用不同数据。已知错误随启动变化，后置等待没有消除问题，前置 BAR 也没有覆盖所有输入路径。尚不能归因于某个确切采样时刻。建议在 semu 中首先复核 SR 的逐 warp 操作数读取和 ARRIVE 的时序。不能把失败读回替换成新的确定性参考值。

## 复现

在仓库根目录运行，以下命令只使用本地文件。

```bash
d=$(mktemp -d)
for f in functional timing; do tar -xJf notes/sm90/data/h100_radix/$f.tar.xz -C "$d"; done
python3 tests/asm_construct/probe_h100_radix.py "$d"/{functional,control,timing_h100,bm,base,encode,cdf_final}
python3 semu/tools/triton_replay.py --cli semu/build-rel/cli/semu --mode precise --mode mechanism "$d/control"
```

每个目录的 h100.json 以 case 名为键，device 为驱动设备名，output 是末次输出的十六进制。功能用例 samples 为每次输出的十六进制列表，单次样本只看 output。功能目录含 kernel.cubin、launch.json、initial.bin、expected.bin 和源文件。将实际 output 与 expected.bin 中 segments[0] 的切片比较。Modal 端按参数顺序为两个缓冲区单独分配显存。计时用例只有一个全零输出缓冲区，长度为 output 解码后的字节数。所有计时 cubin 都可由探针生成。

以下命令会启动付费 H100 任务。检查输出设备名，使用新目录。将 suite 改为 timing、bm、encode 或 base 可运行其他扫描。

```bash
modal run tools/modal_h100_radix.py --folder "$d/new_cdf" --suite cdf
mkdir "$d/repeat"
cp -r "$d/control/sr64w8_key16_same" "$d/repeat/"
modal run tools/modal_h100_radix.py --folder "$d/repeat" --copies 12
```
