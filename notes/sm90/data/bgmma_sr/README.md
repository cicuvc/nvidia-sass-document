# SM90 SR BGMMA 的 ARRIVE 间隔与寄存器 B 采样

<!-- notes-status -->
**Status:** active
**Evidence:** sm90-silicon
**Tier confidence:** high<br>
**Last verified:** 2026-12-28<br>
**Probe:** `semu/tests/bgmma_sr.py`, `semu/tests/bgmma_radix.py`<br>
**Open items:** 近距离的物理读端口时序、启动时寄存器残值来源及其他 GMMA 形式<br>
**Audit:** `tools/notes_audit.py`

## Conclusion

对手写的 `BGMMA.64x{32,64}x256.AND.POPC` SR，紧邻的
`WARPGROUP.ARRIVE` 应给后继至少 6 拍。归档中的 5 拍允许该组首个
warp 提前读取其他 warp 尚未写完的 B。保留原有的源等待和结果等待。

```diff
-WARPGROUP.ARRIVE;[7:7:{3}:5:1]
+WARPGROUP.ARRIVE;[7:7:{3}:6:1]
```

[SM90 延迟表](../../../../sm_90_latencies.txt#L386-L391)把 ARRIVE 列为
`GMMA_SCOREBOARD` 的写者、BGMMA 列为读者，给出 6 拍 RAW 间隔。
[WGMMA 的两类计分板](../../arch/wgmma.md)分管操作数栅栏与提交组。
`{3}` 只等待本 warp 的普通 SB3。算完再等 `WARPGROUP.DEPBAR.LE gsb0,0`
可以保护结果使用，无法补救一次已经发生的过早取数。

## 单 CTA 对照

[探针源码和逐字检查](../../../../semu/tests/bgmma_sr.py)在同一 CTA 中构造
8 个循环阈值行。每个 warp 的每个 B 寄存器先写入 `0x80808080`，
经 `BAR.SYNC` 后按序改写为 `0x01010101 << warp_id`。选中的 warp 在第
7 个寄存器写完后执行 `NANOSLEEP 0x800`，其他 warp 继续。另有提前或推迟
暂停位置、逆序写入、额外填充和屏障对照。所有地址、旧值和新值都确定。
读回包含每个 lane 的全部 C 以及运算后的全部 B。

每个 warp 提供自己 16 行带的 B。每个连续寄存器对负责 8 列，两个字分别提供
128 个 K 位。阈值高于新 one-hot 位时，两个字都更新得到 0，一个字仍旧得到 16，
两个字仍旧得到 32。这样能定位到单个 GPR，即使两条路径最终读回的 B 完全一致。

| 设备与对照 | 旧值所在位置 |
| --- | --- |
| H100，5 拍，推迟 warp 1、2 或 3 | 只影响该 warp 的行带。正序写 7 个字后暂停，R23–R31 仍旧 |
| H100，5 拍，逆序写 7 个字再暂停 | R16–R24 仍旧，错误随写入顺序反向移动 |
| H100，5 拍，只推迟 warp 0 | 全部为新值 |
| H100，5 拍，只让 warp 0 先走 | 其余三个行带都读到各自未更新的后缀 |
| H100，5 拍，N32 或 N64 只剩一个字待写 | 末 8 列只有一个 K 半区仍旧 |
| H100，5 拍，最后一次写后加 BAR，或在 ARRIVE 后插 W8 NOP | 全部为新值 |
| H100，5 拍，结果等待后加 24 条 W8 NOP | 仍然读到旧值 |
| H100，6 或 8 拍，同类进度差 | 全部为新值 |
| H200，两个 warpgroup，5 拍，推迟 warp 4 或 6 | 推迟 4 时无误，推迟 6 时只有 6 的行带读到旧值 |
| H200，同样推迟 6，改为 6 拍或再做一次有 6 拍保护的乘法 | 最终结果全部为新值 |

[H100 读回](h100.json.xz)保存 36 个 128 线程对照各 2 次，
[H200 读回](h200.json.xz)保存 4 个 256 线程对照各 2 次。
两个文件的 `skew` 字段按探针名记录 cubin 和初始镜像 SHA-256，
`samples` 逐次保存输出缓冲区的完整十六进制字节。H100 的 10 个和 H200 的
1 个对照在两次启动中都出现旧值，所有对照最终读回的 B 均为新值。
两次启动只检验构造的可重复性，不能估计实际算子的故障概率。

## Top-K 归档

semu 默认使用随分支保存的 [SR 回放数据](radix_sr.tar.xz)。其中包含 36 个 SR
用例和全部 388 次 H100 读回，覆盖 32 个短间隔用例及 4 个在 ARRIVE 后填充的对照。
每例保留原始 cubin、启动参数、输入与 CPU 参考，32 个短间隔用例另保留修正调度所需的
`probe.sass`。两份 `h100.json` 仅选取名称以 `sr` 开头的记录，读回顺序不变。

原始 Top-K 归档 `functional.tar.xz` 的 SHA-256 为
`60620c3356e6c3c1fb8ea930305ea61e564d9ef5c953240314bd2e65999477fc`。
39 个用例共 391 次 H100 读回。3 个 RS 和 4 个在 ARRIVE 后填充的 SR 对照没有
短间隔，其余 32 个 SR 都用了紧邻的 5 拍。24 次异常涉及 46 个 warp、18,029 个
32 位字。同一个 cubin 和输入会出现多种结果。

[离线重放](../../../../semu/tests/bgmma_radix.py)从默认发射轨迹取得首个 warp
的 BGMMA 时刻和各次 B 写回时刻。依次延迟 LDG，使每个候选写回刚好错过采样。
分别匹配各 warp 的整段输出后，再用三个独立延迟同时执行。得到的延迟是一组能重现
读回的条件，不能从中反推出硬件的实际 LDG 延迟。

- 现场编码的 19 次异常涉及 36 个 warp、10,880 个错误字。PRMT 之前的原始 key
  就是可验证的旧值。保持原 cubin、输入和入口状态，仅调整各 warp 的 LDG
  返回延迟即可逐字重现。例如 `sr64w8_key16_same` 第 0 次的四个 warp 分别读到
  16、7、6、11 个新 B 字。模拟中给 warp 1、2、3 分别增加 245、275、125 拍即可复现。
- 预打包的 5 次异常涉及 10 个 warp、7,149 个错误字。R16–R19 的旧值由阈值构造
  决定，原 cubin 的已知部分全部吻合。R20–R31 在 LDG 前没有定义。仅在额外的
  CPU 对照中，将这些字预置为下一个 warp 同位置的数据，warp 3 回绕到 0，
  可复现全部 5 次读回。不同位串可能有相同的 AND+POPC，实际残值和来源仍未知。
  semu 不会自动这样初始化寄存器。`prepackedbar` 的 BAR 位于 LDG 后，
  但 SB3 的等待在随后的 ARRIVE，迟到的 warp 仍可能有未返回的 LDG。

将 32 个短间隔用例的 ARRIVE 改为 6 拍，每份 cubin 仅一个字节不同。用相同的
延迟组合重放，全部异常消失。另在 H100 上复测 8 个改动后的用例，包括四种
`same`、N64 两种 `prepacked` 和两种 `prepackedbar`，每个 6 次，48/48 正确。
[H100 文件](h100.json.xz)的 `corrected` 字段保存了这些读回。

## 复现

在仓库根目录执行。以下命令只使用本分支的数据。`--emit-w6` 可选，指定一个尚不存在的
输出目录。若要额外回放 3 个 RS 用例，给第二条命令加上 `--archive /path/to/functional.tar.xz`。
两种输入都会验证 24 次 SR 异常，导出同样的 32 份 W6 用例。

```sh
python3 semu/tests/bgmma_sr.py --cli semu/build-rel/cli/semu
python3 semu/tests/bgmma_radix.py --cli semu/build-rel/cli/semu \
    --verbose --emit-w6 /tmp/radix-w6
python3 semu/tools/triton_replay.py --cli semu/build-rel/cli/semu \
    --mode precise --mode fast --mode mechanism --hazards trap /tmp/radix-w6
```

## Open questions

- 取数可能跨多个物理时钟。[机制模型](../../../../semu/docs/MECHANISM.md)在组首
  warp 发射时采样尚未到达的 B，未测出逐寄存器读端口的精确时间。
- 仍需分别验证其他形状、条件执行、RS、SS 和其他 GMMA 指令的短间隔行为。
  当前证据不足以把这条旧值规则推广到这些形式。
