# SM90 稀疏元数据与两条 2:4 矩阵链路

<!-- notes-status -->
**Status:** active
**Evidence:** sm90-silicon
**Tier confidence:** high<br>
**Last verified:** 2026-12-27<br>
**Probe:** `semu/tests/sparse_metadata.py`, `semu/tests/h100_smoke.py --metadata`<br>
**Open items:** 尚未确认编译器或库的实际选用条件<br>
**Audit:** `tools/notes_audit.py`

## Conclusion

在 H100 上，[GENMETADATA](../../instr/genmetadata.md) 按值从四个元素中选两个，
[GATHER](../../instr/gather.md) 用索引抽取数据。[SPMETADATA](../../instr/spmetadata.md)
和 [SCATTER.SP](../../instr/scatter.md) 接受同一组源索引和掩码，分别生成规范位置和
压缩值。把对应的值与位置交给 `HMMA.SP` 和 `IMMA.SP`，各有 256 个累加结果与
独立稠密乘法逐位一致。实验使用手写 SASS。[库扫描](../../../../semu/docs/MATRIX.md)
尚未在所查二进制中找到四条辅助指令的实例。

[原始数据](controls.json.xz)保存每次成功运行的 cubin、启动参数、初始缓冲区和真机读回。
数据按 SHA-256 去重，使用 [evidence.load](../../../../semu/tools/h800/evidence.py) 读取。
`batches[0]` 是通过 Modal 指定 H100 的十个单 CTA 功能核，未查询更细的板型。
`batches[1]` 是 H800 SXM5 的两次单 CTA 复核，保留诊断 ID、脚本及批次摘要和设备属性。
驱动 API 12090 报告 NVIDIA L20Y、CC 9.0、132 个 SM，L20Y 是 OEM 名称。
两机交集的代码、输入、启动布局和读回逐字节相同。H800 上只执行已验证的两个
`fields` 正例。没有测量时序或竞争窗口。

## 单指令读回

| H100 样本 | 线程 | 目标指令 | 32 位输出 | 覆盖内容 |
|---|---:|---:|---:|---|
| `genmetadata/roles` | 32 | 24 | 768 | 逐个改变源、旧目的、顺序和向量基址 |
| `genmetadata/order` | 768 | 56 | 43,008 | 七个格式、四个函数、两种排序。四值集合的全部四元组、浮点正负零和随机位型 |
| `genmetadata/float` | 1,024 | 24 | 24,576 | 32 个 16 位特殊值的全部有序对 `(x,y,y,x)`，含非正规数、无穷和 NaN |
| `genmetadata/fields` | 64 | 164 | 10,496 | 68 种合法格式、索引宽度、组数和 SEQ 组合，含奇数起点与末端向量 |
| `spmetadata/roles` | 32 | 12 | 384 | 掩码、旧目的、保留位、重复索引 |
| `spmetadata/pairs` | 512 | 90 | 46,080 | 0–15 有序对的两种排布、三种 lane 分组和全部合法掩码 |
| `spmetadata/fields` | 64 | 132 | 8,448 | 25 种模式、元素宽度和索引切片组合，含末端向量 |
| `column` | 64 | 33 | 2,112 | CTA 为 `1×64×1`，X 坐标恒零。另测谓词、源目的别名和 RZ |
| 合计 | | | **135,872** | GENMETADATA 79,872 个，SPMETADATA 56,000 个 |

共 247 个不同的 GENMETADATA 目标字和 234 个 SPMETADATA 目标字。`column`
使用 `threadIdx.y < 19` 生成 P0，表中含谓词关闭时的 448 个旧目的字。
H800 复核 18,944 个结果。每个线程另存四个输入对照字，表中不重复计入。
各次单指令观测先将 R11 复制到 R12，再将结果写入独立平面。
输入、输出地址和保护区均与被测指令的计算结果无关。

## 两条矩阵链路

每条链路用两个满 warp，回读 R8 到 R18 和 R28 到 R31。四个输入对照、七个中间量
和四个累加器分别占一个输出平面。小整数输入使 FP16 乘法与 FP32 加法均可精确表示。
稠密参考直接按矩阵坐标计算，不使用模拟器的稀疏解码逻辑。

### FP16

`chain/fp16` 从原始四元组独立生成两组结果。

