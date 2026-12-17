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
 (b/'项目索引.md').write_text('# 隔离索引',encoding='utf8')
 (b/P/'00-想法与预研').mkdir(parents=True)
 def test(cmd,*args,fail=False):
  f=next((b/A).rglob(cmd+'.ps1'))
  x=sp.run(['pwsh','-NoProfile','-File',str(f),*args],capture_output=True)
  print(cmd,x.returncode)
  assert bool(x.returncode)==fail,(x.stdout+x.stderr).decode(errors='replace')
 ns=['-Name','中文 Test']
 test('New-ResearchProject',*ns)
 target=b/P/ns[1]
 old=b/P/'00-想法与预研'/ns[1]
 qa='01-需求与讨论/Q&A.md'
 with (old/qa).open('a',encoding='utf8') as f:f.write('QA-001 样例')
 test('Test-ProjectStructure',*ns)
 test('New-ResearchProject',*ns,fail=True)
 test('New-HardwareProject',*ns,'-Approval',' ',fail=True)
 assert not target.exists()
 test('New-HardwareProject',*ns,'-Approval','模拟确认')
 assert 'QA-001' in (target/qa).read_text(encoding='utf8')
 state=(target/'项目状态.md').read_text(encoding='utf8')
 assert state.split('## 当前阶段')[1].strip().startswith('正式'),state
 assert '预研' in state
 assert (target/qa).parent.joinpath('交流记录/.gitkeep').is_file()
 test('Test-ProjectStructure',*ns)
 test('New-HardwareProject',*ns,'-Approval','模拟确认',fail=True)
 test('New-ResearchProject','-Name','../错误',fail=True)
 test('New-HardwareProject','-Name','直接立项','-Approval','模拟授权')
 test('Test-ProjectStructure',*ns,'-Phase','选型',fail=True)
 for phase in '架构 选型 原理图 PCB 交付 实测 复盘 固件 结构'.split():
  sp.run(['python','-X','utf8',str(b/A/'workspace.py'),'Initialize-Stage','--name',ns[1],'--phase',phase],check=True)
 test('Initialize-Stage',*ns,'-Phase','选型')
 test('Test-ProjectStructure',*ns,'-Phase','选型')
 test('Test-Documentation')
 (target/'故障注入.md').write_text('[失效](missing.md)',encoding='utf8')
 test('Test-Documentation',fail=True)
 print('OK')
