# SM90 功能对照 · 2026-12-27

<!-- notes-status -->
**Status:** active
**Evidence:** sm90-silicon
**Tier confidence:** high<br>
**Last verified:** 2026-12-27<br>
**Probe:** `semu/tools/h800/`, `semu/tests/h800_replay.py`<br>
**Open items:** [真机验证缺口](../../../../semu/docs/H800.md#仍需真机验证)<br>
**Audit:** `tools/notes_audit.py`

[controls.json.xz](controls.json.xz) 保存 H800 诊断通道上单卡运行的 13 个批次。
设备提供方确认物理型号为 H800 SXM5。归档保留驱动返回的 OEM 名称 NVIDIA L20Y。
CUDA Driver API 报告 9.0、132 个 SM、ECC 开启。
实际执行 SM90a cubin。每项一次启动。未进行时钟、性能计数器或错误路径采样。
[验证报告](../../../../semu/docs/H800.md)列出每项用途、假设和证据边界。

[torch-sm90.json](torch-sm90.json) 是单独的离线静态清单，来自本地 PyTorch 算子库。
它保存库的版本和摘要，以及各 SM90 变体的静态出现次数。没有保存指令正文或宿主路径。
用 [`--inventory`](../../../../semu/docs/H800.md#按算子库排查缺口) 将其与真机样本的 CPU 回放取交集。

## 文件结构

XZ 压缩的 JSON，`version=1`。载入时检查索引、每块数据的 SHA-256、启动限制及保护区。
13 个批次的配置数依次为 47、24、64、54、39、5、14、4、2、14、2、8、3。

- `batches` 记录任务 ID、采集时基准版本、设备字段、脚本及有效载荷摘要和有序用例名。
  构建时的基准为 `247c4a8`，包含尚未提交的本次采集工具。复核以脚本、cubin、
  输入和结果的摘要为准。保留的字段不包含训练任务、凭据或诊断队列的原始响应。
- `cases` 保存 280 个用例的参数和设备返回的完整内存映像摘要 `image`。保护区、
  未写输入也参加比较。TMA 的描述符地址在回传前还原为映像内偏移。`reference`
  和 `fast` 是发射前本地参考和默认 SIMD 性能模式的摘要。后者用来复查采集时的输出。
  不同 CPU 后端的 NaN 位型允许按[逐字段对照规则](../../../../semu/docs/H800.md)变化。
  9 个 `meta.origin=semu` 用例
  用精确模式预测数值，再与独立设备读回比较。其余用例有独立期望值。
- `blobs` 用 SHA-256 索引 Base64 数据。`initial` 是输入，`code` 是原始 cubin 摘要，
  `replay` 是归档 cubin 的索引。234 个不同的 cubin 中，36 个在 DWARF
  `.debug_line` 中带宿主目录，归档只覆盖这些路径并保持长度。其他节逐字节核对。
- 81 个 `raw=true` 的用例还以 `image` 索引完整读回。包括 49 个命名屏障、
  14 个异步访存、8 个普通算子、4 个 DMMA、3 个算术、2 个浮点和 1 个半精度矩阵用例。
  其余 199 个只保留诊断进程对完整读回计算的 SHA-256。所有结果都与采集前的参考摘要一致。

从仓库根目录读出 1,024 线程用例中 31 个 warp 到达后的屏障状态。

```bash
python3 - <<'PY'
import struct
from semu.tools.h800.evidence import load
batches, cases, blobs = load()
for mode in ("ARV", "SCAN"):
    c = cases["barrier/full-" + mode]
    base = c["launch"]["segments"][0][0]
    words = struct.unpack_from("<1024I", blobs[c["image"]], base)
    print(mode, {hex(word) for word in words})
PY
```

ARV 返回 `0x8203e01f`，SCAN 返回 `0x9203e01f`。其余快照顺序见 `meta.reads`。

## 离线复核

```bash
python3 semu/tests/h800_replay.py --cli semu/build-rel/cli/semu
python3 -m semu.tools.h800.evidence --out /tmp/new-controls.json.xz \
    --result /path/to/pack-a /path/to/result-a.json \
    --result /path/to/pack-b /path/to/result-b.json
```

第二条命令只在重新归档时使用。每个 `--result` 接受原打包目录和一份
`diagnostic result` 的本地 JSON 文件。分批发射的同一目录可以重复指定。
归档前拒绝失败、截断、用例缺失、来源不符或摘要不一致的结果。
