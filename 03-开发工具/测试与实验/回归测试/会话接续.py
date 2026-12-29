"""SIM 会话接续结构自检。只读，不解释回答或授予权限。"""
import re
from pathlib import Path


def check(text):
    pointers = re.findall(r"^当前接续：已答 (QA-[0-9]+) → 待答 (QA-[0-9]+)$", text, re.M)
    if len(pointers) != 1:
        raise ValueError("需要唯一的当前接续行")
    last, pending = pointers[0]
    rows = re.findall(r"^### (QA-[0-9]+) · (.+)$", text, re.M)
    ids = [key for key, title in rows]
    if len(set(ids)) != len(ids) or ids[-2:] != [last, pending]:
        raise ValueError("接续与问答顺序不符或编号重复")
    if [key for key, title in rows if title.startswith("待答 · ")] != [pending]:
        raise ValueError("待答标记不唯一或已失效")
    body = text.split(f"### {last} · ", 1)[1].split("\n", 1)[1]
    body = re.split(r"^#{1,3} ", body, maxsplit=1, flags=re.M)[0]
    if not re.search(r'用户原话“[^”\n]*[^”\s][^”\n]*”', body):
        raise ValueError("最新已答题缺少用户原话，请回查会话")
    return last, pending


if __name__ == "__main__":
    report = Path(__file__).resolve().parents[1] / "测试报告/SIM-音乐频谱-会话演练.md"
    print("现场", *check(report.read_text(encoding="utf-8-sig")))
    sample = """当前接续：已答 QA-004 → 待答 QA-005
### QA-004 · 音源
用户原话“D”
### QA-005 · 待答 · 静音
历史接续 QA-003"""
    check(sample)
    for invalid in (sample.replace("用户原话“D”", ""),
                    sample.replace("“D”", "“ ”"),
                    sample.replace("用户原话“D”", "") + "\n用户原话“B”",
                    sample + "\n" + sample.splitlines()[0],
                    sample.replace("004", "003", 1),
                    sample.replace("待答 · ", ""),
                    sample + "\n### QA-005 · 重复"):
        try:
            check(invalid)
        except ValueError:
            continue
        raise AssertionError(invalid)
    print("历史提示隔离及七个异常用例通过")
