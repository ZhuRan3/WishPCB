"""运行真实调度脚本的隔离体验。所有样机和证据仅存在于临时目录。"""
from pathlib import Path
from tempfile import TemporaryDirectory
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
TOOLS = '03-开发工具/自动化脚本'
QA = '01-需求与讨论/Q&A.md'
CSV = '测量.csv'
FILES = ['03-元器件与资料/BOM/项目BOM.csv', '04-EDA工程/样机.epro', '06-检查与测试/波形.csv']


def demo():
    errors = []
    with TemporaryDirectory(prefix='hw-demo-') as tmp:
        root = Path(tmp)
        for name in ('AGENTS.md','Architecture.md','README.md','更新记录.md','03-开发工具/Skill管理与索引.md'):
            (root/name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT/name, root/name)
        for name in (TOOLS,'04-项目模板','01-管理与规范','.agents/skills'):
            shutil.copytree(ROOT/name, root/name, ignore=shutil.ignore_patterns('__pycache__'))
        (root/'项目索引.md').write_text('# 模拟\n|项目|位置|状态|永久编号|历史名称|硬件版本|产品系列|来源项目编号|\n|---|---|---|---|---|---|---|---|\n', encoding='utf8')
        p = root/'06-硬件项目/闭环样机'
        (p.parent/'00-想法与预研').mkdir(parents=True)
        state = p/'项目状态.md'

        def run(tool, *args):
            return subprocess.run([sys.executable,'-B','-X','utf8',root/TOOLS/tool,*args],
                                  cwd=root, capture_output=True, encoding='utf8', timeout=45)

        def call(op, *args, rejection=None):
            old = state.read_bytes()
            readonly = op in ('recover','audit')
            result = run('task_control.py',op,'HW-0001',*args,*([] if readonly else ['--note','隔离样机演练']))
            output = result.stdout + result.stderr
            if readonly or result.returncode:
                assert old == state.read_bytes(), op
            if rejection:
                assert result.returncode and rejection in output, (op,output[-500:])
            else:
                assert not result.returncode, (op,output[-500:])
            return output

        def test(ok, label):
            print(('通过' if ok else '缺口')+' | '+label, flush=True)
            if not ok:
                errors.append(label)

        def plan(key, target, *args):
            call('plan',key,'--owner','模拟主控','--risk','R1','--write',target,'--expect',target,*args)

        result = run('workspace.py','New-HardwareProject','--name',p.name,'--approval','隔离样例')
        assert not result.returncode, result.stderr
        plan('A',CSV)
        plan('B','复验.csv','--after','A')
        test('待办未完成' in call('audit'), 'F3 结构通过时明确提示待办未完成')
        call('start','A')
        data = '电流_mA\n0\n'
        (p/CSV).write_text(data,encoding='utf8')
        call('finish','A','--evidence',CSV)
        baseline = state.read_bytes()
        for content in ('','  \n','电流_mA\n12\n'):
            (p/CSV).write_text(content,encoding='utf8')
            result = run('task_control.py','start','HW-0001','B','--note','尝试引用旧结果')
            test(result.returncode != 0 and '前置证据' in result.stderr+result.stdout and
                 state.read_bytes()==baseline, 'F1 下游拦截 '+repr(content))
            state.write_bytes(baseline)  # 仅重置一次性隔离样例，绝不改正式项目
        (p/CSV).write_text(data,encoding='utf8')
        call('start','B')
        print('通过 | F1 恢复原件，零值有效，允许启动 B')
        (p/CSV).write_bytes(b'')
        call('finish','B','--evidence',CSV,rejection='前置证据')
        call('block','B')
        call('reopen','B','--evidence',CSV,rejection='前置证据')
        (p/CSV).write_text(data,encoding='utf8')
        call('reopen','B','--evidence',CSV)
        (p/'复验.csv').write_text('复测\n0\n',encoding='utf8')
        call('finish','B','--evidence','复验.csv')
        plan('C','摘要.csv','--after','B')
        (p/CSV).write_bytes(b'')
        call('start','C',rejection='前置证据')
        (p/CSV).write_text(data,encoding='utf8')
        print('通过 | F1 在途验收、重开、跨两级依赖均拦截，补回原件后恢复')
        for name in FILES:
            (p/name).parent.mkdir(parents=True,exist_ok=True)
            (p/name).write_bytes(b'simulated-v1')
        out = call('recover')
        test(all(name in out for name in FILES),'F2 列出新增 BOM、工程源和波形')
        (p/QA).write_text((p/QA).read_text(encoding='utf8')+'\n已处理\n', encoding='utf8')
        call('checkpoint','C','--reread','--accepted')
        test('磁盘输入待核' not in call('recover'),'F2 已复核且未变，无重复磁盘提示')
        plan('D','输出.csv','--input',FILES[0])
        (p/FILES[0]).write_bytes(b'simulated-v2')
        (p/FILES[1]).unlink()
        (p/FILES[2]).write_bytes(b'changed')
        out = call('recover')
        test(all(name in out for name in FILES) and '缺失' in out, 'F2 修改、删除及波形变化均可见')
        call('start','D',rejection='关键输入')
        (p/FILES[0]).unlink()
        call('checkpoint','D','--reread','--accepted',rejection='关键输入')
        (p/FILES[0]).write_bytes(b'simulated-v2')
        call('checkpoint','D','--reread',rejection='关键输入')
        (p/'其他说明.txt').write_text('无关资料',encoding='utf8')
        call('start','C')
        call('cancel','C')
        call('checkpoint','D','--reread','--accepted')
        call('start','D')
        call('cancel','D')
        print('通过 | F2 登记依赖受阻，无关任务可运行，复核后可恢复')
        test('疑似占位' in call('audit'),'F3 提示空泛记录，不能推断已答复')
        plan('E',QA)
        call('start','E')
        with (p/QA).open('a',encoding='utf8') as f:
            f.write('\nQA-01 样例选项 A 或 C？用户选择 C。\n')
        call('checkpoint','E','--reread')
        call('finish','E','--evidence',QA)
        plan('F','验证.csv','--after','E')
        with (p/QA).open('a',encoding='utf8') as f:
            f.write('\nQA-02 另一项暂缓，等待负载曲线再复算。\n')
        call('start','F',rejection='尚未复核')
        call('checkpoint','F','--reread')
        call('start','F')
        (p/QA).write_text((p/QA).read_text(encoding='utf8').replace('用户选择 C','用户选择 A'),encoding='utf8')
        call('checkpoint','F','--reread')
        call('finish','F','--evidence',CSV,rejection='前置证据')
        print('通过 | F1 正常追加经重读可继续，修改历史答复后不能验收')
        print('人工核对 | “已处理”没有答复依据。真实待决可留档，仍须补证。')
    if errors:
        raise SystemExit('未通过 '+str(len(errors))+' 项')
    print('隔离体验完成，临时目录已清理。未连接 EDA，未验证技术结论或发布授权。')


if __name__ == '__main__':
    demo()
