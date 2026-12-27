# B200 实测数据 · 2026-12-27

<!-- notes-status -->
**Status:** active
**Evidence:** sm100-silicon
**Tier confidence:** high<br>
**Last verified:** 2026-12-27<br>
**Probe:** `semu/tools/b200/collect.py`, `semu/tools/b200/evidence.py`<br>
**Open items:** 见[命名屏障分析](../../arch/b200_named_barrier.md)<br>
**Audit:** `tools/notes_audit.py`

一张 148 SM 的 NVIDIA B200，计算能力 10.0，ECC 开启，驱动 610.57.04，
CUDA Driver API 返回 13030。计时来自同一 CTA 内的时钟差，无 NCU 逐 PC 归因。
原始主包使用 `5ccae19`，包和各次采集的 SHA-256 在每个文件的首行。

| 文件 | 配置 | 有输出的启动 | 内容 |
|---|---:|---:|---|
| [b200](b200.jsonl.gz) | 1993 | 28525 | 主采集，350 个逐字节对照、1643 个计时配置 |
| [confirm](confirm.jsonl.gz) | 28 | 896 | 14 种 X 的普通及延迟阻塞复测，每种组合 32 次 |
| [extra-service](extra-service.jsonl.gz) | 40 | 320 | B2R 读数流，1、2、4、5、8 个 warp |
| [burst](burst.jsonl.gz) | 44 | 352 | 只在每批 B2R 前后读时钟，区分发射耗时和等待全部返回的耗时 |
| [scale-map](scale-map.jsonl.gz) | 42 | 84 | 逐个标记 SFA、SFB 的 CTA 和分区、lane、列和字节 |
| [scale-follow](scale-follow.jsonl.gz) | 33 | 99 | 6 个修正输入和 27 个较宽 N 的预测，全部命中 |
| [faults](faults.jsonl.gz) | 8 | 3 | 独立进程。另有 5 例在 cuCtxSynchronize 得到 CUDA 715 |
| [post-smoke](post-smoke.jsonl.gz) | 7 | 7 | 隔离组之后用全新上下文复查，全部匹配 |

## 如何读取

每个 gzip 文件包含逐行 JSON。首行保存设备信息和来源，其余每行是一个配置。
`code`、`initial` 是 cubin 和输入内存映像的 SHA-256，`images` 是各次启动后
完整映像的 SHA-256，含输入区及两侧保护字节。`lanes` 保留每个 B2R 读数的所有线程，
对应 `meta.reads` 的顺序，写入前逐次核对相同。`trials` 记录每次计时观测，
相对时钟按 32 位回绕处理。`gaps` 是观察 warp 连续读钟的差，`words` 是跨轮样本。
多 warp 读取的 `peer_start` 和 `peer_gaps` 按 warp 1 起的顺序保存相对 warp 0 的
首个时钟和各自的完整间隔。详见[命名屏障分析](../../arch/b200_named_barrier.md)。
双 CTA MXFP8 的 `output` 单独标识 D 的摘要，偏离原始对照的 D 字节另存为十六进制
`data`。保留原始名称，方便核对旧包和修正后的回放。

- 主包 344 个逐字节对照通过，6 个双 CTA MXFP8 输出不同。另有 3 个计时配置
  相对 GB202 的发射顺序有变化。原包的 `prediction` 是测量前的预测。
- scale-map 有 6 次全 1 输入对照和 36 次指数标记。所有启动用常数 32 作为基线。
  其中 35 个标记配置偏离基线，另一个选择到偏移 0。按推导出的分区布局回放时
  42 个配置都能复现。scale-follow 使用先验预测生成参考。
- faults 中的 `unexpected_success` 是同一 PC 的分歧 SYNC。原包预期 719，
  实际辅助 warp 依次读到 `0x80201b01`、`0x80200501`，最后读到零。

从配套的原始包和日志可重新生成精简文件。输出路径必须尚不存在。

```bash
python3 -m semu.tools.b200.evidence semu-b200.pyz b200.jsonl /tmp/b200.jsonl.gz
python3 - <<'PY'
from pathlib import Path
from semu.tools.b200.evidence import load
rows = load(Path("notes/sm100/data/b200/b200.jsonl.gz"))
print(rows["issue/umov_64-1"]["trials"][0])
PY
```

主日志、confirm、faults 和 post-smoke 共用主包。其余日志使用各自同名的 pyz。
采集流程、重新生成校验和 CPU 对照见[实验手册](../../../../semu/docs/B200.md)。
