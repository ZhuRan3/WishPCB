"""当前构建的会话清单与目标消歧。只查询，绝不推断写入权。"""
import argparse
import json
from pathlib import Path
import sys

from eda_execution import EdaCli, CliError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "自动化脚本"))
from reconcile_batch import label, require, unique


def index_sessions(rows):
    require(isinstance(rows, list), "会话清单格式异常")
    result = {}
    for item in rows:
        require(isinstance(item, dict), "会话信息异常")
        key = item.get("sessionId")
        require(label(key) and key not in result, "会话标识缺失或重复")
        require(item.get("status") in ("alive", "closed"), "存在非稳定状态")
        if item["status"] == "alive":
            require(item.get("origin") in ("cli", "user") and type(item.get("headless")) is bool,
                    "活动会话来源或显示模式异常")
        result[key] = item
    return result


def local_file(value):
    require(label(value) and "\x00" not in value, "工程路径为空或无效")
    path = Path(value)
    require(path.is_absolute() and not path.drive.startswith("\\\\") and ".." not in path.parts,
            "需要本机绝对路径")
    require(path.resolve(strict=True) == path and path.is_file(), "路径重定向或文件异常")
    return path


def select(rows, target):
    expected = local_file(str(target))
    require(expected.suffix.lower() == ".eprj3", "仅支持 eprj3")
    matches = []
    for item in index_sessions(rows).values():
        if item["status"] == "alive" and local_file(item.get("path")) == expected:
            matches.append(item)
    require(len(matches) == 1, "活动目标缺失或不唯一")
    return matches[0]


class SessionReader(EdaCli):
    def sessions(self):
        if self.build is None:
            self.verify_build()
        response = self._run("session", "list")
        envelope = json.loads(response.stdout, object_pairs_hook=unique)
        require(response.returncode == 0 and isinstance(envelope, dict) and envelope.get("ok") is True,
                "会话查询失败")
        rows = envelope.get("value")
        index_sessions(rows)
        return rows

    def inspect(self, target=None):
        self.verify_build()
        first = self.sessions()
        second = self.sessions()
        require(index_sessions(first) == index_sessions(second), "会话清单变化")
        alive = sum(s["status"] == "alive" for s in second)
        summary = dict(build=self.build, alive=alive, closed=len(second)-alive,
                       status="inventory" if alive else "no_active_session",
                       write_authorized=False, unsaved="unknown")
        if target is not None:
            match = select(second, target)
            summary.update(status="path_matched", origin=match["origin"], headless=match["headless"])
        return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", help="操作者指定的本机 eprj3 绝对路径")
    args = parser.parse_args()
    try:
        print(json.dumps(SessionReader().inspect(args.target)))
        return 0
    except (CliError, ValueError, OSError, RuntimeError, TypeError):
        print(json.dumps(dict(status="unverified", write_authorized=False,
                              reason="版本、会话清单或目标需人工核实"), ensure_ascii=False))
        return 2


if __name__ == "__main__":
    sys.exit(main())
