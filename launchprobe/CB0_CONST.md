# GB202：CB0 参数与用户 `__constant__` 的区分

2026-12-26，RTX 5090，驱动 615.71.10，CUDA 13.1（V13.1.115）。
[`target/constprobe.cu`](target/constprobe.cu) 用普通 CUDA Driver API 明确分出
模块加载、符号更新和两次 kernel launch 四个阶段；
[`target/constprobe_kernel.cu`](target/constprobe_kernel.cu) 编译为被测 cubin。
4 个独立进程全部通过，共 8 次 kernel 回读。

只使用 CUDA API 返回的地址：`cuModuleGetGlobal` 返回 `user_const` 的 16 B 符号
地址，`cuMemcpyHtoD` 只写这个 API 返回值。离线检查不打开 CUDA context，也不跟随
trace 中任何地址。

## 结论

**在本次 sm_120 / QMD 5.0 普通 launch 中，kernel 参数走 CB0（`c[0x0]`），用户
`__constant__` 走 CB3（`c[0x3]`），二者由 QMD 中不同的 constant-buffer 槽绑定。**

| 对象 | cubin | SASS | QMD 绑定 |
|---|---|---|---|
| kernel 参数 | `.nv.constant0.const_probe`，参数基址 `0x380`，总长 `0x14` | `c[0x0][0x380/0x388/0x390]` | slot 0：`+0xa8/+0xac` |
| 用户常量 | `.nv.constant3`，`user_const` 16 B | `LDCU.128 UR8, c[0x3][URZ]` | slot 3：`+0xc0/+0xc4`，valid 位 `+0xe8[12]` |

这里的 slot 编号直接由 QMD 5.0 的 constant-buffer 数组定义解释：slot `i` 的描述符
位于 `+0xa8+8*i`，地址字段 51 bit（64 B 粒度），大小字段 13 bit（16 B 粒度），
valid 位为 QMD bit `1856+4*i`。

4/4 个进程中：

- slot 3 解码出的地址都等于 `cuModuleGetGlobal("user_const")` 返回的 VA，
  描述符大小均为 `0x10`，valid=1。
- `cuMemcpyHtoD(user_const, updated, 16)` 前后，slot 3 的 `lo/hi/valid` 不变；
  更新直接覆写同一 VA，不修改 QMD 绑定。
- 两次 launch 的 slot 0 地址分别等于同段 896 B CB0 镜像的 DMA 目标，大小均为
  `0x3a0 = align16(896 + 20)`，valid=1。
- GPU 回读在更新前精确等于 `.nv.constant3` 初始 16 B，更新后精确等于新的 16 B；
  两次 launch 各自的 CB0 参数标记也保持正确。

## 四个阶段

本次所有进程的 GPFIFO 段序号相同：

| 阶段 | 日志标记区间 | 段 seq | 观察到的事件 |
|---|---|---:|---|
| 模块加载 | `module load begin` .. `end` | 264 | 16 B inline DMA 把 `.nv.constant3` 初始值写到 `user_const` VA |
| 初始 launch | `launch initial` .. `update begin` | 270 | QMD 同时绑定 CB0 参数区与 CB3 `user_const` |
| 符号更新 | `update begin` .. `end` | 272 | `cuMemcpyHtoD` 向同一 `user_const` VA 写 16 B 更新值 |
| 更新后 launch | `launch updated` .. `done` | 273 | QMD 的 CB3 描述符保持不变，kernel 读到新值 |

模块加载和显式更新使用同一提交形态：

```text
0x188 x2  destination = user_const VA
0x180 x2  logical size = (16, 1)
0x1b0 x1
0x1b4 x4  inline payload = 16 B
```

这解释了为什么显式更新无需新建 QMD：driver 先写入该 constant-buffer VA，后续
launch 的 QMD 再把这个 VA 绑定到 CB3。

## 实际 SASS

`const_probe(uint64_t *out, uint64_t param64, uint32_t param32)`：

```text
LDC.64   c[0x0][0x380]        output pointer（kernel 参数）
LDC.64   c[0x0][0x388]        param64
LDCU     c[0x0][0x390]        param32
LDCU.128 c[0x3][URZ]          user_const[0..3]
```

`c[0x0][0x37c]` 是 ABI 帧/栈指针，`c[0x0][0x358]` 是默认 cache descriptor，均不是
用户参数。`.nv.constant0.const_probe` 大小为 `0x394`，即参数基址 `0x380` 加 20 B
参数区；`.nv.constant3` 与符号 `user_const` 的大小均为 16 B。

## 四个独立进程

| 进程 | `user_const` API VA | CB3 `+0xc0` | CB3 `+0xc4` | CB0 初始 launch | CB0 更新后 launch |
|---:|---|---|---|---|---|
| 0 | `0x7f68f7000000` | `0xa3dc0000` | `0x000801fd` | `0x7f68fe280000` | `0x7f68fe290000` |
| 1 | `0x7f233f000000` | `0x8cfc0000` | `0x000801fc` | `0x7f2346280000` | `0x7f2346290000` |
| 2 | `0x7f14fd000000` | `0x53f40000` | `0x000801fc` | `0x7f1506280000` | `0x7f1506290000` |
| 3 | `0x7f50c3000000` | `0x430c0000` | `0x000801fd` | `0x7f50ca280000` | `0x7f50ca290000` |

汇总：

```text
n=4 direct_phase_order=4 symbol_write_target_matched=4
cb3_qmd_matched=4 qmd_cb3_unchanged=4 readback_matched=4
```

原始抓包暂存 `/tmp/cb0-const-batch.vq8oXo9Q`，不进入 Git。离线检查脚本为
[`tools/check_cb0_const.py`](tools/check_cb0_const.py)，它同时核对 ELF
symbol→section、KPARAM、SASS load、日志阶段顺序、16 B 写目标、QMD CB0/CB3
描述符和 GPU 回读。

## 适用范围

- 结论针对 RTX 5090 / GB202、驱动 615.71.10、CUDA 13.1 和本次普通 Driver API
  路径；没有运行旧的手工 QMD 提交路径。
- 旧 sm_90 `cubin_elf` 笔记对 bank 3 的分类与本结果一致，但本次另外确认了
  sm_120 QMD 的 slot 3 描述符位置和更新阶段行为。
- 这仍不证明 `user_const` 与 CB0 参数区的物理页归属或 SM 内部转换关系。

后续[直接读取实验](CB0_ALIAS.md)进一步确认：同一 CB3 VA 可通过
`cuMemcpyDtoH` 和 kernel `LDG.E` 直接读取，更新前后均与 `LDCU c[0x3]` 一致；
实际物理页归属仍未确定。
