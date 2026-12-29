# Skill管理与索引

按 [B13-005](Skill开发规范.md) 办理。按验证范围调用，试运行能力不作已验证承诺。

V1.0.0 · 试运行。每次进入任务先查 S01，S04 贯穿过程。依赖和输出见各技能正文。

|编号|技能|触发条件|
|---|---|---|
|S01|[工作空间管理](../.agents/skills/hardware-workspace/SKILL.md)|启动、暂停或恢复硬件产品研发、查项目、切换研发阶段时使用。普通概念咨询不建档。 显式模拟时可逐轮访谈，见[工作流手册](../.agents/skills/hardware-workspace/references/硬件研发工作流.md)。|
|S02|[需求引导](../.agents/skills/hardware-project-discovery/SKILL.md)|产品构思、PCB需求澄清、分级立项评估与项目类型裁剪，适用模糊想法和完整规格。|
|S03|[项目初始化](../.agents/skills/hardware-project-init/SKILL.md)|按项目名或代号建立核心预研档案、按需扩展资料、正式立项、导入初始基线、将预研资料转入产品目录。|
|S04|[记录与归档](../.agents/skills/hardware-project-records/SKILL.md)|记录硬件项目对话、变更、决策，恢复进度、阶段归档与项目收尾。|
|S05|[元器件选型](../.agents/skills/hardware-component-selection/SKILL.md)|芯片、阻容与接口选型，按 B04-006 分级协作，按 B04-005 缺货或用户要求时再找替代料。按 B04-002 分级核查，按 B04-001 在技术合格后优先立创商城，分查贴片并按 B04-003、004 同步 CSV 主表并核对工程与 BOM。按 B04-007 联动 S06 分模块审查。|
|S06|[数据手册分析](../.agents/skills/hardware-datasheet-review/SKILL.md)|按 B05-001 至 006 分级阅读、复核原图与参考设计、核实资料冲突，提取关键约束供 S08 和 S17 回查。|
|S07|[嘉立创EDA命令行](../.agents/skills/lceda-cli/SKILL.md)|涉及 lceda-pro 命令、扩展 API、工程连接、修改、验证或导出时查阅。实际支持范围按[版本兼容性记录](../02-官方与参考资料/嘉立创EDA专业版/版本兼容性记录.md)逐动作核对。|
|S08|[硬件设计审查](../.agents/skills/hardware-design-review/SKILL.md)|原理图、PCB、生产资料及工程变更审查，核对验证证据。|
|S09|[硬件系统架构设计](../.agents/skills/hardware-system-design/SKILL.md)|试运行。架构初稿、模块与预算、系统变更影响分析及 G3 审查。|
|S10|[原理图设计](../.agents/skills/lceda-schematic/SKILL.md)|在嘉立创 EDA 专业版按页组织原理图、核连接或修改导线时使用，PCB 同步交 S11。 仅限已核对的隔离能力。|
|S11|[PCB布局](../.agents/skills/lceda-pcb-layout/SKILL.md)|在嘉立创 EDA 专业版进行 ECO 同步复核、器件位置规划和布局回读时使用，布线另交 S12。 仅限已核对的隔离能力。|
|S12|[PCB布线](../.agents/skills/lceda-pcb-routing/SKILL.md)|在嘉立创 EDA 专业版布置或核查走线、过孔和未连网络时使用，整板验证交 S13。 仅限已核对的隔离能力。|
|S13|[工程验证](../.agents/skills/lceda-verification/SKILL.md)|需要嘉立创 EDA 专业版文件格式检查、ERC、PCB DRC、回读一致性或失败复验时使用，不负责发布。 仅限已核对的隔离能力。|
|S17|[工作空间审计](../.agents/skills/hardware-workspace-audit/SKILL.md)|T2–T5 开始、事件、交接与收尾，按 [C06-001 至 C06-005](../01-管理与规范/架构决策记录.md) 分级开展六层核查，核实证据、语义与审查独立性，补正并复验。脚本不验证语义，普通咨询不触发。|
|S22|[硬件技术方案比较](../.agents/skills/hardware-solution-comparison/SKILL.md)|试运行。比较架构、电路路线或影响系统的换料方案，纯器件核对用 S05。|

调度工具由 S01 接续、S04 记录、S17 复核。见[使用说明](工具使用说明.md)。

S01 · SIM-05 连续访谈接续试验见[编排手册](../.agents/skills/hardware-workspace/references/硬件研发工作流.md)，仅用于会话演练。

S02 · SIM-06 访谈选项原文与模式切换核对，限会话演练候选。

S01 · SIM-07 接续原话检查沿用 SIM-05 脚本，范围限连续访谈。

S02 · SIM-08 会话演练候选，定性偏好转量化目标时核对验证工况。

S01 · SIM-09 会话演练候选，S02 至 S09 的量化需求交接见编排手册。

S09 · SIM-10 候选，续航预研检查可读条件和功率测量位置。

S01 · SIM-11 候选，结构需求与模块接口交接见编排手册。

S22 · SIM-12 编排表与 B03-008 缺证处理对齐，沿用现有比较技能。

S09 · SIM-14 候选，同一接口多功能的分项验证与状态区分。

S09 · SIM-15 候选，ST05 双向切换与观测链路检查。

S09 · SIM-16 候选，资源优先级的边界和不足时的需求回访。

S01 · SIM-18 访谈收敛候选，按 H03 回看阶段缺口。

S09 · SIM-19 候选，外观要求与结构、贴装面分开核验。

SIM-22 · S01、S02、S04、S17 共用[授权代答分支](../.agents/skills/hardware-workspace/references/硬件研发工作流.md)，仅限模拟。

S13 的器件网络核对复用[工具说明](工具使用说明.md)，目前仅支持引脚和焊盘一一对应的明确范围。
