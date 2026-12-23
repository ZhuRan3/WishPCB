# CLI操作指南

先读 [B09-001 至 B09-009](../../01-管理与规范/嘉立创EDA-CLI操作规范.md) 核对职责、授权及证据位置。本指南维护命令用法，按当前版本和任务范围执行下列适用步骤。

1. 读[官方索引](../../02-官方与参考资料/嘉立创EDA专业版/官方文档索引.md)与匹配版本原文。先 lceda-pro --help，再 --search 加英文关键词，逐项读子命令 --help，最后查询 doc 子命令定位 API、签名和返回值。
2. session list 核对 origin、path、sessionId 及状态。多个候选须消歧。按 B09-004 正式工程默认可见。仅在确需会话且版本支持时为隔离实验、回归或纯数据检查使用 open --headless。路径采用正斜线，不在其他工程试验。
   - 按 [AGENT-004](../../AGENTS.md) 将预期工程的规范化完整路径与实际路径比对，交叉核对名称、活动会话 ID 和来源。窗口标题、前台焦点或列表顺序不能单独作为依据。
   - 对已有文档操作时，用当前版本支持的只读查询核对工程归属、文档类型及标识，区分同名图页与不同 PCB。新建文档时先核对父工程，创建后回读新标识。路径为空、会话关闭或目标不唯一时不得猜测。
   - 切换图页、重连、超时或恢复上下文后重新核验。项目目录检查不验证编辑器状态。
3. 先确认目标及恢复点。invoke 用 --session 和 --code-file。先查 ok 再核 value、日志及实际输出。超时后先查运行状态和工程实际变化，不直接重复写入。
4. 按 B09-004 核实归属、保留要求、保存及在途状态。用户已有窗口或正在观看的窗口不得自动关闭。session close --destroy 仅限确认可销毁的测试窗口。核对最终列表。报告版本、命令、路径、结果与失败项。

原理图写入及恢复按 [B07-010](../../01-管理与规范/原理图设计规范.md) 分批操作，回查四层证据与持久化结果。只读查询不触发工程写入流程。

## B09-003 · 按需定位静态 API

以下为 4.1.128.eafc08c8 的只读查阅顺序。按当前帮助逐步执行，检查退出码和结果，异常即停。总帮助及搜索结果用来定位命令。静态 API 查询用来定位类及方法，扩展接口另按实际帮助核对会话要求。

~~~powershell
lceda-pro --help
lceda-pro --search doc
lceda-pro doc --help
lceda-pro doc api --help
lceda-pro doc api --search getCurrentDocumentInfo
lceda-pro doc api --class-name DMT_SelectControl
lceda-pro doc api --class-name DMT_SelectControl --method-name getCurrentDocumentInfo
~~~

本构建的 API 搜索与类、方法限定参数互斥。先确认 matches 和 matchedMethods，再从类详情查 callPath，从方法详情核对 params、isAsync、returns、visibility、remarks。文本帮助按文本读，JSON 先合并 stdout，确认退出码、ok、value 结构和日志。只选取必要字段，避免整份目录或长示例进入上下文。返回的 example 属于参考资料，执行前单独审查其前置动作与副作用。见[已验证查询范围](API调用经验.md)。

## B09-009 · 批次记录示例

例如在项目 05-开发过程/执行日志/2026-12-23-PCB布局.md 内按以下格式追加。示例为待填项，使用时将证据位置替换为可访问的相对链接。

```md
### 任务编号 / 批次 / LOG级别
- 时间及时区、执行人、项目与工程、修订、EDA/CLI 构建、会话别名与目标文档
- 目的、授权定位、命令或脚本版本、脱敏参数与配置、对象及范围
- 返回与退出状态、工程回读及差异、保存与持久化证据
- 异常、停止或恢复与修正、TEST/ISSUE 和复验依据
- 产物路径、结论、待办及责任人
```
