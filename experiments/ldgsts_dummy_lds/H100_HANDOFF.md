# 交接任务 · H100 上验证 LDGSTS 同址错序

主实验已完成，见 [H100 结果](H100_RESULTS.md)。以下保留原交接步骤。

## 核心问题

在 Modal H100 上复现 [5090 的同线程 WAW 和 WAR](CORRECTNESS.md)。重点看只把第一条 dummy LDS 换成 NOP、剩两条时是否仍会出错。H100 与 GB202 的 LSU 准入容量不同，编译器都插三条，故不要预设阈值与容量成比例。计时背景见 [QUEUES.md](QUEUES.md)，[假说](HYPOTHESIS.md)尚未证实。

## 首选复现实验

在仓库根目录执行以下准备步骤。使用本地 CUDA 13.4 编译，在远端只加载 sm_90 cubin。先看仓库 AGENTS.md，如需手写 SASS 先读 ASSEMBLER_MANUAL.md。

```sh
export PATH="$HOME/miniconda3/envs/blkw/bin:/usr/local/cuda-13.4/bin:$PATH"
cd experiments/ldgsts_dummy_lds
ptxas --version
sed 's/^\.target sm_120/.target sm_90/' overwrite.ptx >/tmp/overwrite90.ptx
ptxas -arch=sm_90 /tmp/overwrite90.ptx -o /tmp/overwrite90.cubin
cuobjdump -sass /tmp/overwrite90.cubin
```

1. 以 [patch_order.py](patch_order.py) 的 ptx、build、run 为模板。对每个变体同时改 PTX target 和 ptxas 的 arch。确认实际有 16 条压力 LDS、同址访问、连续三条 D（fence 组四条）、LDGSTS、LDGDEPBAR 和 DEPBAR.LE。检查 H100 的编码和调度位再原位替换。每组只编译一次，逐条替换前缀，反汇编比对所有变体，记录未改 cubin 的 SHA256。
2. 参考 [remote.py](remote.py) 单独建 Modal 脚本，只需上传 runner.py、测量代码和本地构建的 cubin，镜像装 NumPy。替换本地 5090 设备断言，记录真实 H100 型号和驱动。先小规模跑原版对照。勿把 sm_120 的 descriptor、共享内存窗口或加载参数假设直接套到 H100。
3. 主扫描为 128 线程 × 1024 CTA，目标 stride 128 B，64 轮，轮换配置顺序。再做 stride 16 B、16 轮。每组测 waw、read、war 和 fence，每轮保留 0 到 3 条 D（fence 到 4）。压力区独立，目标槽每线程独占，保持 wait_all 和最后的 CTA 同步。绝不能让两次未等待的 cp.async 覆盖同址。
4. 用原 CSV 格式保存每轮坏线程数、x/y 各自错误数、非本线程 O/G 结果数和首例。记录每种配置有错的 launch 数，留存首轮失败缓冲区到本地临时目录供复核。O 为 0x11000000 + 全局线程号，G 为 0xa5000000 + 4 × CTA 内线程号。waw 和 fence 期待 (G,G)，read 和 war 期待 (O,G)。read 在压力前已写 O 并同步，可隔离 WAR。
5. 未修改对照出错、出现第三种值、超时或驱动报错时先排查地址、输出覆盖、反汇编和依赖。若所有配置都对，核查压力是否保留及目标 stride，必要时加重压力，额外实验独立列出。未触发只能说明这批样本未观测到。
6. 交付独立脚本、patch_order_sm90_128.csv、patch_order_sm90_16.csv 和 H100_RESULTS.md。写明复现命令、版本、分母、失败样本和结论边界。不要覆盖 5090 文件。不要把自然运行的 ptxas 正确性与手工去掉规避指令后的错误混淆。

若时间允许，可按 [correctness.py](correctness.py) 加 SHFL、长 stall NOP、显式等待旧 LDS 写记分牌等对照。先完成原位替换，避免把手写调度差异带入主结论。
