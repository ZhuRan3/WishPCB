"""Project-local task scheduling. Only the coordinator writes project state."""
import argparse
import datetime
import hashlib
import json
import re
import sys
from pathlib import Path
from workspace import lightweight, check, read, safe, change, docs, check_project_write

HEADER = '## 调度快照（工具维护）'
FENCE = chr(96) * 3
BEGIN = HEADER + '\n\n' + FENCE + 'json\n'
END = '\n' + FENCE + '\n'
SKILLS = ['hardware-workspace', 'hardware-project-records', 'hardware-workspace-audit']


def local(value):
    path = Path(value)
    check(path.parts and not path.drive and not path.is_absolute()
          and '..' not in path.parts and ':' not in value, '仅允许项目内相对路径')
    return path.as_posix()


def checksum(path):
    safe(path)
    if not path.exists():
        return None
    check(path.is_file(), '应为文件：' + str(path))
    h = hashlib.sha256()
    if path.suffix.lower() == '.md':
        h.update(read(path).strip().encode())
    else:
        with path.open('rb') as stream:
            for block in iter(lambda: stream.read(1048576), b''):
                h.update(block)
    return h.hexdigest()


def content_digest(path):
    """A content hash alone cannot distinguish missing payloads from valid zero values."""
    digest = checksum(path)
    if not digest or not path.stat().st_size:
        return None
    if path.suffix.lower() in ('.md', '.csv', '.txt', '.tsv', '.json'):
        with path.open('rb') as stream:
            first = stream.read(3)
            if first != b'\xef\xbb\xbf':
                stream.seek(0)
            if not any(chunk.strip() for chunk in iter(lambda: stream.read(65536), b'')):
                return None
    return digest


def inventory(project):
    """Supplementary disk observations only. Never touch a live EDA session."""
    data = {}
    for folder in ('03-元器件与资料', '04-EDA工程', '06-检查与测试'):
        base = project/folder
        safe(base)
        if not base.exists():
            continue
        def on_error(exc):
            raise exc
        for parent, dirs, files in base.walk(on_error=on_error):
            for child in dirs:
                safe(parent/child)
            for name in files:
                f = parent/name
                if f.suffix.lower() == '.md' or (folder.startswith('03-') and
                        'bom' not in f.relative_to(base).as_posix().lower() and
                        '物料' not in name):
                    continue
                data[f.relative_to(project).as_posix()] = checksum(f)
    return data


def verify_inputs(project, tasks, key):
    """Check transitive prerequisites too, including jobs already in progress."""
    pending, seen = [key], set()
    while pending:
        name = pending.pop()
        if name in seen:
            continue
        seen.add(name)
        row = tasks[name]
        pending.extend(row['依赖'])
        for ref, old in row.get('关键输入', {}).items():
            check(old and content_digest(project/local(ref)) == old,
                  f'关键输入缺失或变化 {name} {ref}，须复核')
        if name == key or row['状态'] != '已完成':
            continue
        check(row.get('证据'), '前置证据缺失 '+name)
        for ref in row['证据']:
            current = content_digest(project/local(ref))
            check(current, '前置证据缺失或为空 '+ref)
            old = row.get('完工证据摘要', {}).get(ref)
            if old and current == old:
                continue
            # For Q&A, allow only a verified unchanged prefix after normal re-read.
            n = row.get('完工问答长度')
            if old and n and ref == '01-需求与讨论/Q&A.md':
                text = read(project/ref).strip()
                if text[n:n+1] == '\n' and hashlib.sha256(text[:n].encode()).hexdigest() == old:
                    print('共享问答追加，原段未改，仍须核实新决定的适用范围',ref)
                    continue
            check(False, '前置证据版本变化或无原摘要，须复核 '+ref)


def inputs(project, state):
    paths = [Path(x) for x in ['AGENTS.md', 'Architecture.md', '项目索引.md',
             '03-开发工具/Skill管理与索引.md', '01-管理与规范/规则与文档索引.md']]
    paths += [Path('.agents/skills') / x / 'SKILL.md' for x in SKILLS]
    paths += list(Path('01-管理与规范').glob('*.md'))
    paths += list(Path('.agents/skills').glob('*/SKILL.md'))
    paths += [project/'README.md', project/'AGENTS.md']
    paths += list((project/'01-需求与讨论').rglob('*.md'))
    paths += list((project/'02-方案与设计').rglob('*.md'))
    paths += list((project/'06-检查与测试').rglob('*.md'))
    data = {f.as_posix(): checksum(f) for f in paths}
    data['状态正文'] = hashlib.sha256(state.strip().encode()).hexdigest()
    return data


