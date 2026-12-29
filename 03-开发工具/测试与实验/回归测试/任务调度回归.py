"""End-to-end offline tests against an isolated workspace. No real EDA."""
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess as sp
import sys
import shutil

ROOT = Path(__file__).resolve().parents[3]
A = '03-开发工具/自动化脚本'
tasks = 'task_control.py'
uid = 'HW-0001'
qa = '01-需求与讨论/Q&A.md'
count = 0

def run(script, *args, fail=''):
    global count
    result = sp.run([sys.executable,'-B','-X','utf8',b/A/script,*args],
                    stdout=sp.PIPE,stderr=sp.STDOUT,encoding='utf8')
    assert (result.returncode!=0)==bool(fail) and fail in result.stdout, (args,result.stdout[-600:])
    count+=1
    return result.stdout

def call(op,key='',*args,fail=''):
    cmd=[op,uid]+([key] if key else [])+list(args)
    if op not in ('recover','audit'):
        cmd += ['--note','模拟可追溯输入']
    old=state.read_bytes()
    out=run(tasks,*cmd,fail=fail)
    if fail or op in ('recover','audit'):
        assert old==state.read_bytes()
    return out

def plan(key,path,*args,risk='R1',fail=''):
    call('plan',key,'--owner','执行者','--risk',risk,'--write',path,'--expect',path,*args,fail=fail)

with TemporaryDirectory() as folder:
    b=Path(folder)
    for path in ('AGENTS.md','Architecture.md','README.md','更新记录.md','03-开发工具/Skill管理与索引.md'):
        target=b/path
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(ROOT/path,target)
    for path in (A,'04-项目模板','01-管理与规范','.agents/skills'):
        shutil.copytree(ROOT/path,b/path)
    (b/'项目索引.md').write_text('# 模拟\n|项目|位置|状态|永久编号|历史名称|硬件版本|产品系列|来源项目编号|\n|---|---|---|---|---|---|---|---|\n',encoding='utf8')
    p=b/'06-硬件项目/调度样机'
    (p.parent/'00-想法与预研').mkdir(parents=True)
    run('workspace.py','New-HardwareProject','--name',p.name,'--approval','仅测试')
    state=p/'项目状态.md'
    idx=b/'项目索引.md'
    original=idx.read_text(encoding='utf8')
    assert '|正式|HW-0001|' in original
    for status in ('已终止','归档'):
        idx.write_text(original.replace('|正式|','|'+status+'|'),encoding='utf8')
        call('recover')
        plan('A',qa,fail='终止或归档项目只读')
        run('workspace.py','Initialize-Stage','--name',p.name,'--phase','架构',fail='终止或归档项目只读')
        run('workspace.py','New-Revision','--name',p.name,fail='终止或归档项目只读')
        assert not (p/'02-方案与设计').exists()
    idx.write_text(original.replace('|正式|','|已结项|'),encoding='utf8')
    call('recover')
    idx.write_text(original.replace('|正式|','|维护中|'),encoding='utf8')
    plan('A',qa)
    plan('B',qa,'--after','A')
    plan('C',qa)
    plan('Z','../escape',fail='相对路径')
    call('pause','','--reason','等待外部条件','--condition','核实样件')
    (p/'01-需求与讨论/产品最小定义.md').write_text('模拟定义变化',encoding='utf8')
    assert '产品最小定义' in call('recover')
    call('resume','','--reread','--accepted')
    for k in ['A','B','C']:
        call('start',k,fail='尚未复核')
        call('checkpoint',k,'--reread')
    call('start','A')
    call('start','B',fail='前置未完成')
    call('start','C',fail='写入冲突')
    call('finish','A','--evidence','README.md',fail='未见必要更新')
    with (p/qa).open('a',encoding='utf8') as f:
        f.write('\nQA-001 模拟更新\n')
    assert 'Q&A.md' in call('recover')
    call('finish','A','--evidence',qa,fail='尚未复核')
    call('checkpoint','A',fail='需重读')
    call('checkpoint','A','--reread')
    call('finish','A','--evidence',qa)
    call('start','B',fail='尚未复核')
    call('checkpoint','B','--reread')
    call('start','B')
    call('cancel','B')
    call('cancel','C')
    plan('D','04-EDA工程/a',risk='R4')
    plan('E','04-EDA工程/b')
    call('start','D')
    call('pause','','--reason','项目切换',fail='恢复条件')
    call('pause','','--reason','项目切换','--condition','复核接口')
    assert '复核接口' in call('recover')
    call('start','E',fail='项目暂停中')
    call('reopen','D',fail='项目暂停中')
    call('resume','',fail='须重读')
    call('resume','','--reread','--accepted')
    assert '阻断' in call('recover','D')
    call('resume','','--reread','--accepted',fail='未暂停')
    call('start','E',fail='写入冲突')
    call('audit',fail='审计待复核')
    for item in ('复核.md','验收.md','用户.md'):
        (p/item).write_text('隔离模拟证据 '+item,encoding='utf8')
    proof=['--evidence','验收.md','--review','复核.md','--accepted']
    call('reopen','D',*proof,'--reviewer','执行者',fail='独立审查人')
    call('reopen','D',*proof,'--reviewer','审查者',fail='缺少证据路径')
    call('reopen','D',*proof,'--reviewer','审查者','--approval','复核.md',fail='用户确认需单独依据')
    proof+=['--reviewer','审查者','--approval','用户.md']
    (p/'复核.md').write_bytes((p/'验收.md').read_bytes())
    call('reopen','D',*proof,fail='相同内容的副本')
    (p/'复核.md').write_text('隔离模拟证据 复核.md',encoding='utf8')
    call('reopen','D',*proof)
    (p/'04-EDA工程').mkdir(exist_ok=True)
    (p/'04-EDA工程/a').write_bytes(b'test')
    call('finish','D',*proof)
    call('audit')
    plan('F','总结.md')
    call('start','F')
    (p/'总结.md').write_text('完成',encoding='utf8')
    (p/'01-需求与讨论/交流记录/模拟.md').write_text('撤销原版要求',encoding='utf8')
    call('checkpoint','F','--reread')
    call('finish','F','--evidence','总结.md',fail='同步 Q&A')
    with (p/qa).open('a',encoding='utf8') as f:f.write('QA-002 模拟撤销')
    call('checkpoint','F','--reread')
    call('finish','F','--evidence','总结.md')
    call('audit',fail='本任务待重读')
    call('checkpoint','E','--reread')
    call('audit')
    (p/'验收.md').unlink()
    call('audit',fail='证据缺失')
    plan('G','新证据.md','--after','D')
    call('start','G',fail='前置证据缺失')
    pending=state.with_suffix('.pending')
    pending.write_text('意外中断',encoding='utf8')
    call('start','G',fail='存在未完成写入')
    assert '未完成写入' in call('recover')
    assert pending.read_text(encoding='utf8')=='意外中断'
    pending.unlink()
    state.write_text(state.read_text(encoding='utf8').split('## 调度快照')[0],encoding='utf8')
    call('start','G',fail='快照缺失')
    old=b/'06-硬件项目/00-想法与预研/停止预研'
    run('workspace.py','New-ResearchProject','--name',old.name)
    idx.write_text(idx.read_text(encoding='utf8').replace('|预研|HW-0002|','|已终止|HW-0002|'),encoding='utf8')
    run('workspace.py','New-HardwareProject','--name',old.name,'--approval','模拟立项',fail='终止或归档项目只读')
    assert old.is_dir()
    print('隔离调度与恢复检查通过',count)
