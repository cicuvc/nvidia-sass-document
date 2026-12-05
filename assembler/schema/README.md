# SASS 逐变体描述 v2 设计稿

sm120 生产汇编器读取本契约描述的 v2 目录。v1 文件供离线生成和差分测试使用。配套的 [JSON Schema](variant-catalog-v2.schema.json) 定义展开后目录的结构；下面的绑定规则、跨记录校验和验收条件也是契约的一部分。

## 1. 一个变体从选择到发射只绑定一次

每个 target 发布一份逻辑目录 `{schema_version: 2, target, profile, variants}`。键是项目拥有的稳定 form ID，须与记录的 `id` 一致；引用使用 `(target, id)`。sm_120 可以沿用现有七个 ID。助记符、opcode、操作数个数都不足以唯一标识变体。target profile 是有版本的、随目录一起构建的依赖。文件名和是否 gzip 属于打包选择。

一次匹配产生 `(variant_id, slots)`。例如，`ffma__RIR_RIR` 的第四个算术槽是寄存器 `Rc`，第三个是立即数 `Sb`。负号、绝对值和 predicate 反转也有自己的绑定值。同一绑定供 encoder、依赖分析、调度器、CFG 和 ELF 元数据收集器使用。控制字、最终 PC、调用方的间接跳转目标等按阶段另行传入。部分指定的控制字是实例的 pin；记录只描述其合法取值。

以下三个层次有不同的维护者：

| 层次 | 保存的内容 | 典型修改 |
|---|---|---|
| 人工源 | 按指令族或具体 ID 分片的模板、覆盖和证据；从 dump 导入的初始事实可再生 | 修正一个 SYNCS 变体的源释放事件 |
| 展开后的变体 | 匹配规则、具体槽、编码、资源访问、合法控制、时序端点和语义事件；可引用 profile 的公共类型及操作 | 用一个 ID 查看该变体最终采用了什么 |
| Target profile 及其引用的配置 | 寄存器文件及常量寄存器、命名类型/枚举、操作数语法、控制字 codec、事件签名、延迟矩阵、协议状态机接口、ABI 映射；分配偏好单独引用 | 修改普通 req 的 claim-to-wait 下界，或调整默认 END_GROUP 策略 |

最终 runtime 只需展开目录和其 manifest 锁定的依赖。人工覆盖和 ISA dump 都是构建输入。模板复用发生在展开之前；索引和压缩不能改变 `--show <id>` 的结果。

## 2. 记录字段与绑定契约

| 字段 | 含义 |
|---|---|
| `id, mnemonic, source_classes` | 稳定 ID、规范助记符、可追溯的 dump class 列表。别名由 profile 的拼写映射处理；编码相同且语义一致的别名可归一到同一 ID。 |
| `slots` | 命名槽及类型，包括操作数、修饰符和属性。类型指定单位、宽度、枚举或寄存器文件。可声明 `default` 和允许的枚举符号 `accept`。省略必填槽即匹配失败。 |
| `syntax` | 单独声明 guard、助记符修饰符、**有序**操作数模式及模式参数到槽的绑定。`desc[{UR4,UR5}][{R2,R3}]` 是一个语法操作数，可绑定多个物理资源。模式可描述可选、成组、打包立即数、常量 bank 等；`selection` 引用显式优先级规则。等优先级候选若语义或编码不同，报告歧义。 |
| `encoding` | 字段写入和具名合法性检查。每项有唯一 ID、目标 bit 切片和取值表达式。代码字宽、位序由 profile 指定。 |
| `effects` | 具名物理读写。每项给出资源位置、访问方向、全写/部分写、编译期适用条件、运行时执行 guard 和 latency connector。隐式资源与显式槽使用同一结构。 |
| `memory` | 每次访存的地址空间、动作、地址来源、字节数、顺序、作用域和 guard。地址来源是 effect ID 列表；纯立即地址可以为空，完整寻址操作数保存在 slots。异步拷贝可声明两个空间的访问并与同一协议事件关联。 |
| `controls` | 写完成/源释放两个 claim 的字段域、普通 req 域、合法调度元组与 codec。 |
| `timing` | 延迟表使用的逻辑操作名、最小发射间距（issue cycles）、条件选择器。每个资源 effect 带自己的 connector。 |
| `flow` | **可能**的 PC 后继，含 next、直接/间接跳转、call、return、exit、trap。直接目标以字节表示，并明确绝对地址或相对基址。 |
| `events` | 具有类型和 guard 的事件，包括 scoreboard claim/wait、重汇合、复制组和内存协议。类型定义参数签名、合法 effect 引用及同条指令内的先后关系。 |
| `metadata` | ABI 事实，例如 exit site、warp-wide site、named barrier 用量、mbarrier 种类和地址寄存器。按最终 PC 实例化，由 ABI writer 打包 EIATTR。GPR footprint 从 effects 计算。 |
| `semantics`（可选） | 引用带版本、具有精确操作语义的模型。实参是槽表达式，模型输出映射到写 effect 的 ID。供今后的 Machine IR 局部改写验证使用；缺省表示没有可用的等价性模型。 |
| `support, origins` | 分能力、可带条件的覆盖声明，以及从记录字段到证据的映射。 |