1. `GENMETADATA.MAXABS.F16.U2.1G` 输出按位置排序的 4 位元数据，交给 `GATHER.16.U2.1G`。
2. `GENMETADATA.MAXABS.F16.U8.1G.SORTIDX` 按比较值排序，交给 `GATHER.16.U8.1G`。
   `SPMETADATA.THREAD.U16.U8_H0` 和 `SCATTER.THREAD.U16.U8_H0.SP` 再按位置重排。
   两条指令都启用前两个源，向量编号为零。

第一个 lane 输入 `(1,-4,-2,3)`。第一条路径直接得到 `0xd` 和 `0x4200c400`。
第二条先得到 `0x0103` 和 `0xc4004200`，重排后与第一条一致。
64 个 lane 中有 23 个的中间数据顺序发生变化，最终 64 对值与位置全部匹配。
第一个 warp 覆盖四个值的全部 24 种排列，第二个包含绝对值相同的正负数。
选择器 0 的 `HMMA.SP.16832.F32` 消费第二条路径的结果。

### INT8

`chain/int8` 穷举 0–7 的 64 个有序索引对。`SCATTER.SP` 以零为底，
重复时取第一个源的值。`SPMETADATA` 生成两个四元组的规范位置。
同一对源另经两次普通 `SCATTER` 写出八字节稠密行片段，再用这对规范位置做
`GATHER.8.U2.2G`，64 个压缩字都与 `SCATTER.SP` 相同。
在稠密行上直接运行 `GENMETADATA.MAXABS.S8.U2.2G` 则有 56 个位置字节不同，
原因是它会对空槽中的零排序。`IMMA.SP.16864.S8.S8` 使用前一组对应的压缩字和规范位置。

两个核都通过两次 `SHFL.BFLY` 合并四个 lane 的元数据，A 的第 8–15 行重复第 0–7 行，
K 的后半段也重复前半段。这样的构造检验了数据与位置的对应关系。更一般的元数据
lane 布局另见[矩阵测试](../../../../semu/tests/matrix_fragments.py)。

## 复现

从仓库根目录运行。`--out` 可省略，指定时应使用新目录。

```bash
python3 semu/tests/sparse_metadata.py --cli semu/build-rel/cli/semu --out /tmp/semu-sm90-metadata
python3 semu/tests/sparse_metadata.py --cli semu/build-rel/cli/semu --sweep
```

常规回放检查归档摘要，从单指令机器字解出字段，独立编码，再以严格依赖检查
重建各核。两个矩阵核直接从源代码和确定性输入重建。完整 cubin、初始状态、布局、
Python 期望与真机读回逐一核对，再比较精确、性能和机制模式。机制模式启用
`--hazards=trap` 并检查竞争报告。
可查阅 [GENMETADATA 参考](../../../../tools/decode_genmetadata.py)、
[SPMETADATA 参考](../../../../tools/decode_spmetadata.py) 和
[共用解释器](../../../../semu/src/interpreter/common/register_permute.cpp)。

`--sweep` 仅在 CPU 上执行。固定调度、寄存器和谓词后，解码器检查 4,194,304 种
字段取值。4,152,520 种非法组合只解码。合法组合包含 30,992 种 GENMETADATA
和 10,792 种 SPMETADATA，分别使用 32 个和 256 个输入，每模式共 3,754,496 个
结果字。另穷举 U4、S4 各 65,536 种四元组和八种函数与排序组合，按 4G
打包为 262,144 个结果字。这些是 CPU 模型间的交叉检查。

[H100 入口](../../../../semu/tests/h100_smoke.py)的 `--metadata` 选择表中八项和两个矩阵核。
[H800 打包工具](../../../../semu/tools/h800/build.py)的 `--suite metadata` 仅重建
两个已验证的 `fields` 正例，打包本身不访问 GPU。

## History / retracted hypotheses

首版 FP16 组合核把四字累加器放在 R28–R31，显式声明 32 个寄存器，在独立 H100
上返回 CUDA 715。只将声明增至 40，指令段逐字节相同，运行通过。归档只含成功版本。
这和汇编器分配器为最高寄存器预留两个位置的做法相符。semu 的三模式在声明为
32 时也能运行，此项分配边界仍未建模。实验没有扫描触发阈值。
