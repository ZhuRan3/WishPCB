---
name: lceda-cli
description: 调用 lceda-pro，发现命令和扩展API，连接、修改、验证和导出嘉立创专业版工程。
---

# 嘉立创EDA命令行

以本技能实际源目录向上三级定位工作空间，默认 D:/硬件研发工作空间。读取根 AGENTS.md 与 01-管理与规范/规则与文档索引.md，遵守适用权限。脚本从 03-开发工具/工具使用说明.md 定位。

1. 运行 Get-LcedaEnvironment。读官方文档索引和匹配版本 cli-for-ai.md、easyeda-cli.md，涉及格式再读 easyeda-format.md。版本漂移先同步快照并隔离测试。
2. 按 CLI操作指南查询帮助及 doc，核对 sessionId、路径、来源及恢复点。仅在确认的项目内执行脚本。长任务提前说明。用户要求演示则保持可见。
3. 检查 JSON ok、value、日志，回读对象数量、网络或文件内容。只释放本次创建的会话。记录版本、命令、工程、输出和错误，回读失败不能标完成。