**表达式。** 布尔与整数是字面量；其余节点为 `{"slot":"Rd"}`、`{"control":"stall"}`、`{"symbol":"…"}` 或 `{"op":"…","args":[…]}`。symbol 指向 profile 的具名常量，包括架构参数、枚举、空间或作用域。每个 op 必须在有版本的操作集合中登记参数、返回类型和可用阶段。基础集合需要比较、布尔运算、整数运算、位选择、按条件取值、掩码、单位转换和可校验的表查找。编码还需要明确 signedness、缩放整除、浮点目标格式与舍入、跨槽相等约束。运行时执行谓词用单独的 `guard` 表达；编译期 `when` 只读取静态绑定。禁止执行源字符串。无解、未绑定、数值零和“无该资源”须可区分。

**编码。** `to` 按高段到低段排列，每段是含两端的 `[hi,lo]`。例如 FFMA 的 opcode 写入 `[[91,91],[11,0]]`。未声明的位采用 profile 指定的保留位值；导入器须核对整字。单个位只允许一个生效写入。dump 可在不同位置重复使用同一字段名，故 `fields` 是按唯一项目 ID 标识的数组。原始条件、TABLES 名称与位字段标签可作为证据。未能解释某种操作时可保留列举合法输入及对应位型的精确表，标明相应语义能力的缺口。 可选的 `encoding.zero_width_slots` 按原始顺序列出宽度为零且没有目标位的槽，例如 `hadd2_F32i_.Sb`。

**物理访问。** `place` 有连续范围、位掩码成员集合、运行时索引三种。范围的 `count` 单位是资源文件的物理单元，GPR/UGPR 为 32-bit word、P/UP 为 predicate、RPC 为半字；编码宽度另行指定。GPR、UGPR、PRED、UPRED、RPC、CGABARRIER、CONTROL 等由 target profile 注册。常量寄存器按文件和目标识别，例如 GPR R63 是活寄存器。动态索引仍产生对索引寄存器的显式读，并引用这个 effect。动态目标区间未知时可保守覆盖整文件，或要求调用方提供受检范围。求解器须知道采用了哪种处理。受谓词保护的全写只覆盖执行 lane；部分写、合并写、动态 predicate mask 均须保留可能到达的旧定义。读 guard 的 predicate 本身也产生读依赖。

## 3. 三个绑定示例

以下 JSON 片段分别对应 schema 中的 `effect`、`case`、`event`。示例里的 guard 和事件名是提议的 profile ID。

`ffma__RIR_RIR` 的目的访问可以写为：

```json
{"id":"dst","when":true,"guard":"active_lanes","access":"write","coverage":"full",
 "place":{"kind":"range","file":"GPR","base":{"slot":"Rd"},"count":1},"connectors":["Rd"]}
```

同一条 FFMA 还有对 `Pg` 的 guard 读，以及对 `Ra` 和 `Rc` 的数据读。`Sb` 只参与编码。对应的两个 claim 均为 `{"fixed":7}`。其 batch=0、普通 WAIT 的完整一行是：

```json
{"when":true,"mode":"wait","stall":[[1,11]],"batch":[0],
 "reuse":[[],["Ra"],["Rc"],["Ra","Rc"]]}
```

同一变体 batch=0 的 END_GROUP 行允许 stall 1–15、reuse 仅为空；DRAIN 单列为 stall 0。每一行是字段域的笛卡尔积，各行取并集，`checks` 可以进一步收窄。每个 reuse 内层数组是一个**精确集合**；stall 区间在此按 `[min,max]` 表示。目标 codec 双向映射逻辑元组与 batch/reuse、usched 位，必须明确处理相同位型的别名。控制域描述所有可表示的元组。自动求解可只支持其中一个子集，用户给的 pin 作为额外等式加入。默认 `stall >= 3` 选 END_GROUP 属于分配偏好。

`ldg_memdesc__Ra64` 的目的 GPR 范围取决于加载宽度，64 位地址 GPR 对和 descriptor UGPR 对是两个独立的读；还要处理该 class 的可选谓词槽 `Pu/Pnz`。写完成 claim 关联可能较晚可见的输出，源释放 claim 关联需要保护的输入。两者均可选择目标架构的可编程 SB 域（sm_120 为 0–5 或 7，6 非法）。编码“可选 none”与特定程序要保证 RAW/WAR 所必须设置的 claim 是两种不同的约束。

`depbar__LE` 的显式阈值等待可表示为：

```json
{"id":"wait_count","kind":"scoreboard.threshold_wait","when":true,"guard":"issue_group",
 "effects":[],"args":{"board":{"slot":"sbidx"},"threshold":{"slot":"cnt"}}}
```

