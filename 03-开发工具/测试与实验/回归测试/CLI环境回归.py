"""ENV4 环境检测器回归。仅在临时目录使用模拟客户端，禁止实际进程调用。"""
from pathlib import Path
import contextlib,os,runpy,shutil,subprocess,tempfile,io
from unittest.mock import patch

source=Path(__file__).resolve().parents[2]/'自动化脚本/workspace.py'
before=Path.cwd()
def require(ok,label):
 if not ok: raise AssertionError(label)
def reject(fn,label):
 try: fn()
 except SystemExit as err:
  require(label in str(err),str(err))
  return
 raise AssertionError('应拒绝 '+label)

with tempfile.TemporaryDirectory() as tmp, patch.object(subprocess,'check_output',side_effect=AssertionError('禁止真实 CLI')):
 try:
  root=Path(tmp)/'隔离 空格 & (验证)'
  script=root/'03-开发工具/自动化脚本/workspace.py'
  script.parent.mkdir(parents=True)
  shutil.copyfile(source,script)
  env=runpy.run_path(str(script))['environment']
  g=env.__globals__
  folder=root/'安装 (模拟)'
  docs=folder/'docs'
  docs.mkdir(parents=True)
  for n in ('cli-for-ai.md','easyeda-cli.md','easyeda-format.md'):
   (docs/n).write_text('模拟中文 '+n,encoding='utf8')
  (folder/'lceda-pro.exe').touch()
  idx=g['official']/'官方文档索引.md'
  idx.parent.mkdir(parents=True)
  idx.write_text('# 隔离索引\n当前基线 V4.1.128 · abc',encoding='utf8')
  calls=[]
  build='abc'
  def fake(exe,*args):
   calls.append(args)
   return {('--help',):'JLCEDA Pro 4.1.128.'+build+'\n lceda-pro --search',
    ('--search','session'):'session.list',('doc','--help'):'api',
    ('doc','api','--help'):'doc api',('doc','api'):'{"ok":true,"value":["中文"]}',
    ('session','list','--help'):'session list',
    ('session','list'):'{"ok":true,"value":[{"status":"closed"},{"status":"alive"}]}'}[args]
  with patch.dict(os.environ,PATH=str(folder)),contextlib.redirect_stdout(io.StringIO()) as stdout:
   g['lceda_call']=fake
   reject(lambda:env(False,'ENV1',client_version='4.1.12'),'安装文件与 CLI 版本不一致')
   reject(lambda:env(False,'ENV1'),'版本或构建变化')
   env(True)
   original={p.name:p.read_bytes() for p in (idx.parent/'V4.1.128').iterdir()}
   calls.clear()
   env(False,'ENV1')
   require(calls==[('--help',)],'快速检测不应读取会话')
   for probe in ('api','session','search'):
    calls.clear()
    env(False,'ENV2',probe)
    require((('session','list') in calls)==(probe=='session'),'探测越界')
   for rel in ('.agents/skills/lceda-cli/SKILL.md','02-官方与参考资料/嘉立创EDA专业版/版本兼容性记录.md','03-开发工具/嘉立创EDA-CLI/已知问题.md'):
    p=root/rel
    p.parent.mkdir(exist_ok=True,parents=True)
    p.touch()
   env(False,'ENV3')
   require('活动会话 1' in stdout.getvalue(),'会话状态')
   build='def'
   reject(lambda:env(False),'版本快照缺失')
   env(True)
   env(True)
   require(idx.read_text(encoding='utf8').count('V4.1.128.def/')==1,'索引重复')
   require(original=={p.name:p.read_bytes() for p in (idx.parent/'V4.1.128').iterdir()},'覆盖原快照')
   (docs/'cli-for-ai.md').write_text('变更',encoding='utf8')
   reject(lambda:env(True),'快照漂移')
   reject(lambda:env(False),'快照漂移')
   (docs/'cli-for-ai.md').unlink()
   reject(lambda:env(False),'资料不完整')
   (folder/'lceda-pro.cmd').touch()
   reject(lambda:env(False),'路径冲突')
   os.environ['PATH']=''
   reject(lambda:env(False),'未定位客户端')
   reject(lambda:g['lceda_json']('{'),'无法解析')
   reject(lambda:g['lceda_json']('{"ok":false}'),'返回失败')
 finally:
  os.chdir(before)
print('ENV4 隔离回归通过。仅模拟检测器，未调用真实 EDA。')
