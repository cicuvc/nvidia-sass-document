# sm_120 指令描述 v2 首轮验收缺口

**结论：目录生成和原生样本编码回归通过；逐指令语义验收尚未通过。** 本文记录基于 `1b4c847` 工作树生成的首轮产物。二轮修复应改作者源、生成规则或校验器，再重新生成目录。[设计契约](../../../schema/README.md) · [首轮覆盖报告](generated/coverage.md)

| 已复验项目 | 首轮结果 |
|---|---|
| class 对账与结构 | 1414/1414 条，标准 Draft 2020-12 校验通过 |
| 可复现生成 | 临时目录重新生成的 4 个产物与交付版本逐字节一致 |
| 原生语料 | 155 个 sm_120 cubin、553 个函数、25,792 条指令的 128 位编码一致，命中 267 个不同 class |

## 待修复的语义问题

以下反例均来自首轮验收。从仓库根目录运行 `python3 tools/check_variant_catalog_v2.py --bind '…'` 可查看单条指令的绑定结果。下列方括号为复现用控制字。

| 编号 | 输入和首轮行为 | 二轮通过条件 |
|---|---|---|
| G1 · 动态 predicate 掩码 | `R2P PR,R0,R2;[7:7:{}:5:1]` 只报告可能写 P0–P2。生成器在没有立即数掩码槽时使用 `scoreboard.none`，其数值 7 恰好是低三位掩码。UR2UP 的寄存器掩码形式有同样问题。 | 未知运行时掩码覆盖所有可能被写的 P0–P6 或 UP0–UP6，保留部分写和对掩码寄存器的读。用后续读取 P6/UP6 检查依赖边，同时用立即数掩码检查能精确缩小写集合。[效果生成](../../../../tools/variant_catalog_v2.py#L823) |
| G2 · 间接跳转后继 | `@P0 BRXU {UR6,UR7}, 0x0;[7:7:{}:5:1]` 只有 indirect 边。当前校验器也要求间接跳转只有这一类边。P0 为假的执行组可能落入下一条指令。 | 在提供合法间接目标后，带谓词样例保留 taken 和 fallthrough 两条可能路径；用无条件形式作对照。增加一条仅在 fallthrough 路径上需要 wait 的测试，以检验后继是否真的参与分析。[后继生成](../../../../tools/variant_catalog_v2.py#L1209) · [现有检查](../../../../tools/check_variant_catalog_v2.py#L725) |
| G3a · 访存宽度 | `LDG.E.U8 R0,desc[{UR4,UR5}][{R2,R3}];[2:7:{}:4:0]` 报告读取 4 字节。pilot 用目的寄存器宽度 `IDEST_SIZE` 计算内存字节数。 | 该绑定报告读取 1 字节、写一个 32-bit GPR。至少用 U16 和 32-bit 形式交叉检查两种宽度。[LDG pilot](author/pilot-overrides.json#L248) |
| G3b · 内存序 | `STG.E.STRONG.GPU desc[{UR4,UR5}][{R2,R3}],R1;[7:0:{}:5:0]` 的 memory.order 为 weak。`make_memory` 在 FORMAT 外层检查 sem，遗漏已绑定的语义槽。 | 强序和弱序对照样例按各自修饰符绑定，GPU scope 单独核对；覆盖通用生成路径以及已有 pilot 覆盖的路径。[访存生成](../../../../tools/variant_catalog_v2.py#L927) |
| G3c · 本地内存访问 | `LDL R7,[R2];[1:7:{}:5:0]` 的 memory 为空，effects 却标为 known。当前目录的 4 个 LDL 和 4 个 STL class 均无访存记录。 | LDL/STL 分别报告 local load/store，绑定地址来源和访问宽度。对有副作用但尚未覆盖的变体，覆盖报告能指出缺失规则。 |
| G4 · 最小发射间距 | 全部 1414 条记录的 timing.issue_min 都依赖 `input.issue_spacing`。全部源 class 已有 `MIN_WAIT_NEEDED`，现有求解器使用 `max(1, MIN_WAIT_NEEDED)`。首轮 4 条 DEPBAR 同时声明 schedule 已知、无需输入。 | 恢复有来源的逐变体下界；对照现有求解器覆盖原值为 0、1 和大于 1 的情况。重新计算 schedule 状态，并检查其依赖的表达式是否仍需调用方输入。RAW/WAR/WAW 的跨指令间距继续按对应延迟表查询。[v2 生成](../../../../tools/variant_catalog_v2.py#L1500) · [现有求解器](../../../sass_dependencies.py#L53) |

## 待补强的验证

1. **控制字段与编码条件。** 首轮在内存副本中同时把 `ffma__RIR_RIR.controls.claims.dst_wr_sb` 改为固定 0，并把 `encoding.checks[0].require` 改为恒假；`check_all()` 和 7 个 native pilot 仍通过。二轮把两个改动拆为独立负例：前者必须由 claim 语义与实际编码的交叉检查拒绝；后者必须使该绑定无法编码。保留正常 FFMA/IADD 固定 7 和 LDG 可编程 claim 的正例。[控制域检查](../../../../tools/check_variant_catalog_v2.py#L639) · [v2 编码](../../../../tools/check_variant_catalog_v2.py#L926)
2. **v2 的独立消费。** 语料回归由旧 matcher 选择 class、提供槽绑定，浮点字段还调用旧 encoder。二轮分别报告独立验证到哪一步；用 v2 选择并绑定一组有歧义的形式，用 v2 规则处理浮点立即数和合法性条件。旧实现可作为对照端。[绑定入口](../../../../tools/check_variant_catalog_v2.py#L1045) · [浮点字段路径](../../../../tools/check_variant_catalog_v2.py#L866)
3. **effects、guard 与隐式资源。** 语料差分只比较 GPR、UGPR、PRED、UPRED，对部分写使用单向包含。无谓词的 `FFMA R5,R5,R4,R0;[7:7:{}:5:1]` 被标为对 R5 部分写，现有检查仍通过。增加无谓词/带谓词成对绑定，区分完整写与受保护写；对 RPC 半字、CGABARRIER、CONTROL 使用有独立预期的样例。访存属性和带条件的 CFG 后继也需要独立断言。[语料效果比较](../../../../tools/check_variant_catalog_v2.py#L1316)
4. **ELF 与覆盖口径。** 当前 553 个函数的元数据对照端是旧 `CodeMetadata.collect()`。增加对原生 ELF 中相关 EIATTR 的直接比较，注明因 ABI 或显式 pragma 允许的差异。覆盖报告分别列出已生成 class、实际命中原生样本的 class、各能力有语义断言的 class；保留缺口及证据索引。[元数据对照](../../../../tools/check_variant_catalog_v2.py#L1291)

## 复验顺序

先把每个反例变成能在首轮产物上失败的回归。修复后同时运行定向测试、目录与控制域校验、确定性再生成，以及完整的 155-cubin 原生语料回归。核对实际纳入统计的文件、函数和指令数，再更新各项结论。[生成与语料命令](README.md#reproduce)
