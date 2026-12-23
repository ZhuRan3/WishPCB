"""B09-006：仅在临时目录模拟 64 个 LED 对象，不调用 EDA。"""
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

script = Path(__file__).resolve().parents[2] / '自动化脚本/reconcile_batch.py'
rows = [dict(key=f'LED{i+1}', net=f'D{i}', x=str(i % 8 * 10), y=str(i // 8 * 10))
        for i in range(64)]
plan = dict(project='P1', document='PCB1', baseline='RevA', batch='B1', unit='mm', objects=rows)
actual = dict(plan, complete=True, in_flight=False, objects=rows[:40])
with TemporaryDirectory() as temp:
    src, dst = [Path(temp) / name for name in ('计划 & (1).json', '读回 数据.json')]
    src.write_text(json.dumps(plan), encoding='utf-8-sig')

    def run(value, code):
        dst.write_text(value if isinstance(value, str) else json.dumps(value), encoding='utf8')
        before = src.read_bytes(), dst.read_bytes()
        p = subprocess.run([sys.executable, '-X', 'utf8', script, src, dst], capture_output=True,
                           encoding='utf8', timeout=10)
        assert p.returncode == code, (p.stderr, p.stdout)
        assert before == (src.read_bytes(), dst.read_bytes())
        result = json.loads(p.stdout)
        assert result['status'] == ['matched', 'partial', 'blocked'][code]
        return result

    partial = run(actual, 1)
    assert len(partial['matched']) == 40
    assert set(partial['missing']) == {r['key'] for r in rows[40:]}
    simulated = actual['objects'] + [r for r in rows if r['key'] in partial['missing']]
    final = dict(actual, objects=simulated[::-1])
    assert len(run(final, 0)['matched']) == 64
    assert run(final, 0)['missing'] == []
    for field in ('project', 'document', 'baseline', 'batch', 'unit'):
        run(dict(actual, **{field: 'other'}), 2)
    for changes in ({'complete': False}, {'in_flight': True}, {'in_flight': None},
                    {'objects': rows + [rows[0]]}, {'objects': [{'key': 'LED1'}]}):
        run(dict(actual, **changes), 2)
    for field in ('net', 'x', 'y'):
        conflict = dict(rows[0], **{field: 'changed'})
        assert run(dict(actual, objects=[conflict] + rows[1:40]), 2)['conflicts'] == ['LED1']
    assert run(dict(actual, objects=rows + [dict(rows[0], key='LED65')]), 2)['unexpected'] == ['LED65']
    run('{"objects":[],"objects":[]}', 2)
    run('{', 2)
    assert set(Path(temp).iterdir()) == {src, dst}
print('CLI 批次隔离比对通过：40 匹配、24 缺失、模拟补齐后 64 匹配，冲突及证据缺口阻断。')
