# GB202 的常量缓存在哪里共享？

2026-12-27，RTX 5090，sm_120，驱动 615.71.10，Nsight Compute 2026.3.0。

**LDC 的 IDC 和 LDCU 的 DCC 在 SM 内共享，取指的 ICC 在 TPC 内共享，三条路径的下一层 GCC 在 GPC 内共享。** GCC 未命中后才到设备 L2。相邻 TPC 只要同属一个 GPC，就能互相预热 GCC。跨 GPC 未观察到同一层的热读。

[交互式 170 × 170 实测矩阵](CMEM_SCOPE.html)可下载后在浏览器离线打开，切换路径和排序，点击单元格查看周期或导出 CSV。[计时汇总](CMEM_SCOPE.csv)按硬件位置分组。

| 层级 | 访问 | 可见范围 | 本卡的有效容量与粒度 |
|---|---|---|---|
| IDC · Indexed Constant Cache | LDC | 每 SM | 约 2 KiB，64 B |
| DCC · Data Constant Cache | LDCU | 每 SM | 约 4 KiB，64 B |
| ICC · Instruction Constant Cache | 指令取指 | 每 TPC，本卡每 TPC 有两个 SM | 约 64 KiB，128 B |
| GCC · GPC Constant Cache | 上面三条路径的下一级，L1.5 | 每 GPC，本卡每 GPC 有 14 或 16 个 SM | 常量数据实测约 128 KiB，256 B 覆盖范围 |
| L2 | GCC 的下一级 | 设备范围 | 本实验未测其内部划分 |