另外要实例化 `scoreboard_list` 的 drain 和普通控制字 req 的 wait。三者可以同时发生。普通 req 的来源是 controls，每条支持它的指令按 profile 生成一次该事件；显式事件无需复制该公共事件。若同条指令 wait 后重用同一 scoreboard，顺序为等待旧 claim，再登记新 claim。sm_120 的普通 claim→req 最小间距 2、claim→DEPBAR 操作数等待最小间距 1，都由 target timing 根据事件种类给出。阈值大于零时仍可能有未完成 claim。

## 4. CFG、延迟和协议边界

- **时序查询。** 两条已绑定的访问先按物理单元求交，再以依赖种类 RAW/WAW/WAR、资源文件、两端的 operation、connectors 与条件选择延迟表项。若多个约束同时适用，全数加入。后续吞吐或结构冲突模型可按 ID 引用独立性能配置；固定流水线分组本身不能作为共享物理 FU 或 result queue 的证据。无表项按 target 明确的 fallback、等待完成事件或报覆盖缺口处理。没有物理寄存器交集也可能有 issue 约束，例如已有模型对 USETMAXREG 的隐式边。跨指令矩阵只在 target 中维护一份。可预测的典型时延可另作性能注释，正确性求解只使用有保证的下界或显式等待。
- **控制流。** predicated BRA 同时描述 taken 与可能的 fallthrough；EXIT 可保留未退出 lane 的 fallthrough。BSSY 在 sm_120 产生 next 边和 arm 事件，BSYNC 产生 join 事件和重汇合后的 next 边。call 的返回续点与直接可执行后继要分清，动态目标在 `target.resolution` 指定由调用方或分析器提供。CFG 求解器对分歧路径保守合并，不能用一边的 wait 消去另一边的义务。
- **协议。** copy issue、commit、wait，TMA/mbarrier、cache invalidate 等由变体实例化具名事件。profile 定义协议签名，求解器处理跨指令状态。对象身份、别名、发布/获取关系可能依赖调用方；需要时以具名输入表达，例如 mbarrier 对象或指定的 SB 字段。已知操作是读全局内存，不能据此推导它与另一个异步操作之间的完整顺序。
- **覆盖。** 每个能力在每组静态绑定上恰有一个适用状态。`known` 表示具备执行该能力所需的规则；`requires_input` 列出待提供的输入；`unknown` 说明缺失的规则。精确编码但无法自动调度是有效状态。空 effects、events、flow 或 metadata 只有在相应能力已知时才可解释为实际为空。请求一个能力时，要连同其依赖能力检查；例如完整 CFG 调度依赖 effects 和 flow。缺口报告应给出 target、variant、路径和缺失项。
- **证据与合并。** `origins` 的键是记录内 JSON Pointer，值为 target manifest 定义的证据 ID，可指向 dump class/field、测量条件及结果、原生 cubin/PC 或维护者判断。允许父路径给子树提供默认来源。模板、导入规则、人工覆盖按具名字段/元素 ID 合并；数组顺序有语义，禁止按相同下标覆盖。相同优先级互相冲突即构建失败。人工替换导入事实要写预期原值或内容指纹，便于 dump 更新时发现失效覆盖。仅在注册了共同 ABI/ISA 规则的 target 之间共享规则；测量证据保留适用架构。

## 5. 分工与交付检查

| 独立工作包 | 交付边界和可以提前构造的验收样例 |
|---|---|
| Profile、导入与校验 | 固定词汇和带版本引用、展开模板、逐字段来源和诊断。检查键唯一、引用类型、表达式阶段、切片宽度、保留位、条件覆盖。未知 schema/op/profile 版本给出错误。结构通过 JSON Schema 只是第一步。 |
| 匹配与编码 | 先迁移 FFMA 的 RRR/RIR，覆盖立即数、非连续 bit 和 reuse。再覆盖 LDG 的 descriptor、别名和复合操作数。对原生样本逐条比较 128 位，保留现有 155 cubin / 553 函数基线。 |
| Effects 与 timing | 对 R62/R63/R64、宽 GPR/UGPR、P/UP 的静态与动态 mask、RPC 两半、CGABARRIER 做逐单元读写对照。构造相同寄存器而不同 connector 的 RAW/WAW/WAR 反例；比较依赖边及下界。 |
| Controls 与协议 | 逐变体穷举 opex 域与位型，检查 FFMA 两个固定 7、LDG 可编程 claim、DEPBAR 双类等待间距。复用部分 pin、TMA 注释、cuBLAS FP32/BF16 数值回归。 |
| CFG 与 ELF | 对分歧、回边、BSSY/BSYNC 和带注释的间接目标比对后继及等待义务。比较独立 cubin 的寄存器预算、EXIT、warp-wide、barrier/mbarrier EIATTR，再做 GPU 执行对照。 |

按上述七个 pilot class 先完成从作者输入到同一 bound record 的端到端验收，再按指令族分片迁移其余记录。切换某个消费者前，先在同一语料上并行比较旧、新结果。覆盖报告按 target、class、能力和限制条件计数；一个 mnemonic 的某个变体通过，不能替其他变体计为通过。sm120 已切换生产消费者；差分验收继续保留旧表。
