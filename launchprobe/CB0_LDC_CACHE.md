# 运行中的 `__constant__` 覆写：LDC 与 `CCTL.C.IVALL`

2026-12-26，RTX 5090，驱动 615.71.10，CUDA 13.1（V13.1.115）。
本实验回答：`cuModuleGetGlobal` / QMD CB3 指向的 VA 是否真的是
`LDC c[0x3]` 读取的后备缓冲区，而不只是地址相同的一份旁路副本。

**结论：是。** 同一个 kernel 先用 `LDC.64 c[0x3]` 读到初值并置 ready；host
随后通过 API VA 覆写缓冲区；kernel 等待 go 后再次执行 `LDC.64 c[0x3]`：

- 不执行 cache 失效：第二次 LDC 仍读旧值。
- 执行 `CCTL.C.IVALL`：第二次 LDC 读到 host 写入的新值。
- 执行 `CCTL.U.IVALL` 或默认 `CCTL.IVALL`（D cache）：仍读旧值。
- 所有模式下 host 直接 D2H 都读到已更新的新字节。

因此，API VA 确实承载 LDC 使用的数据，且 `LDC c[0x3]` 的缓存需要 constant
cache selector（`.C`）失效。`CCTL.C.IVALL` 在本序列中是必要且充分的；更大的
物理 cache 层级或最短等待周期没有由本实验确定。

## Kernel 与握手

[`tools/probe_ldc_live.py`](tools/probe_ldc_live.py) 用仓库 assembler
显式编码 SASS；没有使用 experimental auto scheduler。每次模块都有 16 B
`.nv.constant3` 对象 `alias_const`。

核心序列：

```sass
LDCU.64 {UR4,UR5}, #spec_const(SLOT_DEFAULT_CDESC);[0:7:{}:1:0]
LDC.64 {R6,R7}, #param(out);[1:7:{}:1:0]
LDC.64 {R2,R3}, #param(ctl);[2:7:{}:1:0]

LDC.64 {R8,R9}, c[0x3][RZ];[3:7:{}:1:0]
LDC.64 {R10,R11}, c[0x3][RZ+0x8];[4:7:{}:1:0]
STG.E.64.STRONG.GPU desc[{UR4,UR5}][{R6,R7}+0x0], {R8,R9};...
STG.E.64.STRONG.GPU desc[{UR4,UR5}][{R6,R7}+0x8], {R10,R11};...
STG.E.STRONG.GPU desc[{UR4,UR5}][{R2,R3}+0x0], ready;...

#def_label(wait_go)
LDG.E.STRONG.GPU R12, desc[{UR4,UR5}][{R2,R3}+0x4];...
ISETP.EQ.AND P0, PT, R12, RZ, PT;...
@P0 BRA #label(wait_go);...

CCTL.C.IVALL;                  // mode=c; omitted or changed in controls
32 × NOP

LDC.64 {R14,R15}, c[0x3][RZ];[3:7:{}:1:0]
LDC.64 {R16,R17}, c[0x3][RZ+0x8];[4:7:{}:1:0]
STG.E.64.STRONG.GPU desc[{UR4,UR5}][{R6,R7}+0x10], {R14,R15};...
STG.E.64.STRONG.GPU desc[{UR4,UR5}][{R6,R7}+0x18], {R16,R17};...
STG.E.STRONG.GPU desc[{UR4,UR5}][{R2,R3}+0x8], done;...
EXIT;
```

实际编码经 `cuobjdump` 与 `tools/decode_cctl.py` 双重确认：

```text
LDC.64 R14, c[0x3][RZ]
LDC.64 R16, c[0x3][0x8]
CCTL.C.IVALL    lo=0x00000000ff00798f hi=0x000fca0002008000
```

Host 先用异步 D2H 轮询 ready；随后在独立 control stream 上：

1. `cuMemcpyHtoDAsync(uc_va, updated, 16)`；
2. 写 `go=1`；
3. 等待 control stream 完成；
4. 轮询 done。

Kernel 在别的 non-blocking stream 上运行。`go`/ready/done 都使用
`LDG/STG.E.STRONG.GPU`；没有 `cuCtxSynchronize` 等待 parked kernel。

## 模式矩阵

初值为：

```text
11111111 22222222 33333333 44444444
```

Host 覆写为：

```text
deadbeef cafebabe 13579bdf 2468ace0
```

| mode | kernel 复读前的操作 | 同 launch 第二次 LDC | D2H 直接读取 API VA |
|---|---|---|---|
| `none` | 无 | 仍为初值 | 新值 |
| `c` | `CCTL.C.IVALL` | **新值** | 新值 |
| `u` | `CCTL.U.IVALL` | 仍为初值 | 新值 |
| `d` | 默认 `CCTL.IVALL` | 仍为初值 | 新值 |

最终批次为 5 个独立进程，每进程顺序执行 4 个新模块，共 20/20：

```text
mode=none  0x11111111... after 0x11111111... direct 0xdeadbeef... STALE
mode=c     0x11111111... after 0xdeadbeef... direct 0xdeadbeef... FRESH
mode=u     0x11111111... after 0x11111111... direct 0xdeadbeef... STALE
mode=d     0x11111111... after 0x11111111... direct 0xdeadbeef... STALE
```

同一进程中 5 次 `--repeat` 也得到相同 20/20 分类。没有超时或 CUDA fault。

## 因果意义

`none` 控制同样证明“不是没改进去”：

- host 的 API VA 上确有新数据；
- 第一次 LDC 已经把旧值带入 constant cache；
- 不失效时，同 kernel 的第二次 LDC 继续返回旧值；
- 只加 `CCTL.C.IVALL`，第二次 LDC 就返回新值。

如果 API VA 只是同一内容的另一个副本，host 写它不会随着 `.C` cache 失效改变
LDC 的结果。若 LDC 每次直接读后备内存，则 `none` 也会看到新值。两种替代解释都与
矩阵不符，因此该 VA 就是 `LDC c[0x3]` 读取路径使用的缓冲区。

## Assembler 支持与复现

`assemble(..., user_constants={"name": bytes})` 现在可显式输出
`.nv.constant3`；sm_100/sm_103/sm_120 同时输出
`.nv.merc.nv.constant.user` alias section。默认不改变既有 cubin。
[`tests/asm_construct/test_user_constant.py`](../tests/asm_construct/test_user_constant.py)
覆盖 ELF section、`cuModuleGetGlobal` 和手写 LDC 读值。

```bash
CUDA_VISIBLE_DEVICES=GPU-... \
python3 launchprobe/tools/probe_ldc_live.py \
    --modes none,c,u,d --repeat 5 --timeout 5
```

预期退出码为 0；每行必须匹配 `expected=...`。本实验没有修改驱动或固件，
也没有把离线解码地址、手工提交或重放交给 CUDA；所有 host 更新都使用
`cuModuleGetGlobal` 返回的 VA。
