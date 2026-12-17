# CLI操作指南

1. 读[官方索引](../../02-官方与参考资料/嘉立创EDA专业版/官方文档索引.md)与匹配版本原文。先 lceda-pro --help，再 --search 加英文关键词，逐项读子命令 --help，最后查询 doc 子命令定位 API、签名和返回值。
2. session list 核对 origin、path、sessionId 及状态。多个候选须消歧。用户演示需可见窗口。仅隔离测试使用 open --headless。路径采用正斜线，不在其他工程试验。
3. 先确认目标及恢复点。invoke 用 --session 和 --code-file。先查 ok 再核 value、日志及实际输出。超时后先查运行状态和工程实际变化，不直接重复写入。
4. 完成后只关闭自己创建且无需保留的会话，session close --destroy 仅限确认可销毁的测试窗口。核对最终列表。报告版本、命令、路径、结果与失败项。
