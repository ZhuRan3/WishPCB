---
name: hardware-project-init
description: 建立预研档案、正式立项、将预研资料转入产品目录。
---

# 项目初始化

以本技能实际源目录向上三级定位工作空间，默认 D:/硬件研发工作空间。读取根 AGENTS.md 与 01-管理与规范/规则与文档索引.md，遵守适用权限。脚本从 03-开发工具/工具使用说明.md 定位。

1. 按 B01-001 查重，以用户指定项目名或代号建唯一档案，核实别名并交 S04 补录前期交流。先检查空间和现有文件。
2. 实质讨论用 New-ResearchProject -Name。正式授权后用 New-HardwareProject -Name 加 -Approval 传入实际确认依据。不要为测试虚构正式批准。
3. 检查索引、原始交流和状态，核对移动前后引用。运行 Test-ProjectStructure。失败时检查磁盘和索引，保留两者，先修复再继续。

正式项目进入新阶段时按需运行 Initialize-Stage -Name 名称 -Phase 阶段，再用 Test-ProjectStructure 同参数复核。若当前目录在被迁移的预研目录内，先切换到根目录。

按 B01-002 回读首次交流文件与导航。专业资料仅按实际需要用工具说明中的预研阶段参数创建；转正核对内容留存。
