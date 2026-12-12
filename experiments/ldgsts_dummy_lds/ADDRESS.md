# 地址为什么会影响错序

[源指针扫描](PIPELINE.md)中平移源指针也移动了前面的 LDG。将两者分开后，最有解释力的观察是，**只平移 LDG、固定 LDGSTS 就能把大批半 warp 错误变成整 warp 错误**。删掉占位让早先 shared 访问和拷贝写入有了竞争机会，源数据的分批就绪或分批仲裁会决定竞争的结果。下文都是 GB202 实测，内部时序是推测。

## 只移动前置 LDG

[warp_warm.csv](warp_warm.csv) 固定 LDGSTS、目标槽、压力 LDS 和所有控制位。每个 CTA 的四个 warp 按 16 B 间距各取 32 个 4 B 字，合计覆盖连续 2 KiB 范围内的 128 个位置。前置 LDG.E.STRONG.SYS 也按此方式取数，结果不用，只改变它的全局起点。已核对反汇编，运行时偏移参数只参与 LDG 地址计算。以下均为删光占位，合并 waw 和 read 两种顺序、256 和 768 B 两种起点。每行 262,144 个 warp 样本。

| LDG 相对 LDGSTS 偏移 | 全部 32 lane 错 | 部分 lane 错 |
|---:|---:|---:|
| 0 B | 25,384 | 20,964 |
| 256 B | 28,152 | 36,604 |
| 512 B | 47,388 | 14,729 |
| 1024 B | 70,296 | 12,471 |
| 1536 B | 78,646 | 6,027 |
| 2048 B | 54,758 | 99 |

具体看源起点 256 B 的 warp 0。偏移为零时，恰好高半错 5,282 次，恰好低半错 0 次。只给 LDG 的地址加 256 B 后，低半地址离开 LDG 覆盖范围，高半仍在，恰好高半错 59 次，恰好低半错 5,687 次。保持三条 dummy LDS 时全部通过。

这里的“预热”只代表提前发出 LDG。没有测到它对每个 sector 的命中、填充或失效状态。所有 CTA 共享同一份只读源，脱离 LDG 覆盖并不保证冷 miss。单纯用 L1 命中更快来解释还缺乏证据。

## 排除固定 warp 偏好

[warp_sources.csv](warp_sources.csv) 使用和 [lane_xor.csv](lane_xor.csv) 相同的参数化 cubin，前置 LDG 保持固定。将 CTA 内线程号 t 到拷贝源的映射改为 16 × (t XOR key)。key 取 0、16、…、112，位 5、6 交换 warp，位 4 交换半 warp。全 CTA 的源地址集合和每个线程的 shared 地址保持不变。

按源分成四个连续的 512 B 窗口。只看首尾两个窗口（编号 0 和 3），删光占位且恰好一个半 warp 出错时，起点 256 B 主要是窗口内上半地址出错，起点 768 B 主要是下半地址出错。这个按源地址选半的事后规则符合 160,677/160,678 个样本，包括交换两个半 warp 的情况。这里的分母已排除整 warp 错、其他掩码和中间两个窗口。它不能预测是否出错。

对照原始扫描，同一段地址交给不同 warp 时会改变结果，原因之一是源区间里的相对位置也随之改变。固定整个区间再交换 warp，主要规律跟着源窗口走。两个起点相差 512 B，窗口内两半的选择对调，符合地址 bit 9 关联的交错服务，也可能来自更高位参与的映射，不能据此确认物理通道数量。

## 只改 warp 0 的 LDGSTS

[warp_move.csv](warp_move.csv) 固定所有前置 LDG，仅令每个 CTA 的 warp 0 对拷贝源增加偏移。起点 256 B、删光占位时，warp 1 恰好低半错 / 高半错的次数由 140 / 187 变为加 2048 B 后的 1,358 / 2。起点 768 B 时从 67 / 321 变为 0 / 1,863。warp 1 自己指令与地址不变。改动同时改变了 warp 0 与预热的重叠和多 warp 请求组合，无法区分具体是哪一级共享资源导致。不能仅凭单个 warp 的地址或 bank conflict 数推算其错误率。

## 一个可能的时序模型

设 S(i) 为早先普通 shared 指令对 lane i 的地址实际取值或写入的时刻，C(i) 为后发 LDGSTS 的写入生效时刻。若有机会发生 C(i) < S(i)，原先的 LDS 会读到新值，原先的 STS 会覆盖新值。一个模型可以同时解释两种错误。时间变量也可以理解为同址操作在硬件中最终决定先后次序的时刻。

- 占位不足时，压力产生的旧 shared 请求尚未完全排空，拷贝的某些片段可能已经可写。没有占位时整 warp 都有机会越过，留两条时往往只剩靠后的少数 lane 还来不及完成。
- 假设全局侧按地址成组产生可写片段。较早的片段越过普通操作，较晚的片段保持顺序，错误掩码就会显出源行或多个源行组合的边界。前置 LDG 和其他 warp 可以改变分组之间的相对先后。若各组就绪时刻接近，整 warp 同对或同错就更常见。
- shared 侧也有顺序。即使某组数据先就绪，若它对应的普通操作已经完成，仍然不会出错。这能容纳留两条时 XOR 置换不再简单跟随最后一条源行的反例。

尚未直接测量这些时刻。相同现象也可能由顺序追踪或转发粒度造成。数据支持源侧分组参与错序，无法证明 512 B 是物理写回事务，也没有证明跨 launch 的四周期来自地址 bit 9。

## 复现

[脚本](warp_sources.py)每种顺序和布局跑 16 轮，每轮 1024 个 CTA、每 CTA 四个 warp。CSV 中 delta 单位是 16 B，shift 单位是字节。汇总合并 waw 和 read，low16 和 high16 只统计恰好该半 warp 出错。每种模式均有保留 0–3 条占位的对照，三个扫描的未改版均无错误。

```sh
export PATH="$HOME/miniconda3/envs/blkw/bin:/usr/local/cuda-13.4/bin:$PATH"
cd experiments/ldgsts_dummy_lds
python warp_sources.py --summary
python warp_sources.py --move --summary
python warp_sources.py --warm --summary
python warp_sources.py --output /tmp/warp_sources.csv
python warp_sources.py --move --output /tmp/warp_move.csv
python warp_sources.py --warm --output /tmp/warp_warm.csv
```
