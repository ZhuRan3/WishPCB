# S10–S13 CLI 探测与文件校验

[执行器](eda_execution.py) 使用 Python 标准库和本机 `lceda-pro`。在工作空间根目录运行以下命令。CLI 未加入 PATH 时，可以在子命令前用 `--exe` 指定安装路径。

~~~powershell
python -B -X utf8 03-开发工具/嘉立创EDA-CLI/eda_execution.py discover S10
python -B -X utf8 03-开发工具/嘉立创EDA-CLI/eda_execution.py discover S11
python -B -X utf8 03-开发工具/嘉立创EDA-CLI/eda_execution.py discover S12
python -B -X utf8 03-开发工具/嘉立创EDA-CLI/eda_execution.py discover S13
python -B -X utf8 03-开发工具/嘉立创EDA-CLI/eda_execution.py validate <本地源文件.esch2>
python -B -X utf8 03-开发工具/测试与实验/回归测试/EDA执行层.py
~~~

执行器通过本机帮助核对构建 `4.1.128.eafc08c8`。更换构建时，需要重新核对帮助、签名与返回结构，再更新基线。发现子命令读取静态 API 和完整参数说明，来源标为 `live_cli_static_api_reference`。文件校验调用 `format validate --file`，来源标为 `live_cli_local_format_validator`。退出码 0 表示查询或文件检查通过，1 表示文件格式有错误，2 表示执行或响应异常。格式判断使用 `value.ok` 和错误数交叉核对，同时保留警告和问题明细。

| 阶段 | 本机构建查到的接口 | 证据范围 |
| --- | --- | --- |
| S10 原理图 | `SCH_PrimitiveComponent.create/getAll`，`SCH_PrimitiveWire.create/getAll` | 静态签名。要证明实际连线，还需按页核对锚点、器件与导线端点。 |
| S11 PCB 布局 | `PCB_PrimitiveComponent.modify/getAll` | 静态签名。运行验证需回读同一位号的实际坐标、方向、层和固定对象。 |
| S12 PCB 布线 | `PCB_PrimitiveLine.create/getAll`，`PCB_PrimitiveVia.create/getAll`，`PCB_Document.getRatlines/startAutoRouting` | 静态签名。飞线结果可能分页。启动自动布线返回作业句柄，后续状态和布线差异需单独核对。 |
| S13 验证 | `SCH_Drc.check`，`PCB_Drc.checkDetailed`，CLI `format validate` | 本入口的两个 DRC 方法仅查签名。隔离工程另实测 PCB_Drc.check 的布尔及分组模式，不代表 checkDetailed 已执行。格式校验已在真实 CLI 上执行，覆盖源文件记录流与问题判定。 |

[回归](../测试与实验/回归测试/EDA执行层.py) 生成临时空白 SCH_PAGE 记录流，仅用合成样例。含 META 的样本返回 0 错误并有缺少 CANVAS 的警告。删去该记录后，校验返回 1 错误，CLI 仍退出 0 且外层 `ok=true`。两个用例均比较了校验前后的文件字节。样本仅用来验证工具链，未包含产品电路、PCB、正式工程或制造数据。

运行入口限静态文档与本地文件校验。另见[真实隔离实验](../测试与实验/测试报告/EDA隔离工程实验.md)，包含原理图单线、PCB 焊盘与走线、样例 DRC 及重开验证。编辑器 `invoke` 超时后脚本可能继续运行。真实工程执行须按 [CLI 操作指南](CLI操作指南.md) 核对会话归属、文档身份、写入者、恢复点及回读证据。

2026-12-30 · [单网器件实验](../测试与实验/测试报告/器件实验.md) 以固定料号验证实际双侧端点与实体焊盘；仅限隔离样例，未覆盖整板设计。
