"""B09-006 离线创建批次比对。只读两个规范化 JSON 文件，不连接 EDA。"""
import argparse
import json
import sys
from pathlib import Path


TARGET = ("project", "document", "baseline", "batch", "unit")
SNAPSHOTS = {
    "plan": frozenset((*TARGET, "objects")),
    "observed": frozenset((*TARGET, "objects", "complete", "in_flight")),
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f'重复字段 {key}')
        result[key] = value
    return result


def load(path):
    data = json.loads(path.read_text(encoding='utf-8-sig'), object_pairs_hook=unique)
    require(isinstance(data, dict), '输入必须为对象')
    return data


def label(value):
    return isinstance(value, str) and bool(value) and value == value.strip()


def index(rows):
    require(isinstance(rows, list), 'objects 必须为数组')
    result = {}
    for row in rows:
        require(isinstance(row, dict) and label(row.get('key')), '对象缺少稳定 key')
        key = row['key']
        require(key not in result, f'重复对象 {key}')
        require(len(row) > 1 and all(label(k) and label(v) for k, v in row.items()),
                f'{key} 属性须为非空规范化字符串')
        result[key] = row
    return result


def compare(plan, observed):
    for role, data in (("plan", plan), ("observed", observed)):
        require(isinstance(data, dict) and data.keys() == SNAPSHOTS[role],
                role + " 快照字段不符，须核对上游状态及输入来源")
    for field in TARGET:
        require(label(plan.get(field)) and plan[field] == observed.get(field),
                f'{field} 缺失或不一致')
    require(observed.get('complete') is True, '回读范围未确认完整')
    require(observed.get('in_flight') is False, '在途操作未排除')
    expected = index(plan.get('objects'))
    actual = index(observed.get('objects'))
    require(expected, '计划为空')
    same = sorted(k for k in expected.keys() & actual.keys() if expected[k] == actual[k])
    changed = sorted(k for k in expected.keys() & actual.keys() if expected[k] != actual[k])
    missing = sorted(expected.keys() - actual.keys())
    extra = sorted(actual.keys() - expected.keys())
    status = 'blocked' if changed or extra else 'partial' if missing else 'matched'
    return {'status': status, 'matched': same, 'missing': missing,
            'conflicts': changed, 'unexpected': extra}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('plan', type=Path)
    parser.add_argument('observed', type=Path)
    args = parser.parse_args()
    try:
        report = compare(load(args.plan), load(args.observed))
    except (OSError, ValueError) as exc:
        report = {'status': 'blocked', 'reason': str(exc)}
    print(json.dumps(report, ensure_ascii=False))
    return {'matched': 0, 'partial': 1, 'blocked': 2}[report['status']]


if __name__ == '__main__':
    sys.exit(main())
