"""SIM 会话接续结构自检。只读，不解释回答或授予权限。"""
import re
from pathlib import Path


def proxy(text):
    marker = "当前接续：真人至 QA-020 → SIM 代答 QA-021 至 QA-032 → 访谈结束"
    if re.findall(r"^当前接续：.*$", text, re.M) != [marker]:
        raise ValueError("代答边界冲突")
    human, sep, rest = text.partition("### QA-021 · SIM 代答 ·")
    if not sep or re.search(r"^### QA-\d+ · 待答", text, re.M):
        raise ValueError("代答入口缺失或仍有待答")
    ids = re.findall(r"^### (QA-\d+) · ", human, re.M)
    if ids != [f"QA-{i:03}" for i in range(2, 21)] or "QA-001" not in human:
        raise ValueError("真人访谈范围不完整")
    verify_answer(human, "QA-020")
    body = rest.split("## 工作流轨", 1)[0]
    rows = [line.strip("|").split("|") for line in body.splitlines() if line.startswith("|QA-")]
    if [r[0] for r in rows] != [f"QA-{i:03}" for i in range(21, 33)]:
        raise ValueError("代答重复、遗漏或越界")
    for r in rows:
        if (len(r) != 5 or r[2] != "SIM" or not r[4].strip()
                or r[3] not in re.findall(r"\b([A-C]) ", r[1])):
            raise ValueError("代答缺来源、依据或合法选项")
    if "用户原话" in body or re.search(r"^### QA-", body, re.M):
        raise ValueError("模拟回答不能成为用户答复")
    return "QA-020", "SIM-021..032 访谈结束"


def check(text):
    if "→ SIM 代答" in text:
        return proxy(text)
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
    verify_answer(text, last)
    return last, pending


def verify_answer(text, last):
    body = text.split(f"### {last} · ", 1)[1].split("\n", 1)[1]
    body = re.split(r"^#{1,3} ", body, maxsplit=1, flags=re.M)[0]
    if not re.search(r'用户原话“[^”\n]*[^”\s][^”\n]*”', body):
        raise ValueError("最新已答题缺少用户原话，请回查会话")


if __name__ == "__main__":
    report = Path(__file__).resolve().parents[1] / "测试报告/SIM-音乐频谱-会话演练.md"
    actual = report.read_text(encoding="utf-8-sig")
    print("现场", *check(actual))
    if "→ SIM 代答" in actual:
        for invalid in (actual.replace("|SIM|", "|用户|", 1),
                        actual.replace("|QA-022|", "|QA-021|", 1),
                        actual.replace("|SIM|B|", "|SIM|Z|", 1),
                        actual.replace("## 工作流轨", "用户原话“b”\n## 工作流轨")):
            try:
                check(invalid)
            except ValueError:
                continue
            raise AssertionError("代答反例未拦截")
        print("代答混淆、重复编号、非法选项、伪原话均已阻断")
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
