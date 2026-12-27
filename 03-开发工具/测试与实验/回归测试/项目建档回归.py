from pathlib import Path
import os,shutil,subprocess as sp
D=Path(__file__).resolve().parents[3]
os.chdir(D)
T='03-开发工具/'
P='06-硬件项目/'
A=T+'自动化脚本/'
M='04-项目模板/'
(D/T/'测试与实验/测试工程').mkdir(exist_ok=True)
import tempfile
with tempfile.TemporaryDirectory(dir=D/T/'测试与实验/测试工程') as tmp:
 b=Path(tmp)
 for n in [M,A]:shutil.copytree(n,b/n)
 (b/'Architecture.md').write_text('# 模拟地图',encoding='utf8')
 (b/'项目索引.md').write_text('# 隔离索引\n\n|项目|位置|状态|永久编号|历史名称|硬件版本|产品系列|来源项目编号|\n|---|---|---|---|---|---|---|---|\n',encoding='utf8')
 (b/P/'00-想法与预研').mkdir(parents=True)
 for n in ['README.md','AGENTS.md','01-管理与规范/规则与文档索引.md','01-管理与规范/文档维护规范.md','01-管理与规范/原理图设计规范.md','03-开发工具/Skill管理与索引.md','.agents/skills/hardware-workspace/SKILL.md']:
  (b/n).parent.mkdir(exist_ok=True,parents=True)
  (b/n).write_text('# 入口',encoding='utf8')
 def test(cmd,*args,fail=False):
  f=next((b/A).rglob(cmd+'.ps1'))
  x=sp.run(['pwsh','-NoProfile','-File',str(f),*args],capture_output=True)
  print(cmd,x.returncode)
  assert bool(x.returncode)==fail,(x.stdout+x.stderr).decode(errors='replace')
 ns=['-Name','中文 Test']
 test('New-ResearchProject',*ns)
 target=b/P/ns[1]
 old=b/P/'00-想法与预研'/ns[1]
 def uid(folder):
  return (folder/'README.md').read_text(encoding='utf8').split('永久编号：')[1].splitlines()[0]
 assert uid(old)=='HW-0001'
 assert {f.name for f in old.iterdir()}=={'README.md','项目状态.md','01-需求与讨论'}
 first,=(old/'01-需求与讨论/交流记录').glob('*-预研启动.md')
 assert ns[1] in first.read_text(encoding='utf8')
 with first.open('a',encoding='utf8') as f:f.write('模拟原话一')
 for phase in ('原理图','PCB','交付'):
  test('Initialize-Stage',*ns,'-Phase',phase,fail=True)
 extras=['02-方案与设计/设计决策.md','03-元器件与资料/元器件选型.md',
         '03-元器件与资料/数据手册/数据手册阅读笔记.md','02-方案与设计/02-电源设计/功耗预算.md',
         '06-检查与测试/问题清单.md','06-检查与测试/可行性验证.md']
 for i,phase in enumerate('架构 选型 手册 功耗 风险 验证'.split()):
  assert not (old/extras[i]).exists()
  args=['python','-X','utf8',str(b/A/'workspace.py'),'Initialize-Stage','--name',ns[1],'--phase','预研-'+phase]
  sp.run(args,check=True)
  with (old/extras[i]).open('a',encoding='utf8') as f:f.write('保留预研数据')
  sp.run(args,check=True)
 assert not (old/'03-元器件与资料/BOM').exists()
 assert not (old/'04-EDA工程').exists() and not (old/'07-生产与交付').exists()
 test('Test-Documentation')
 def check_task_audit(folder):
  status_text=(folder/'项目状态.md').read_text(encoding='utf8')
  assert status_text.count('## 任务记录与审计')==1
  assert all(x in status_text for x in ('B08-002','同步前基线','预期与实际差异','受保护对象复核','待复验约束'))
  assert all(x in status_text for x in ('B09-005','操作类别 OP','适用权限 L','技术风险 R','执行计划位置','允许动作','停止条件及恢复依据','重核授权原文','可继续与暂停范围'))
  assert all(x in status_text for x in ('B09-012','当前执行方式 AUTO','切换原因','暂停动作与依赖','可继续事项','待用户决定','恢复条件与复核证据'))
  assert all(x in status_text for x in ('B09-013','CLI 展示模式 VIS','用户演示要求','实际可见性与限制','最近展示节点及证据','下次展示节点'))
  assert all(x in status_text for x in ('B09-004','工程与会话来源','目标文档和对象','可见性及窗口去留','工程写入者','在途命令','保存与持久化','恢复基线','接手者','恢复后重新核验'))
  assert all(x in status_text for x in ('B09-008','恢复级别','在途排查','用户新增修改','最近可信批次','现场差异','接续位置','写入权与复验证据'))
  assert all(x in status_text for x in ('B09-014','目标与硬约束','当前轮次与剩余预算','最近可信基线','最佳有效候选','收敛判断','接续条件'))
  assert all(x in status_text for x in ('B09-015','验收范围','各适用层结论与证据','任务结论','未验证项及影响','后续责任人与接续条件','调度状态和审计结论分别记录'))
  assert all(x in status_text for x in ('B10-006','版本与统计范围','分子和分母','验证缺口','阶段整体结论','允许与暂停范围','责任人及复核节点','待样机实测单列'))
  assert all(x in status_text for x in ('C02-002','只核对适用维度','可继续与暂停范围','未知、未验证、未通过','审计通过不代替技术验收'))
  assert all(x in status_text for x in ('B11-001','用途与接收对象','工程 Rev 与硬件版本','适用生产配置','纳入与排除范围','候选或冻结状态','清单及校验证据','脱敏与授权依据','发布、外发、下单和付款'))
  assert all(x in status_text for x in ('B11-005','参数对照位置','适用板卡与版本','厂商依据与查询日期','未决差异','复核节点及实际打样记录'))
  assert all(x in status_text for x in ('B11-006','交付基线','候选包标识及摘要','G8 审计报告','交付就绪结论与待决事项'))
  assert all(x in status_text for x in ('B12-006','下版打样前引用历史差异复核结论'))
  assert all(x in status_text for x in ('B12-007','验收范围与缺口','AI 迭代建议','用户决定或待决'))
  assert all(x in status_text for x in ('B13-001','复盘产生的行动','暂停时标明恢复入口'))
  assert all(x in status_text for x in ('B11-007','发布版本与来源 Rev','适用 BOM-R','发布说明与清单','前后版本关系','版本状态变化','限制及解除条件','更正或重新启用证据'))
  assert all(x in status_text for x in ('B11-008','逐项授权范围与期限','下单前摘要及报价性质','差异与重新核对结果','重复订单排查','脱敏回执或未知状态及接续条件','结果未知时禁止重试'))
  assert all(x in status_text for x in ('B11-002','恢复环境与依赖缺口','RESTORE 目标与实证','独立备份状态及复验去向'))
  assert all(x in status_text for x in ('B09-009','日志级别','任务与批次','最新执行摘要','脱敏证据路径','未闭合 ISSUE','续查位置'))
  assert all(x in status_text for x in ('B08-024','PCB 设计完成','G7 设计验收','G8 生产文件发布','实物验证','G7 整体结论','交接基线','待验 TEST','责任人','复验节点'))
  assert all(x in status_text for x in ('B07-013','G5 整体结论','PCB 输入基线 Rev','PCB 同步状态','差异证据'))
  assert all(x in status_text for x in ('B07-012','有效工程路径','最近有效快照','检查结论','未解决问题'))
  assert all(x in status_text for x in ('AGENT-006.7','指定写入者','落档回执','任务结果','审计结论','补正与复核'))
 def check_definition(folder):
  doc=(folder/'01-需求与讨论/产品最小定义.md').read_text(encoding='utf8')
  headings=[line for line in doc.splitlines() if line.startswith('## ')]
  names='产品身份 一句话定义 产品目标 用户与使用场景 核心功能 功能边界 核心性能指标 供电与功耗 接口与通信 结构与尺寸 环境与可靠性 硬件与固件边界 成本与制造 验收目标 待定事项与假设 版本与确认依据'.split()
  assert headings==[f'## {i:02} {name}' for i,name in enumerate(names,1)],headings
 check_definition(old)
 check_task_audit(old)
 with (old/'项目状态.md').open('a',encoding='utf8') as f:f.write('预研任务留痕样例\n')
 review='01-需求与讨论/立项评估.md'
 text=(old/review).read_text(encoding='utf8')
 assert all(text.count(f'|{i:02} ')==1 for i in range(1,13))
 text=text.replace('|待确认|||','|暂时跳过|QA-001|样机后重访|',1)
 assert all(x in text for x in ('B01-003','本次评估结论','用户决定','可继续工作与阻断范围'))
 text+='\n模拟评估：有条件立项。待核结构接口，布局定稿仍阻断。用户决定待确认。\n'
 assert 'B01-005' in text and '恢复条件与重访节点' in text
 text=text.replace('## 阶段结论','|制造包|延后|P02 实验，辅助 P01|不可投产|安全检查保留|转打样前恢复|QA-001|\n\n## 阶段结论')
 (old/review).write_text(text,encoding='utf8')
 qa='01-需求与讨论/Q&A.md'
 with (old/qa).open('a',encoding='utf8') as f:f.write('QA-001 样例')
 test('Test-ProjectStructure',*ns)
 test('New-ResearchProject',*ns,fail=True)
 test('New-HardwareProject',*ns,'-Approval',' ',fail=True)
 assert not target.exists()
 idx=b/'项目索引.md'
 idx.write_text(idx.read_text(encoding='utf8').replace('|HW-0001|—|—|—|—|','|HW-0001|—|—|样机系列|—|'),encoding='utf8')
 sample=b/'摘要.md'
 sample.write_text('缺项',encoding='utf8')
 test('New-HardwareProject',*ns,'-Approval','模拟确认','-BaselineFile',str(sample),fail=True)
 assert old.exists() and not target.exists()
 summary=(b/M/'文档模板/立项摘要模板.md').read_text(encoding='utf8')
 assert summary.count('## ')==15
 summary=summary.replace('待补录','中文 Test · HW-0001',1).replace('待补录','板宽 36 mm',1).replace('待补录','待确认')
 summary=summary.replace('## 14 开发阶段及下一步计划\n\n待确认','## 14 开发阶段及下一步计划\n\nP02 实验，辅助 P01，转打样前恢复制造审查')
 sample.write_text(summary,encoding='utf8')
 test('New-HardwareProject',*ns,'-Approval','模拟确认','-BaselineFile',str(sample))
 frozen=(target/'立项记录.md').read_bytes()
 assert summary.strip() in (target/'立项记录.md').read_text(encoding='utf8') and '模拟确认' in frozen.decode('utf8')
 with (target/'01-需求与讨论/产品最小定义.md').open('a',encoding='utf8') as f:f.write('变更后 42 mm')
 assert (target/'立项记录.md').read_bytes()==frozen
 assert '|HW-0001|—|—|样机系列|—|' in idx.read_text(encoding='utf8')
 assert uid(target)=='HW-0001'
 assert '模拟原话一' in (target/first.relative_to(old)).read_text(encoding='utf8')
 assert all('保留预研数据' in (target/f).read_text(encoding='utf8') for f in extras)
 issue=(target/'06-检查与测试/问题清单.md').read_text(encoding='utf8')
 assert all(x in issue for x in ('B07-011','位号与网络','ERC 前后结果','复核独立性'))
 assert all(x in issue for x in ('B12-005','假设及排序理由','保留失败路径','临时措施及适用限制','原判据复验与下游回归 TEST'))
 assert all(x in issue for x in ('B02-008','F01–F08','CF1–CF4','R0–R4','操作权限','恢复条件','下游复检证据'))
 assert all(x in issue for x in ('C02-005','各来源能证明的范围','分列目标与现场','保留异议及补证路径'))
 assert all(x in issue for x in ('C03-001','DEV01–DEV12','已证实偏差与证据缺口','直接影响与连带影响','实际超限量','体系复盘'))
 assert all(x in issue for x in ('C03-003','停止依据及未覆盖项','暂停范围与补证条件'))
 assert all(x in issue for x in ('C03-004','先阻断或核实的事项','处理顺序及理由','关联前置任务','重大调序追加触发证据'))
 assert all(x in issue for x in ('C03-005','历史样例与共同条件','根因假设、反证及已证实范围','局部复验与预防效果','原始失败样例'))
 assert all(x in issue for x in ('B08-022','DRC 原始报告','工程与规则版本','关联条目与根因','前后差异及新增问题','停止原因与恢复条件','批准例外和未覆盖项证据'))
 assert all(x in issue for x in ('B09-007','批次及执行状态','在途操作','已确认变化','未知范围','停止与恢复条件'))
 assert all(x in issue for x in ('B09-008','现场保护','恢复级别及依据','已尝试动作与新增证据','重试上限和停止原因','恢复前后差异与剩余风险'))
 assert all(x in issue for x in ('B09-014','轮次与批次','根因及最小修正','同口径前后指标','新增与复发问题','候选取舍','预算消耗','停止依据与复验链接'))
 assert all(x in issue for x in ('B10-004','发现时间及时区','关联 REQ','预期结果与实际结果','状态历史','新发现、分析中、待决策、待修正、修正中、待复验、已关闭、已重开','根因分析','关闭依据与范围','重复项主 ISSUE','重开时间与触发证据'))
 note_text=(target/'03-元器件与资料/数据手册/数据手册阅读笔记.md').read_text(encoding='utf8')
 assert all(x in note_text for x in ('B05-001','SEL','完整订货号','适用工况','保留预研数据'))
 assert all(x in note_text for x in ('B05-002','DS01–DS15','原名、符号与中文含义','曲线估读','自行计算或推断'))
 assert all(x in note_text for x in ('B05-003','VIS01–VIS08','原厂文件名','PDF 实际页码','印刷页码','未看原图','已查看，待核实'))
 assert all(x in note_text for x in ('B05-004','REF01–REF06','页码与图号','关联 MOD','设计意图','沿用项','修改项','复算依据','待验证事项'))
 assert all(x in note_text for x in ('B05-005','双方原值','适用范围','采用与排除理由','补证办法','冻结依据'))
 assert all(x in note_text for x in ('B05-006','DC01–DC08','强制要求','推荐要求','参考信息','待核实','回查节点','工程位置与版本','ISSUE 或待办'))
 parameter_table=[line for line in note_text.splitlines() if line.startswith('|')]
 assert len(parameter_table)>=2 and all(line.count('|')==7 for line in parameter_table[:2])
 def check_requirements(folder):
  req=(folder/'01-需求与讨论/需求清单.md').read_text(encoding='utf8')
  assert all(x in req for x in ('用户原话','标准化需求','U01–U08','Agent 推断','核实依据','验收条件'))
  for field in ('需求类别','需求优先级','信息确认状态'):
   assert req.count('- '+field+'（')==1,field
  priority=next(line for line in req.splitlines() if line.startswith('- 需求优先级'))
  assert all(code+' ' in priority for code in ('P0','P1','P2','P3','P4','PX'))
  assert '已确认、暂定、待确认、不适用' in req
  fields='验收对象 验收目标 验收条件 验收指标 验证方法 验收阶段 验收证据 验收结论'.split()
  assert all(req.count(f'- {i:02} {field}')==1 for i,field in enumerate(fields,1))
  assert '未定义、已定义、待验证、验证中、通过、未通过' in req
  assert all(x in req for x in ('B02-005','父需求','新旧 REQ','废弃不复用'))
  assert all(x in req for x in ('C02-001','追溯上级目标','沿用现有编号','下游影响及复验范围'))
  assert all(x in req for x in ('C03-002','阈值来源','端点约定','工程容差与测量不确定性分列','不改变验收判据'))
  assert all(x in req for x in ('B10-001','设计依据与实现定位','当前版本适用性','未覆盖项及补证节点'))
  assert all(x in req for x in ('B10-002','验证深度 VD 及依据','工具与仪器','风险与停止条件','责任人','证据预留位置','复验触发条件','需提前落实的设计约束'))
  assert all(x in req for x in ('B10-003','当前版本适用性','可用范围'))
  assert not any(line.startswith('## REQ-') and line[7:8].isdigit() for line in req.splitlines())
  changes=(folder/'01-需求与讨论/需求变更记录.md').read_text(encoding='utf8')
  assert 'B02-005' in changes and '受影响的 REQ' in changes
  assert all(x in changes for x in ('B02-007','C0','C1','C2','C3','C4','I01–I12','授权范围','适用性','复验判据','审计与关闭','初始基线追溯'))
  assert all(x in changes for x in ('B10-003','依赖路径','受影响证据与判据','可沿用范围及理由','必要复验与替代证据'))
  assert all(x in changes for x in ('C03-003','上下游和横向关联','未知依赖','未覆盖范围和复验去向'))
  assert all(x in changes for x in ('B10-005','受影响的交叉关系','目标配置','权威来源与冲突','需同步的对象及复核位置'))
  assert all(x in changes for x in ('B12-006','设计回写结论与新版实物验证状态'))
 check_requirements(target)
 assert (target/review).read_text(encoding='utf8')==text
 assert '转打样前恢复制造审查' in frozen.decode('utf8')
 with (target/review).open('a',encoding='utf8') as f:f.write('\n模拟决定 P04：恢复制造审查，待验证。')
 assert (target/'立项记录.md').read_bytes()==frozen
 assert 'QA-001' in (target/qa).read_text(encoding='utf8')
 state=(target/'项目状态.md').read_text(encoding='utf8')
 assert all(x in state for x in ('当前有效授权','逐人核对','写入范围','重读结果'))
 check_definition(target)
 check_task_audit(target)
 assert '预研任务留痕样例' in state
 instructions=(target/'AGENTS.md').read_text(encoding='utf8')
 assert 'AGENT-006.7' in instructions and '逐人逐项审计' in instructions
 assert all(x in instructions for x in ('AGENT-006.5','AGENT-006.6','七项理解核验'))
 assert all(x in state for x in ('AGENT-006.6','新增、变化、冲突','关键约束对行动的影响'))
 assert state.split('## 当前阶段')[1].strip().startswith('正式'),state
 assert '预研' in state
 assert (target/qa).parent.joinpath('交流记录/.gitkeep').is_file()
 test('Test-ProjectStructure',*ns)
 test('New-HardwareProject',*ns,'-Approval','模拟确认',fail=True)
 test('New-ResearchProject','-Name','../错误',fail=True)
 test('New-HardwareProject','-Name','直接立项','-Approval','模拟授权')
 check_definition(b/P/'直接立项')
 for entry in ('AGENTS.md','README.md'):
  assert '02-方案与设计/系统架构.md' in (b/P/'直接立项'/entry).read_text(encoding='utf8')
 check_requirements(b/P/'直接立项')
 direct=(b/P/'直接立项/立项记录.md').read_text(encoding='utf8')
 assert '尚未形成完整基线' in direct and 'HW-0002' in direct and direct.count('## ')==15
 assert (target/'立项记录.md').read_bytes()==frozen
 test('Test-ProjectStructure',*ns,'-Phase','选型',fail=True)
 overview=target/'02-方案与设计/系统架构.md'
 assert not overview.exists()
 test('Test-ProjectStructure',*ns,'-Phase','架构',fail=True)
 direct_base=b/P/'直接立项/02-方案与设计'
 test('Initialize-Stage','-Name','直接立项','-Phase','架构')
 assert {x.name for x in direct_base.iterdir()}=={'系统架构.md','设计决策.md'}
 def check_overview(path):
  text=path.read_text(encoding='utf8')
  section=text.split('## 06 功能模块')[1].split('## 07')[0]
  assert all(x in section for x in ('B03-005','合并同类项','不按模块建目录','MOD','REQ'))
  assert all(x in section for x in ('B06-002','位号','网络名称'))
  assert all(x in section for x in ('B07-008','关键注释所在页及区域','双向复核图纸与依据'))
  assert all(x in section for x in ('B06-003','计算等级','实际选值复算','变更后重算'))
  assert all(x in section for x in ('B06-008','能量路径','器件实际工况','安全状态','恢复条件'))
  assert all(x in section for x in ('B07-002','原理图页面地图','规划与实际','跨页网络与对端页','不按页建档'))
  assert not (path.parent/'04-电路设计').exists()
  modes=text.split('## 07 工作模式')[1].split('## 08')[0]
  assert all(x in modes for x in ('B03-009','ST01–ST08','进入条件','供电','关键引脚','预期行为','退出条件','异常风险及验证方法','固件接管'))
  assert not (path.parent/'01-系统架构/工作模式与状态.md').exists()
  power=text.split('## 08 电源架构')[1].split('## 09')[0]
  assert all(x in power for x in ('B03-006','B06-004','逐状态','回流路径','保护动作','故障恢复','验证判据'))
  assert all(x in power for x in ('B07-007','参考地','使能条件','电源树与供电引脚','PCB 约束'))
  assert all(x in power for x in ('B08-008','原厂布局依据','供电引脚与去耦器件','G6 回路规划','G7 实际路径'))
  assert all(x in power for x in ('B08-014','接地架构','隔离边界','G6 参考平面','G7 铺铜后连通性','工程回读','路径推断','仿真和实测'))
  controls=text.split('## 10 接口架构')[1].split('## 11')[0]
  assert all(x in controls for x in ('B08-009','主控类型','时钟来源与端点','适用原厂依据','G6 布局约束','G7 实际路径','待实测项'))
  assert all(x in controls for x in ('B08-015','工作模式','差分对与匹配组','约束来源','G6 目标阻抗及容差','叠层与时序预算','G7 几何回读','延迟复核','估算条件'))
  analog=text.split('## 09 信号与数据流')[1].split('## 10')[0]
  budgets=text.split('## 13 关键预算')[1].split('## 14')[0]
  assert all(x in analog for x in ('B06-007','输入输出','传递关系'))
  assert all(x in analog for x in ('B08-010','干扰源','耦合路径','敏感对象','接地依据','G6 布局','G7 实现','待实测项'))
  assert all(x in analog for x in ('B08-016','敏感网络','第 13 栏误差预算','G6 布线措施及依据','G7 路径回读','误差贡献与剩余裕量','待验证项'))
  assert all(x in budgets for x in ('B06-007','误差预算','校准条件','验收余量'))
  assert all(x in budgets for x in ('B06-010','最不利工况','降额依据','剩余余量','换料或工况变化后复算'))
  assert all(x in budgets for x in ('B08-013','分段电流预算','G6 线宽与过孔依据','G7 供电与回流路径回读','瓶颈','压降与温升复算','剩余裕量','待实测项'))
  assert all(x in budgets for x in ('B08-018','热源地图','工况与损耗','热参数适用性','G6 散热路径','G7 铜区及装配复核','温度裕量','热风险分级','TEST 待验项'))
  pcb=text.split('## 15 结构与制造约束')[1].split('## 16')[0]
  assert all(x in pcb for x in ('B08-001','PCB 硬性约束','关键布局取舍','G6/G7 预览证据'))
  assert all(x in pcb for x in ('B08-003','机械基准','定位基准','容差来源','EDA 转换','尺寸复验'))
  assert all(x in pcb for x in ('B08-004','层数选择','板厂叠层','参考层与回流路径','制造能力和成本依据','查询日期'))
  assert all(x in pcb for x in ('B08-005','规则来源','实际生效规则','局部例外','DRC 未覆盖项'))
  assert all(x in pcb for x in ('B08-006','MOD','坐标边界','邻接与隔离','布线通道','G6 实际布局对照'))
  assert all(x in pcb for x in ('B08-007','布局自由度','锁定状态','装配边界','阵列引用 B07-009','实际回读证据'))
  assert all(x in pcb for x in ('B08-011','使用场景','配套件','插拔与操作空间','可调范围','G6 定位','G7 装配证据','待验证项'))
  assert all(x in pcb for x in ('B08-012','网络分类与优先级','布线层与通道','受保护对象','G6 放行范围','G7 复验证据','实际回读','偏差与修正'))
  assert all(x in pcb for x in ('B08-017','G6 铜区用途与网络','过孔工艺','禁布对象与层面','G7 重铺前后差异','有效铜区及连通性证据','待核项'))
  assert all(x in pcb for x in ('B08-019','板卡身份与硬件版本','G6 丝印优先级','阅读方向','G7 双面预览','位号核对','G8 制造文件复核','已确认素材'))
  assert all(x in pcb for x in ('B08-020','G6 测试点规划','测量参考与探测影响','G7 装配可达性','故障隔离与恢复路径','TEST'))
  assert all(x in pcb for x in ('B08-021','板厂与装配配置','能力来源及查询日期','G6 工艺与成本取舍','G7 DFM/DFA 复核','G8 同版制造文件交叉核对','BOM 主表'))
  assert all(x in pcb for x in ('B08-023','同版视图','实际审阅发现','分维度结论','前后对比与专项复验','未覆盖项','复核独立性'))
  risks=text.split('## 16 风险与可行性')[1].split('## 17')[0]
  assert all(x in risks for x in ('B06-009','干扰源','耦合路径','敏感对象','抑制措施','PCB 约束','整改复验'))
  assert all(x in risks for x in ('B06-011','验证方法','证据缺口','模型边界','复现材料','待实测事项'))
  interfaces=text.split('## 10 接口架构')[1].split('## 11')[0]
  assert 'B03-007' in interfaces and 'IF01–IF10' in interfaces
  assert all(x in interfaces for x in ('B06-005','同一映射','启动限制','固件接管','首次烧录','异常恢复'))
  assert all(x in interfaces for x in ('B06-006','端到端路径','双向分方向','时序裕量','PCB 约束','验证依据'))
  assert all(x in interfaces for x in ('B07-006','作用域','方向参照端','预期端点','实际端点比对'))
  assert text.count('|信号名称|所属模块|连接对象|引脚分配|信号方向|电气属性|通信协议|资源占用|状态与依据|')==1
  assert not (path.parent/'03-接口与资源').exists()
  names='架构身份 产品定位 架构设计目标 系统总体方案 系统框图 功能模块 工作模式 电源架构 信号与数据流 接口架构 硬件资源 关键器件 关键预算 硬件与固件协作 结构与制造约束 风险与可行性 架构决策与演进 专项资料导航'.split()
  assert [line for line in text.splitlines() if line.startswith('## ')]==[f'## {i:02} {name}' for i,name in enumerate(names,1)]
  for rel in ('设计决策.md','../项目状态.md','../01-需求与讨论/产品最小定义.md'):
   assert f']({rel})' in text and (path.parent/rel).is_file()
 check_overview(direct_base/'系统架构.md')
 legacy=direct_base/'功耗预算.md'
 legacy.write_text('历史预算',encoding='utf8')
 test('Test-ProjectStructure','-Name','直接立项','-Phase','预研-功耗')
 assert legacy.read_text(encoding='utf8')=='历史预算' and not (direct_base/'02-电源设计').exists()
 duplicate=direct_base/'02-电源设计/功耗预算.md'
 duplicate.parent.mkdir()
 duplicate.write_text('另一份预算',encoding='utf8')
 test('Initialize-Stage','-Name','直接立项','-Phase','架构',fail=True)
 assert legacy.read_text(encoding='utf8')=='历史预算' and duplicate.read_text(encoding='utf8')=='另一份预算'
 duplicate.unlink()
 duplicate.parent.rmdir()
 # B07-012 只在产出时初始化，原理图阶段即可独立存放 ERC。
 test('Initialize-Stage',*ns,'-Phase','原理图')
 assert (target/'04-EDA工程/工程源文件').is_dir()
 outputs={'原理图导出':'04-EDA工程/原理图导出','CLI脚本':'05-开发过程/CLI脚本','执行日志':'05-开发过程/执行日志','原理图检查':'06-检查与测试/原理图检查','ERC与DRC':'06-检查与测试/ERC与DRC'}
 assert not any((target/x).exists() for x in outputs.values())
 test('Test-ProjectStructure',*ns,'-Phase','ERC与DRC',fail=True)
 assert not (target/outputs['ERC与DRC']).exists()
 test('Initialize-Stage',*ns,'-Phase','ERC与DRC')
 assert (target/outputs['ERC与DRC']).is_dir()
 assert not (target/'04-EDA工程/PCB导出').exists()
 test('Initialize-Stage','-Name','直接立项','-Phase','PCB')
 assert not (direct_base.parent/outputs['ERC与DRC']).exists()
 for phase in '架构 选型 原理图 PCB 交付 实测 复盘 固件 结构'.split():
  sp.run(['python','-X','utf8',str(b/A/'workspace.py'),'Initialize-Stage','--name',ns[1],'--phase',phase],check=True)
 for phase,rel in outputs.items():
  test('Initialize-Stage',*ns,'-Phase',phase)
  marker=target/rel/'已有记录.md'
  marker.write_text('保留',encoding='utf8')
  test('Initialize-Stage',*ns,'-Phase',phase)
  test('Test-ProjectStructure',*ns,'-Phase',phase)
  assert marker.read_text(encoding='utf8')=='保留'
 check_overview(overview)
 assert '02-电源设计/功耗预算.md' in overview.read_text(encoding='utf8')
 budget=(overview.parent/'02-电源设计/功耗预算.md').read_text(encoding='utf8')
 assert all(x in budget for x in ('B03-006','PW01–PW10','最大持续电流','瞬态峰值','余量依据','计算、仿真、实测','保留预研数据'))
 with overview.open('a',encoding='utf8') as f:f.write('保留架构说明')
 original=overview.read_bytes()
 test('Initialize-Stage',*ns,'-Phase','架构')
 test('Test-ProjectStructure',*ns,'-Phase','架构')
 assert overview.read_bytes()==original
 for record in (target/extras[-1],next(target.rglob('测试记录.md'))):
  body=record.read_text(encoding='utf8')
  assert all(x in body for x in ('B02-006','V01–V10','证据位置','适用范围','恢复条件'))
  if record.name=='测试记录.md':
   assert all(x in body for x in ('B08-020','测点编号','参考域','探测影响','停止条件','恢复后复验'))
   assert all(x in body for x in ('B09-007','CLI-V1 至 CLI-V5','预期与实际差异','受保护对象','持久化依据','执行状态','补证方法'))
   assert all(x in body for x in ('C02-003','原始来源与转述','同源内容不重复计证','采集失败','影响与补证方式'))
   assert all(x in body for x in ('C02-004','必要证据是否取得','历史参考不用于当前验收','暂停的依赖','复核后恢复依据'))
   assert all(x in body for x in ('B10-001','实现对象及对应结果','各自覆盖边界','证据适用性与复验结果'))
   assert all(x in body for x in ('B10-002','实际验证深度','与计划的差异及影响','未满足条件和补证安排'))
   assert all(x in body for x in ('B10-003','来源项目与版本','原始证据定位','目标修订与判据','差异及适用性结论','可用与排除范围'))
   assert all(x in body for x in ('B13-006','目标复验','ARCH-010 独立恢复证据'))
   assert all(x in body for x in ('B10-005','比对双方及修订','配置与比较范围','预期和实际差异','批准依据','未解释项及阻断','修正后复核证据'))
   assert all(x in body for x in ('B11-003','来源 Rev 与导出批次','全板 DRC 依据','实际文件清单与层映射','钻孔与板框叠加检查','查看工具及版本','未验证范围','复验及最终包校验'))
   assert all(x in body for x in ('B12-001','实际打样批次','样机编号','历史修改及返修','当前测试计划','是否回写设计与复验结果'))
   assert all(x in body for x in ('B12-002','焊接及断电检查证据','准备结论与实测结论分列','实测值与单位','恢复依据与复验'))
   assert all(x in body for x in ('B12-003','TEST 与轮次、样机配置','优先级及理由','未执行保留待验','修正与回归 TEST','从 REQ 查漏'))
   assert all(x in body for x in ('B12-004','原始来源与定位','AI 提取与推断','核实结果分列','无法辨认标待核','原件回链'))
   assert all(x in body for x in ('B12-005','本轮变化与保持条件','假设判定回填原 ISSUE'))
   assert all(x in body for x in ('B12-006','前后差异与照片引用'))
   assert all(x in body for x in ('B11-004','工程 Rev 与 BOM-R','委托贴装范围','位号集合及属性差异','坐标约定与转换','极性方向复核','装配预览及复验结论'))
   assert all(x in body for x in ('B11-005','设计要求','工程实际值','厂商可选值','最终选择及依据','差异影响','上次打样差异'))
 import csv,hashlib
 master=target/'03-元器件与资料/BOM/项目BOM.csv'
 excel=master.with_suffix('.xlsx')
 assert not excel.exists()
 with master.open(encoding='utf-8-sig') as f:columns=next(csv.reader(f))
 assert len(columns)==len(set(columns))==24
 row={'完整型号':'001234567890123456','位号':'R1,R2','数量':'2','备注':'=1+1','参考单价':'0.25'}
 with master.open('a',encoding='utf8',newline='') as f:csv.DictWriter(f,fieldnames=columns).writerow(row)
 saved_csv=master.read_bytes()
 test('Initialize-Stage',*ns,'-Phase','选型')
 assert master.read_bytes()==saved_csv
 try:import openpyxl
 except ImportError:print('缺 openpyxl，跳过可选导出测试')
 else:
  cmd=['python','-X','utf8',str(b/A/'workspace.py'),'Export-BOM','--name',ns[1]]
  sp.run(cmd,check=True)
  wb=openpyxl.load_workbook(excel)
  ws=wb.active
  assert ws['D2'].value==row['完整型号'] and ws['G2'].value=='R1,R2'
  assert ws['X2'].data_type=='s' and ws['X2'].value=='=1+1' and ws['P2'].value==0.25
  assert hashlib.sha256(saved_csv).hexdigest() in wb.properties.description
  wb.close()
  before=excel.read_bytes()
  assert sp.run(cmd,capture_output=True).returncode and excel.read_bytes()==before
  assert master.read_bytes()==saved_csv
 test('Test-ProjectStructure',*ns,'-Phase','选型')
 assert all('保留预研数据' in (target/f).read_text(encoding='utf8') for f in extras)
 src=target/'04-EDA工程/工程源文件/模拟.eprj3'
 revdir=target/'05-开发过程/工程快照'
 def revision(base,trigger='阶段',fail=False):
  test('New-Revision',*ns,'-Base',base,'-Trigger',trigger,'-Reason','样例','-Eda','模拟','-Saved',fail=fail)
 revision('初始',fail=True)
 src.mkdir()
 part=src/'源'
 part.write_text('A')
 revision('初始')
 revision('Rev001','指定')
 assert not (revdir/'Rev002').exists()
 part.write_text('B')
 revision('Rev001','风险')
 part.write_text('C')
 revision('Rev001')
 log=(revdir.parent/'工程修订记录.md').read_text(encoding='utf8')
 assert all(x in log for x in ('B11-002','目标恢复层次','实际通过层次','未验项及限制'))
 assert '|Rev001|复用|' in log and '|Rev003|新建|' in log and '|阶段|Rev001|' in log.splitlines()[-1]
 frozen=revdir/'Rev002/工程源文件/模拟.eprj3/源'
 assert frozen.read_text()=='B'
 frozen.write_text('X')
 revision('Rev003',fail=True)
 assert not (revdir/'Rev004').exists()
 import hashlib
 mat=target/'03-元器件与资料'
 table=mat/'资源清单.csv'
 head=table.read_text(encoding='utf8')
 data=mat/'数据手册/示例.pdf'
 data.write_bytes(b'fixture')
 def item(path='示例.pdf',content=b'fixture'):
  h=hashlib.sha256(content).hexdigest()
  return f'测试件,A,数据手册/{path},模拟来源,2026-12-17,{h},仅测试,样例,未验证,\n'
 def verify(fail=False):
  test('Test-ProjectStructure',*ns,'-Phase','选型',fail=fail)
 verify(True)
 table.write_text(head+item(),encoding='utf8')
 verify()
 data.write_bytes(b'replaced')
 verify(True)
 data.write_bytes(b'fixture')
 twin=data.with_name('第二份.pdf')
 twin.write_bytes(b'fixture')
 table.write_text(head+item()+item(twin.name),encoding='utf8')
 verify(True)
 twin.unlink()
 table.write_text(head+item(),encoding='utf8')
 other=b/P/'直接立项'/mat.name
 shutil.copytree(mat,other)
 (b/'05-公共资源').mkdir()
 (b/'05-公共资源'/table.name).write_text(head,encoding='utf8')
 def cross(fail=False):
  result=sp.run(['python','-X','utf8',str(b/A/'workspace.py'),'Test-Resources'],capture_output=True)
  assert bool(result.returncode)==fail,result.stderr
  if fail:assert '同版不同内容' in result.stderr.decode()
 cross()
 (other/'数据手册'/data.name).write_bytes(b'other')
 (other/table.name).write_text(head+item(content=b'other'),encoding='utf8')
 cross(True)
 idx=b/'项目索引.md'
 first=idx.read_text(encoding='utf8').replace('|HW-0002|—|—|—|—|','|HW-0002|—|—|样机系列|HW-0001|')
 assert '|样机系列|HW-0001|' in first
 for bad in ['HW-9999','HW-0002','HW-0001、HW-0001']:
  idx.write_text(first.replace('|样机系列|HW-0001|','|样机系列|'+bad+'|'),encoding='utf8')
  test('Test-ProjectStructure',*ns,fail=True)
 idx.write_text(first.replace('|样机系列|—|','|样机系列|HW-0002|'),encoding='utf8')
 test('Test-ProjectStructure',*ns,fail=True)
 idx.write_text(first,encoding='utf8')
 test('Test-ProjectStructure',*ns)
 assert uid(other.parent)=='HW-0002'
 idx.write_text(first.replace('HW-0002','HW-0001'),encoding='utf8')
 test('Test-ProjectStructure',*ns,fail=True)
 dest=b/P/'99-历史归档'/'归档样机'
 dest.parent.mkdir()
 other.parent.rename(dest)
 revision=first.replace('|直接立项|','|归档样机|').replace('/直接立项/', '/99-历史归档/归档样机/').replace('|正式|HW-0002|—|','|归档|HW-0002|直接立项|')
 idx.write_text(revision,encoding='utf8')
 assert uid(dest)=='HW-0002'
 test('New-ResearchProject','-Name','直接立项',fail=True)
 test('New-ResearchProject','-Name','下一台')
 assert uid(b/P/'00-想法与预研'/'下一台')=='HW-0003'
 record=b/'更新记录.md'
 record.write_text('# 尚无记录',encoding='utf8')
 test('Check-Workspace','-Level','L1','-Name','HW-0001')
 test('Check-Workspace','-Level','L2',*ns,'-Phase','选型')
 test('Check-Workspace','-Level','L3','-Scope','Resources',fail=True)
 assert record.read_text(encoding='utf8')=='# 尚无记录'
 for note,field in [('设计决策','最终取舍'),('元器件选型','改选条件')]:
  content=next(target.rglob(note+'.md')).read_text(encoding='utf8')
  assert 'AGENT-006.2' in content and field in content
  assert all(x in content for x in ('B03-001','G3','G4','预选','REQ'))
  if note=='元器件选型':
   assert all(x in content for x in ('B06-012','双向追溯','单项结论','局部范围','G4 整体结论','原理图设计输入'))
   assert all(x in content for x in ('B04-007','SR01–SR10','可继续工作','暂停范围','恢复条件','G4 联合审查'))
   assert all(x in content for x in ('B07-009','物理位号','阵列映射','新旧位号对照'))
   assert all(x in content for x in ('B07-004','资源版本','三重一致性','实例回读'))
   assert all(x in content for x in ('B04-003','装配配置','BOM 位号','EDA 器件标识','符号引脚','焊盘映射','验证状态'))
   assert all(x in content for x in ('B04-002','SEL1–SEL4','位号和数量','特殊位号','升级原因'))
   assert all(x in content for x in ('B04-001','立创商城','需求量与可购量','嘉立创贴片','基础库或扩展库','用户决定依据'))
  if note=='设计决策':
   assert all(x in content for x in ('B13-006','RY0–RY3','目标配置与差异','复验安排及采用反馈'))
   assert all(x in content for x in ('方案认可','执行授权','委派授权','失效条件'))
 # 日常建档不复制审计报告。模拟同一阶段报告的双向追溯与缺失证据。
 assert not list(target.rglob('*审计报告*.md'))
 template=(b/M/'文档模板/审计报告模板.md').read_text(encoding='utf8')
 assert 'B12-007' in template and '原版与手改样机证据隔离' in template
 review=(b/M/'文档模板/项目复盘模板.md').read_text(encoding='utf8')
 assert all(x in review for x in ('B12-007','原版与手改样机分列','必须修改、建议修改、可选优化','复验成本','未决定写待决'))
 assert 'B13-001' in template and '未决行动和重访依据' in template
 assert all(x in review for x in ('B13-001','无需为每次事件创建报告','原记录定位','规范改进候选','Skill 改进候选','重访节点'))
 assert 'B13-002' in template and '执行记录与产物是否相符' in template
 assert all(x in review for x in ('B13-002','不逐维建表','差异及证据','验证与反馈','Agent 执行质量','自检与独立复核','缺证写待核'))
 assert all(x in review for x in ('B13-003','查重结果','采用主题及版本','反馈及复核节点'))
 assert all(x in template for x in ('B13-003','唯一正文','双向引用','冲突或过时项'))
 assert all(x in review for x in ('B13-004','建议与授权依据','实际效果或待验证节点'))
 assert all(x in template for x in ('B13-004','修改前基线','原任务结论与未决项','回退方法','绕过原审计'))
 assert all(x in review for x in ('B13-005','路线图全表','复用或扩展判断','当前验证范围'))
 assert all(x in template for x in ('B13-005','触发与误触发','隔离验证','试运行与已验证'))
 assert all(x in template for x in ('B13-006','复用等级','RY3 当作免测'))
 headings=[s for s in template.splitlines() if s.startswith('## ')]
 assert [s.split()[1] for s in headings]==[f'{n:02}' for n in range(1,11)]
 report=target/'06-检查与测试/2026-12-18-HW-0001-G5-阶段审计报告.md'
 with (target/'项目状态.md').open('a',encoding='utf8') as f:
  f.write('\n[阶段报告](06-检查与测试/'+report.name+')\n')
 test('Test-Documentation',fail=True)
 report.write_text(template+'\n[依据](../01-需求与讨论/无此记录.md)\n',encoding='utf8')
 test('Test-Documentation',fail=True)
 report.write_text(template+'\n[依据](../'+qa+')\n[状态](../项目状态.md)\n',encoding='utf8')
 test('Test-Documentation')
 (target/'故障注入.md').write_text('[失效](missing.md)',encoding='utf8')
 test('Test-Documentation',fail=True)
 test('Check-Workspace','-Level','L1',*ns)
 test('Check-Workspace','-Level','L2',*ns,fail=True)
 import runpy,datetime,sys
 current=Path.cwd()
 original=sys.argv
 try:
  sys.argv=['workspace.py','Check-Workspace','--level=L1']
  module=runpy.run_path(str(b/A/'workspace.py'),run_name='__main__')
  due=module['review_due']
  verify=module['check_business_directories']
  mapped=[d.name for d in b.iterdir() if d.is_dir() and d.name[:2].isdigit()]
  (b/'Architecture.md').write_text('\n'.join(f'- [{n}]({n}/README.md)' for n in mapped),encoding='utf8')
  verify()
  with (b/'Architecture.md').open('a',encoding='utf8') as f:f.write('\n- [异常](09-缺失目录/README.md)\n')
  try:verify()
  except SystemExit as err:assert '09-缺失目录' in str(err)
  else:raise AssertionError('漏报地图有而磁盘缺失的一级目录')
  (b/'09-缺失目录').mkdir()
  verify()
  (b/'08-临时归档').mkdir()
  try:verify()
  except SystemExit as err:assert '08-临时归档' in str(err)
  else:raise AssertionError('漏报未登记一级目录')
  base=datetime.date(2026,12,17)
  heading='## ARCH-011 全面复核完成 '
  line=heading+str(base)
  assert '无完成记录' in due('',base)
  assert '下次' in due(line,base+datetime.timedelta(days=29))
  assert '已到期' in due(line,base+datetime.timedelta(days=30))
  assert '异常' in due(line,base-datetime.timedelta(days=1))
  assert '异常' in due(heading+'BAD',base)
 finally:
  sys.argv=original
  os.chdir(current)
 print('OK')