名称和连线对应 NCU Memory Chart 及 [NVIDIA Profiling Guide 的 Units 表](https://docs.nvidia.com/nsight-compute/ProfilingGuide/index.html#units)。
容量和粒度来自[单 SM 数据实验](CONSTANT_CACHE_zh.md)、[取指实验](../notes/sm120/icache_topology.md)和下述双 SM 实验。
[后续并发与填充实验](IDC_DCC_GCC_zh.md)显示 IDC、DCC 能同时保有各自的热集和吞吐，GCC 的数据与取指存在双向竞争。GCC 内部的路数划分、标签组织和物理布局仍未定。
这里只测显式 LDC/LDCU 和取指，没有测其他指令的内嵌常量操作数。

## 1. 跨 SM 预热

驱动只读查询 `NV2080_CTRL_CMD_GR_GET_GLOBAL_SM_ORDER` 给出 [170 SM、85 TPC、11 GPC 的逻辑映射](GB202_SM_ORDER.csv)。
GPC 0–2 各有 7 个 TPC，GPC 3–10 各有 8 个。用 `SR_VIRTUALSMID` 与表的行号对应。
SM 0、1 在同一 TPC，SM 22 与它们同 GPC 但不同 TPC，SM 2 在另一个 GPC。
完整矩阵的边界与该表一致，不依赖 CTA 的发射顺序。

[探针](tools/probe_cmem_scope.py)用 CUDA cooperative launch 同时驻留 340 个单线程 CTA。
每 CTA 申请 40 KiB 静态共享内存。每 SM 的两个 CTA 用独立计数器分配预热与复读角色。
每轮开始执行 `CCTL.C.IVALL` 并留 32 条 NOP，用三次独立的全 grid 计数器分别隔开初始化、预热、可选失效和最终读取。
计数器用 STRONG.GPU 原子加与有界轮询。检查每个 SM 恰好有两个角色、读前读后 SM ID 一致，逐一核对预热与复读的值。

每个预热 CTA 读取自己独占的对齐 256 B 块。170 个复读 CTA 按置换分别取其中一个块，
每个块只有一个计时读者。轮换 170 次覆盖全部有向对，重复 7 轮、打乱地址和轮次顺序。
用 CS2R 包住寄存器索引的单次读取，末时钟等待读取屏障，含约 5 周期计时开销。
B/BU 读绑定的 CB3，X/XU 通过 CX 读普通显存。后缀 U 表示 LDCU。

| 预热 → 复读 | 有向对数 | B | BU | X | XU |
|---|---:|---:|---:|---:|---:|
| 同 SM，不同 CTA | 170 | 34 | 23 | 34 | 26 |
| 同 TPC，不同 SM | 170 | 114 | 75 | 114 | 78 |
| 同 GPC，不同 TPC | 2296 | 115 | 76 | 115 | 79 |
| 不同 GPC | 26264 | 397 | 357 | 396 | 361 |
| 无预热对照 | 170 个读者 | 403 | 361 | 397 | 358 |

表内为每对 7 次中位数再按组取 p50，单位为周期。按小于 55、55 至 219、至少 220 周期分三档。
两次独立扫描用种子 42 和 123。每次包括无预热、预热与下述两组失效，共 2,432,360 次单读。
两次所有原始读数均落入各自预期的档位。CSV 与交互图保留种子 42。
冷读指未命中前两档，无法据此判断这一次是否访问 DRAM。

## 2. 单个 SM 执行 CCTL.C.IVALL 的作用范围

每个 SM 先预热独占块的首字。每次只指定一个 SM 的预热 CTA 执行失效并留 32 条 NOP。
同步后，所有 SM 上的第二个 CTA 分别读各自的原字或 +64 B。两种读取分开启动，避免互相填充。
后者位于同一 256 B 块，跳过已热的本地 64 B。依次让 170 个 SM 各自发出失效。

| 相对发出者的位置 | 原字 X / XU | +64 B X / XU |
|---|---:|---:|
| 同 SM | 385 / 351 | 395 / 361 |
| 同 TPC 的另一个 SM | 34 / 26 | 393 / 359 |
| 同 GPC 的其他 TPC | 34 / 26 | 395 / 359 |
| 其他 GPC | 34 / 26 | 116 / 80 |

观测到一次操作同时影响**发出者 SM 的本地常量缓存和所在 GPC 的 GCC**。其他 SM 已有的本地命中仍保留，包括同 TPC 的另一颗 SM。B/BU 也呈现相同分区。未测试该操作对取指的影响。

### 用真实新旧值验证

[在线实验](tools/probe_cmem_scope_live.py)在预热完成后等待 host 将普通显存整块更新，再按指定 SM 集合执行失效。
host 在一条独立 stream 上先写数据再发布 go，最后用 D2H 全量核对。每次 launch 的每个 SM 只复读一个位置。
每种配置、每条路径各跑两批，每批 50 次。[原始计数](CMEM_SCOPE_LIVE.csv)按种子、路径和读者位置拆分。

| 发出失效的 SM | 原字读到新值 | +64 B 读到新值 |
|---|---:|---:|
| 无 | 0 / 34000 | 340 / 34000 |
| 仅 SM 0 | 200 / 34000 | 2800 / 34000 |
| 每 GPC 一个，共 11 个 | 2200 / 34000 | 34000 / 34000 |
| 每 TPC 一个，共 85 个 | 17000 / 34000 | 34000 / 34000 |
| 每 SM 一个，共 170 个 | 34000 / 34000 | 34000 / 34000 |

仅 SM 0 执行时，原字只有它自己更新，+64 B 则整个 GPC 0 的 14 个 SM 都更新。
无失效时的 340 次意外新值均出现在第二批 X 的 +64 B 组。原因未定，缓存驻留不能充当同步保证。
早期一次批测中预热读到了更新值，该批作废。默认流初始化后增加显式同步再启动两个非阻塞流，以上两批均通过初值校验。

**对 supervisor 的影响。** 只让一个服务 SM 广播代次，或每 GPC 执行一次失效，都会留下其他 SM 的本地旧副本。
同一地址在线复用时，应让每个可能保留旧副本且将继续消费的 SM 在写入完成后执行失效并确认。
尚未验证并发填充、迁移、设备端生产者和最短等待，首版仍以不可变版本为基线。

## 3. 两个 SM 是否争用同一份 128 KiB

[容量探针](tools/probe_cmem_capacity.py)在每个 GPC 选一颗主 SM，分别测试独跑、同 TPC、
同 GPC 另一 TPC、另一 GPC。两个参与者各有两个独占的 64 KiB CX 视图，在各自的随机依赖环上
每 256 B 取一个字，每 128 次读取对齐一次进度，计时排除同步。丢弃前 16 窗口，取后 41 窗口的中位数。
每个窗口检查 SM ID 和环终点。[完整 CSV](CMEM_CAPACITY.csv)列出双方的周期。

| 每个 SM 的工作集 | SM 0 独跑 | 与 SM 1 同 TPC | 与 SM 22 同 GPC | 与 SM 2 跨 GPC |
|---|---:|---:|---:|---:|
| 64 KiB | 124.0 | 124.0 | 123.8 | 124.0 |
| 66 KiB | 124.0 | 148.6 | 148.4 | 124.0 |
| 96 KiB | 124.0 | 382.8 | 382.9 | 124.0 |
| 128 KiB | 124.0 | 382.2 | 382.2 | 124.0 |

表为 SM 0 的 CX LDC 每读周期。11 个 GPC、两条 CX 路径、两组种子均在同一处转折。
同 GPC 时，两方各 64 KiB 与独跑相差不到 0.4 周期，各 66 KiB 则主 SM 增加约 24–27 周期。
跨 GPC 各 128 KiB 仍可维持各自独跑平台。这支持每 GPC 约 128 KiB 的常量数据容量。

## 4. 取指路径与 NCU 计数器

[取指探针](tools/probe_icc_scope.py)让两颗 SM 执行同一段或两段地址互斥的 NOP 循环，
每段执行 256 遍。各自独占一个 CTA，第一次计时前会合。另测独跑和跨 GPC。
[周期 CSV](ICC_SCOPE.csv)为 5 次 launch 的中位数。[NCU CSV](CMEM_NCU.csv)另采一次各配置的原始 sum，包含入口与退出。

| 每条路径 | 放置 | 代码 | SM 0 周期/NOP | ICC lookup miss | GCC → L2 取指请求 |
|---|---|---|---:|---:|---:|
| 24 KiB | 同 TPC | 分开 | 2.027 | 866 | 2222 |
| 48 KiB | 同 TPC | 相同 | 2.014 | 916 | 2952 |
| 48 KiB | 同 TPC | 分开 | 2.118 | 5019 | 2952 |
| 48 KiB | 同 GPC 不同 TPC | 分开 | 2.014 | 1826 | 2952 |
| 48 KiB | 跨 GPC | 分开 | 2.014 | 1828 | 2958 |
| 72 KiB | 同 TPC | 分开 | 4.659 | 137480 | 127834 |
| 72 KiB | 同 GPC 不同 TPC | 分开 | 2.727 | 14623 | 27023 |
| 72 KiB | 跨 GPC | 分开 | 2.085 | 5711 | 3157 |

两条 30 KiB 独立路径同 TPC 时为 2.022 周期/NOP，与独跑相同。各 32 KiB 时升至 2.179，
换 TPC 回到 2.021。结合 48 KiB 同址对照，支持每 TPC 共享约 64 KiB ICC。
72 KiB 的两条路径在同 GPC 的不同 TPC 上仍有明显下游压力。不能只用这一点推算指令侧精确容量。

**计数器校验。** 16 节点的 7296 次数据读取中，X 的 IDC/DCC 请求为 7297/3，XU 为 1/7299，
额外请求来自入口。8 视图、256 B 步长、13440 次依赖读取，工作集从 128 KiB 增至 256 KiB 时，
GCC → L2 常量请求在 X 上从 524 增至 13440，在 XU 上从 530 增至 13440。

**纠正旧笔记的 GCC 解释。** NCU 2026.3 的 `--query-metrics --chip gb202` 明确将
`gcc__cache_requests_type_instruction_lookup_miss_tag_hit` 定义为标签命中、数据未命中。
名称里的 `lookup_miss` 是 GCC 自身的数据未命中。上表同 TPC 的两段 72 KiB 代码有
127600 次这种事件，同时有 127834 次发往 L2 的取指请求。两种事件不必一一对应。
[旧笔记](../notes/sm120/icache_topology.md)里 1 MiB 循环的大量 tag hit 无法证明指令常驻 GCC。

## 复现

从仓库根目录运行。映射查询复用当前进程 CUDA 创建的 subdevice，结构来自本机 615.71.10 的
`ctrl2080gr.h`。换设备请重取映射。脚本针对 170 SM 的 GB202。绑定路径依赖工作树中的
`user_constants` 汇编器扩展。只测普通显存可传 `--paths X XU`。

```bash
export CUDA_VISIBLE_DEVICES=0
d=$(mktemp -d)
cc -Wall -Wextra -Werror -shared -fPIC launchprobe/tools/gr_rate_preload.c -ldl -o "$d/order.so"
LAUNCHPROBE_SM_ORDER=1 LD_PRELOAD="$d/order.so" python3 -c 'from assembler.runner import _shared_ctx; _shared_ctx()' > "$d/order.csv"
t=launchprobe/tools
python3 "$t/probe_cmem_scope.py" --order "$d/order.csv" --matrix "$d/pairs.csv" > "$d/scope.csv"
python3 "$t/probe_cmem_capacity.py" --order "$d/order.csv" --all-gpcs > "$d/capacity.csv"
for seed in 42 123; do
  python3 "$t/probe_cmem_scope_live.py" --order "$d/order.csv" --seed "$seed" --repeat 50 > "$d/live-$seed.csv"
done
python3 "$t/probe_icc_scope.py" --order "$d/order.csv" > "$d/icc.csv"
```

前两项另用 `--seed 123` 复核。在线结果合并时保留一个表头。
如会话有性能计数器权限，可对独立的短基准采集。不要对 host 握手探针做 profiler 重放。

```bash
metrics=$(head -1 launchprobe/CMEM_NCU.csv | cut -d, -f7-)
/usr/local/cuda-13.4/bin/ncu --config-file off --target-processes application-only \
  --devices 0 --clock-control none --null-stdin --page raw --csv --metrics "$metrics" \
  /usr/bin/python3 -IB launchprobe/tools/profile_cmem_scope.py > "$d/raw.csv"
python3 launchprobe/tools/profile_cmem_scope.py --extract "$d/raw.csv" > "$d/ncu.csv"
```