def overlaps(a, b):
    x, y = Path(a.casefold()), Path(b.casefold())
    return (x.is_relative_to(y) or y.is_relative_to(x)
            or x.parts[0] == y.parts[0] == '04-eda工程')


def blockers(tasks, key):
    t = tasks[key]
    reasons = ['前置未完成 ' + d for d in t['依赖'] if tasks[d]['状态'] != '已完成']
    for other, row in tasks.items():
        if other != key and row['状态'] in ('进行中', '阻断'):
            if any(overlaps(a, b) for a in t['写入'] for b in row['写入']):
                reasons.append('写入冲突 ' + other)
    return reasons


def evidence(project, name):
    check(name.strip(), '缺少证据路径')
    f = project / local(name)
    check(f != project/'项目状态.md', '审查依据需引用独立的已有记录')
    check(content_digest(f), '缺少证据 ' + str(f))
    return f.relative_to(project).as_posix()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('action', choices='plan start checkpoint pause resume recover audit block reopen finish cancel'.split())
    ap.add_argument('project')
    ap.add_argument('id', nargs='?')
    for k in ['owner', 'note', 'evidence', 'reviewer', 'approval', 'review']:
        ap.add_argument('--'+k, default='')
    for k in ['after', 'write', 'expect', 'input']:
        ap.add_argument('--'+k, action='append', default=[])
    ap.add_argument('--risk', choices=['R'+str(i) for i in range(5)])
    ap.add_argument('--accepted', action='store_true')
    ap.add_argument('--reread', action='store_true')
    ap.add_argument('--reason',choices='短期中断 项目切换 等待外部条件 技术阻断 需求暂缓 长期暂停 异常中断'.split())
    ap.add_argument('--condition',default='')
    ap.add_argument('--hook-root', type=Path, help='只读核对指定项目目录，返回保守状态码')
    a = ap.parse_args()
    if a.hook_root:
        check(a.action in ('recover', 'audit') and not a.id, 'Hook 只允许整项目只读检查')
    check(a.action=='pause' or not (a.reason or a.condition),'暂停参数仅用于 pause')
    op, key = a.action, a.id
    p = lightweight(a.project)
    check(p is not None, '项目必填')
    if a.hook_root:
        check(p.resolve() == a.hook_root.resolve(), 'Hook 目标不一致')
    state = p/'项目状态.md'
    safe(state)
    pending=state.with_suffix('.pending')
    incomplete = pending.exists()
    if incomplete:
        print('检测到未完成写入，请人工比对',pending)
        check(op=='recover','存在未完成写入，禁止修改或放行')
    raw = read(state)
    uid = re.search(r'^永久编号：(.*)$', read(p/'README.md'), re.M)[1]
    before, marker, rest = raw.partition(BEGIN)
    check(raw.count(HEADER) == int(bool(marker)), '快照标记异常，先人工核实')
    if marker:
        body, end, tail = rest.partition(END)
        check(end and '## 调度事件' in before, '调度快照不完整')
        db = json.loads(body)
        check(db['项目'] == uid and db['格式'] == 1, '编号或格式不符')
    else:
        check('## 调度事件' not in raw,'存在调度事件但快照缺失，请核对历史')
        db, tail = {'格式':1, '项目':uid, '任务':{}, '基线':{}}, ''
    tasks = db['任务']
    now = inputs(p, before+tail)
    check(not a.owner or (a.owner.strip() and '\\n' not in a.owner and HEADER not in a.owner), '责任人无效')
    check(not (a.after or a.write or a.expect or a.input or a.owner) or op=='plan', '任务范围只能在 plan 声明')
    diff = sorted(k for k in now.keys() | db['基线'].keys()
                  if now.get(k) != db['基线'].get(k)) if marker else []
    for row in tasks.values():
        if row['状态'] in ('待办','进行中','阻断'):
            row['待重读']=sorted(set(row.get('待重读',[])) | set(diff))
    if diff:
        print('需重读并复核权限、阻断与版本：', *diff, sep='\n')
    qa = '01-需求与讨论/Q&A.md'
    logprefix = (p/'01-需求与讨论/交流记录').as_posix()+'/'
    if any(x.startswith(logprefix) for x in diff):
        db['问答待同步']=db['基线'].get((p/qa).as_posix())
    if '问答待同步' in db:
        f = p/qa
        if checksum(f) and checksum(f)!=db['问答待同步'] and read(f).strip():
            del db['问答待同步']
        else:
            print('原始交流变化，Q&A 未见同步，请核对内容')
    # Unregistered changes are discovery hints. Only declared dependencies block a task.
    observed = None
    if not marker or op in ('recover', 'audit') or (op=='checkpoint' and a.reread and a.accepted):
        observed = inventory(p)
        old = db.get('磁盘观察', {})
        if marker and '磁盘观察' not in db:
            print('原快照无磁盘观察基线，须核对关键输入，不能推定未变')
        for ref in sorted(old.keys() | observed.keys()):
            if ref not in old or ref not in observed or old[ref] != observed[ref]:
                kind = '新增' if ref not in old else '缺失' if ref not in observed else '变化'
                print('磁盘输入待核', kind, ref)
    paused=db.get('项目暂停')
    if paused:
        print('项目暂停中',paused)
    if op in ('recover', 'audit'):
        check(not key or key in tasks, '未知任务')
        print('当前状态原文：',state,'\n',before.partition('## 调度事件')[0]+tail)
        print('最近事件', *before.partition('## 调度事件')[2].splitlines()[-6:],sep='\n')
        print('必读入口：AGENTS.md、Architecture.md、规则与文档索引、项目索引、Skill管理与索引')
        print('按 AGENT-003 补读全部适用正文及项目决定；恢复不自动开工。')
        failed = '问答待同步' in db
        flagged = incomplete or not marker or not tasks or bool(diff or paused) or '磁盘观察' not in db or old != observed
        if any(row['状态']=='待办' for row in tasks.values()):
            flagged = True
            print('待办未完成，结构结果不可用于项目验收')
        if re.search(r'(?im)^\s*(?:[-*]\s*)?(?:答[：:]\s*)?(?:已处理|已完成|TODO|待补充|略|TBD)[。.]?\s*$',
                     read(p/qa)):
            flagged = True
            print('Q&A 疑似占位，请核实原始问答，不能据此认定答复或授权')
        print('范围限制：未判定语义、工程验收、发布授权或未保存的 EDA 改动')
        for name, t in tasks.items():
            if key and name != key:
                continue
            print(name, t['状态'], t['责任人'], t['风险'], t['目标'], t['接续'], blockers(tasks, name))
            print('写入范围', t['写入'], '依赖', t['依赖'])
            if t.get('关键输入'):
                print('登记关键输入', *t['关键输入'])
            if t['状态'] in ('待办','进行中','阻断'):
                try:
                    verify_inputs(p, tasks, name)
                except SystemExit as exc:
                    print(name, '依赖待复核', exc)
                    failed = True
            if t['状态'] in ('进行中','阻断'):
                gaps = missing(p, t)
                print('待核实更新', gaps)
                failed |= bool(gaps) or t['状态']=='阻断'
            if t.get('待重读'):
                print('本任务待重读',t['待重读'])
                failed = True
            for f in t.get('证据', []):
                digest = content_digest(p/local(f))
                if not digest:
                    print('证据缺失', f)
                    failed = True
                elif f in t.get('完工证据摘要',{}) and digest!=t['完工证据摘要'][f]:
                    flagged = True
                    print('历史证据版本已变化，请对照完工基线',f)
        docs(p)
        if a.hook_root:
            check(not flagged and not failed, 'Hook 待复核')
        if op == 'audit':
            check(not paused and marker and tasks and not failed and not diff, '审计待复核，不得据此放行')
            print('结构核查通过，仍需 S17 语义核查')
        return
    check_project_write(p)
    def save(entry):
        nonlocal before
        if not marker:
            before=before.rstrip()+'\n\n## 调度事件\n\n'
        before=before.rstrip()+'\n'+entry+'\n\n'
        check(inputs(p,raw.partition(BEGIN)[0]+tail)==now,'执行中依据已变化，请恢复后重试')
        if observed is not None:
            # This is a project-wide discovery baseline, not an approval of other jobs.
            db['磁盘观察'] = observed
        if op in ('start','reopen','finish'):
            verify_inputs(p, tasks, key)
        if op in ('plan', 'checkpoint') and tasks[key]['状态'] in ('待办','进行中','阻断'):
            for ref, digest in tasks[key].get('关键输入', {}).items():
                if op == 'plan' or (a.accepted and a.reread):
                    check(content_digest(p/local(ref)) == digest, '关键输入在登记时变化 '+ref)
        if op == 'finish':
            for ref, digest in tasks[key]['完工证据摘要'].items():
                check(content_digest(p/local(ref)) == digest, '完工证据在登记时变化 '+ref)
        db['基线']=now.copy()
        db['基线']['状态正文']=hashlib.sha256((before+tail).strip().encode()).hexdigest()
        data=json.dumps(db,ensure_ascii=False,separators=(',',':'))
        change(state,raw,before+BEGIN+data+END+tail)
        print(entry)
        check(read(state)==before+BEGIN+data+END+tail, '调度记录回读不一致')

    if op in ('pause','resume'):
        check(not key and not a.risk,'项目暂停或恢复不带任务编号及风险参数')
        check(a.note.strip() and all(x not in a.note+a.condition for x in
              ('\n','\r',HEADER,'## 调度事件',FENCE)), '需提供有效单行说明')
        stamp=datetime.datetime.now().astimezone().isoformat(timespec='seconds')
        if op=='pause':
            check(not paused,'项目已暂停')
            check(a.reason and a.condition.strip(),'需指定暂停类型和恢复条件')
            db['项目暂停']={'时间':stamp,'类型':a.reason,'说明':a.note,'恢复条件':a.condition}
            save(f'- {stamp} · 项目暂停 · {a.reason} · {a.note} · 恢复条件：{a.condition}')
        else:
            check(paused,'项目未暂停')
            check(a.reread and a.accepted,'须重读并核实恢复条件与有效权限')
            check('问答待同步' not in db,'先同步 Q&A')
            docs(p)
            del db['项目暂停']
            save(f'- {stamp} · 恢复项目调度 · {a.note} · 不解除任务阻断')
        return
    check(not paused or op in ('checkpoint','block','cancel'),'项目暂停中，不能启动或放行任务')
    check(key and re.fullmatch(r'[A-Za-z0-9_-]{1,40}', key), '任务编号无效')
    check(all(not any(bad in value for bad in (HEADER,'## 调度事件','\\n','\\r',FENCE))
              for value in [a.note,a.owner,a.reviewer]+a.write+a.expect+a.input), '字段含保留标记或换行')
    check(a.note.strip() and '\n' not in a.note and '\r' not in a.note and HEADER not in a.note,
          '用 --note 写明本次依据、结果或下一步，限单行')
    if a.risk and op not in ('plan','block'):
        sys.exit('仅 plan 或 block 可指定风险')
    if tasks.get(key,{}).get('待重读') and op not in ('checkpoint','block','cancel'):
        sys.exit('本任务尚未复核变化，先 recover 并 checkpoint')
    if diff and op not in ('checkpoint','block','cancel','plan'):
        sys.exit('依据发生变化，先 recover，再逐项核实并 checkpoint')
    if op == 'plan':
        check(key not in tasks and a.owner.strip() and a.risk, '任务已存在或缺少责任人、风险')
        check(all(d in tasks for d in a.after), '前置任务必须已登记')
        writes = [local(x) for x in a.write]
        expected = [local(x) for x in a.expect]
        for x in writes+expected:
            safe(p/x)
            check(x.casefold()!='项目状态.md', '项目状态由主控统一写入')
        check(all(any(Path(x.casefold()).is_relative_to(Path(w.casefold())) for w in writes)
                  for x in expected), '应更新文件超出写入范围')
        if a.note.startswith('只读'):
            check(not writes, '只读任务不得登记写入范围')
        if not writes:
            check(a.note.startswith('只读'), '请指定 --write 或以只读开头')
        else:
            check(expected, '写任务至少指定一项 --expect')
        declared = {}
        for value in a.input:
            ref = local(value)
            check(ref.casefold() != '项目状态.md' and not any(
                  Path(ref.casefold()).is_relative_to(Path(w.casefold())) for w in writes),
                  '关键输入必须独立于本任务输出和项目状态')
            declared[ref] = content_digest(p/ref)
            check(declared[ref], '关键输入缺失或为空 '+ref)
        tasks[key] = dict(关键输入=declared, 责任人=a.owner, 目标=a.note, 风险=a.risk, 依赖=a.after,
                          写入=writes, 应更新=expected, 状态='待办', 接续=a.note)
    check(key in tasks, '未知任务')
    t = tasks[key]
    high = t['风险'] in ('R3','R4')
    if op in ('start','reopen','finish'):
        verify_inputs(p, tasks, key)
    if op in ('reopen','finish'):
        check('问答待同步' not in db,'先核实原始交流并同步 Q&A')
        check(t['状态'] == ('阻断' if op=='reopen' else '进行中'), '任务状态不符')
        check(not blockers(tasks,key), '依赖或写入冲突')
        docs(p)
        refs = [evidence(p,a.evidence)]
        if t['风险']=='R2':
            check(a.accepted, 'R2 需主控复核 --accepted')
        if high:
            check(a.reviewer.strip() and a.reviewer.strip().casefold()!=t['责任人'].strip().casefold(),
                  '需要独立审查人')
            refs.append(evidence(p,a.review))
            check(refs[0].casefold()!=refs[1].casefold(), '独立复核需单独依据')
            if t['风险']=='R4':
                approval = evidence(p,a.approval)
                check(approval.casefold() not in {x.casefold() for x in refs}, '用户确认需单独依据')
                refs.append(approval)
            check(len({content_digest(p / ref) for ref in refs}) == len(refs),
                  '独立复核、执行和确认不得使用相同内容的副本')
            check(a.accepted, '需要主控核实原文并验收')
        t['证据'] = list(dict.fromkeys(t.get('证据',[])+refs))
        if op=='finish':
            gaps = missing(p,t)
            check(not gaps, '未见必要更新：'+str(gaps))
            t['状态']='已完成'
        else:
            t['状态']='进行中'
    elif op=='start':
        check(t['状态']=='待办', '只能启动待办')
        check(not blockers(tasks,key), str(blockers(tasks,key)))
        t['起始摘要']={x:checksum(p/x) for x in t['应更新']}
        t['状态']='阻断' if high else '进行中'
    elif op=='block':
        check(t['状态'] in ('进行中','阻断'), '不能阻断当前状态')
        if a.risk:
            t['风险']=max(t['风险'],a.risk)
        t['状态']='阻断'
    elif op=='cancel':
        check(t['状态'] in ('待办','进行中','阻断'), '已结束')
        t['状态']='已取消'
    elif op=='checkpoint':
        check(t['状态'] in ('待办','进行中','阻断') or
              (diff and not any(row['状态'] in ('待办','进行中','阻断') for row in tasks.values())), '已结束')
        check(not diff or a.reread,'变化需重读')
        check(not t.get('待重读') or a.reread, '需实际重读后传 --reread')
        if t.get('关键输入') and t['状态'] in ('待办','进行中','阻断'):
            for ref, old in list(t['关键输入'].items()):
                current = content_digest(p/local(ref))
                if current != old:
                    check(current and a.reread and a.accepted,
                          '关键输入缺失或变化，须补证并复核后 --reread --accepted')
                    t.setdefault('输入复核历史', []).append([ref, old, current, a.note])
                    t['关键输入'][ref] = current
        t['待重读']=[]
    if op=='finish':
        t['完工证据摘要']={f:content_digest(p/local(f)) for f in t['证据']}
        check(all(t['完工证据摘要'].values()), '完工证据为空或已缺失')
        if qa in t['证据']:
            t['完工问答长度'] = len(read(p/qa).strip())
    t['接续']=a.note
    stamp=datetime.datetime.now().astimezone().isoformat(timespec='seconds')
    entry=f"- {stamp} · {key} · {op} · {t['责任人']} · {t['状态']} · {a.note}"
    if op in ('finish','reopen'):
        entry += ' · '+str(refs)+' '+a.reviewer
    if op=='checkpoint' and a.reread and a.accepted:
        entry += ' · 已更新磁盘观察基线，其他任务仍须分别核实'
    if op=='cancel':
        t['待重读']=[]
    save(entry)
    if t['状态'] in ('进行中','阻断'):
        print('待核实更新',missing(p,t))



def missing(p,t):
    return [x for x,old in t['起始摘要'].items() if checksum(p/x) in (None,old)
            or (p/x).stat().st_size==0 or (x.lower().endswith('.md') and not read(p/x).strip())]


if __name__=='__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError) as exc:
        sys.exit('调度未完成，请核对现场：'+str(exc))
