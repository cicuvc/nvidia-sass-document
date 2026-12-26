# 直接通过 D2H / LDG 读取 `__constant__` 背后的 GPU VA

2026-12-26，RTX 5090，驱动 615.71.10，CUDA 13.1（V13.1.115）。
[`target/constalias.cu`](target/constalias.cu) 与
[`target/constalias_kernel.cu`](target/constalias_kernel.cu) 验证了用户
`__constant__` 的 GPU 虚拟地址能否通过非 LDC 路径直接读取。

**结论：可以。** 在本平台与本次普通 CUDA Driver API 路径中，
`cuModuleGetGlobal("alias_const")` 返回的 VA 正是 QMD CB3 描述符绑定的 VA，
它既能被 copy engine 的 `cuMemcpyDtoH` 读取，也能被 kernel 的显式
`ld.global.u32`（SASS `LDG.E`）读取。更新该 VA 后，两条路径都立即读到新值。

这确认的是 **GPU 虚拟地址/映射**，不是 HBM 物理地址。CUDA 将指针报告为
`CU_MEMORYTYPE_DEVICE`，但这仍属于驱动抽象，不能单独证明物理页一定在显存颗粒中。

## 同一 launch 的三路读取

kernel 同时执行：

- 四条显式内联 PTX `ld.global.u32`，访问作为参数传入的 VA；
- 编译器生成的 `LDCU.128 c[0x3][URZ]`，正常读取 `alias_const`；
- host 先将该 VA 通过 `cuMemcpyDtoH` 回读到主机。

反汇编确认显式全局路径实际是 `LDG.E`，没有退化为 LDC：

```text
/*0040*/ LDCU.128 UR8, c[0x3][URZ]
/*0050*/ LDG.E R2,  desc[UR4][R2.64]
/*0060*/ LDG.E R6,  desc[UR4][R20.64+0x4]
/*0070*/ LDG.E R8,  desc[UR4][R20.64+0x8]
/*0080*/ LDG.E R10, desc[UR4][R20.64+0xc]
```

VA 只来自 `cuModuleGetGlobal`，没有把离线 QMD 解码值或手工推算地址回传给
CUDA。目标程序对四个字逐一检查：

```text
module_loaded alias_const=0x7febc9000000 size=16
pointer_memory_type=2
address_range=0x7febc9000000 size=16
d2h_initial=OK ldg_initial=OK d2h_updated=OK ldg_updated=OK
```

这里 `CU_MEMORYTYPE_DEVICE = 2`，`cuMemGetAddressRange` 也把该 VA 报告为一个
从符号地址起始的 16 B device range。随后用 `cuMemcpyHtoD` 从
`{0x11111111, 0x22222222, 0x33333333, 0x44444444}` 更新为
`{0xdeadbeef, 0xcafebabe, 0x13579bdf, 0x2468ace0}`；D2H、LDG 和 LDCU 三路均
得到精确的新值。

相同最终版本还运行了第二次独立进程并启用只读抓包，结果相同：

```text
module_loaded alias_const=0x7f8651000000 size=16
pointer_memory_type=2
address_range=0x7f8651000000 size=16
d2h_initial=OK ldg_initial=OK d2h_updated=OK ldg_updated=OK
```

两个进程的 VA 不同，说明它是每次上下文/模块加载时由驱动决定的动态 GPU VA，
不是固定地址。

## 与 QMD CB3 对齐

第二次运行的 trace 中，两次 `ldg_probe` launch 的最后一个 QMD 都把 slot 3
指向同一个 VA：

```text
symbol VA                 = 0x7f8651000000
QMD +0xc0                 = 0x19440000
QMD +0xc4                 = 0x000801fe
decoded CB3 VA            = 0x7f8651000000
decoded CB3 size          = 0x10
CB3 valid bit (+0xe8[12]) = 1
```

更新前后 CB3 `lo/hi/valid` 完全不变；同两次 launch 的 CB0 参数区则分别从
`0x7f865a280000` 移动到 `0x7f865a290000`。因此该实验直接回答了：

- 怎样定位：普通路径用 `cuModuleGetGlobal`；提交层可用 QMD CB3
  `+0xc0/+0xc4` 与 valid `+0xe8[12]`，两者在本机上逐位相等。
- 怎样直接读：`cuMemcpyDtoH(symbol_va, ..., 16)` 或把该 VA 作为普通 device
  pointer 传给 kernel，用 `ld.global.u32` / `LDG.E`。
- 读到什么：与同 launch 的 `LDCU.128 c[0x3]` 完全相同的 4 个字；更新后也一致。

## 复现

```bash
cd launchprobe
nvcc -arch=sm_120 -O2 -cubin -o /tmp/constalias.cubin \
    target/constalias_kernel.cu
nvcc -arch=sm_120 -O2 -o /tmp/constalias target/constalias.cu -lcuda
CUDA_VISIBLE_DEVICES=GPU-... timeout 30s \
    /tmp/constalias /tmp/constalias.cubin
```

正常退出码为 0，末行必须是四个 `OK`。需要核对 QMD 时再按
[`CB0_HANDOFF.md`](CB0_HANDOFF.md) 的只读 tracer 命令运行，并在捕获段中按
QMD 5.0 constant-buffer 数组定义解码 slot 3。

## 边界

- 直接 `ld.global` 访问 `__constant__` 后端在本机/本驱动上成立；这不应当被当作
  跨架构、跨驱动版本或 CUDA API 文档所保证的可移植行为。
- `cuPointerGetAttribute` 返回 `CU_MEMORYTYPE_DEVICE` 只确认 CUDA 的地址空间
  分类。实际物理页是否位于显存颗粒、其物理地址和 SM 内部转换仍未解决。
- 本次没有对 QMD 解码地址执行手工提交或重放；所有主机访问都使用
  `cuModuleGetGlobal` 返回的 API VA。

后续[运行中覆写实验](CB0_LDC_CACHE.md)进一步证明该 VA 就是 `LDC c[0x3]` 使用的
后备缓冲区：不失效时同 kernel 的第二次 LDC 保持旧值，而
`CCTL.C.IVALL` 后读到 host 新写入的值；`CCTL.U` 与默认 D-cache 失效均不生效。
