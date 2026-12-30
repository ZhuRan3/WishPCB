"""离线重放指定单网试验的原始回读。仅复核端点与实体，不能证明保存或 DRC。"""
import json
import sys
from copy import deepcopy
from math import isclose
from hashlib import sha256
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "嘉立创EDA-CLI"))
from 器件核验 import verify_pair
from reconcile_batch import load, require, unique


def check_geometry(route, board):
    require(len(route["tracks"]) == 1 and len(route["outlines"]) == 1, "单网须有一线一框")
    track, = route["tracks"]
    require((track["net"], track["layer"], track["width"]) == ("LAB_LED", 1, 10),
            "走线网络、层或线宽异常")
    pads = [p for part in board["components"] for p in part["pads"]]
    target = sorted((p["x"], p["y"]) for p in pads if p["net"] == "LAB_LED")
    ends = sorted([track["start"], track["end"]])
    require(len(target) == 2 and all(len(end) == 2 and
            all(isclose(a,b,rel_tol=0,abs_tol=1e-8) for a,b in zip(end,pad))
            for end,pad in zip(ends,target)), "线端不匹配实体焊盘")
    shape,x,y,w,h,angle,radius = route["outlines"][0]["polygon"]
    require(shape == "R" and angle == radius == 0 and
            all(x < p["x"] < x+w and y-h < p["y"] < y for p in pads), "矩形板框异常")


def check_sources(folder, hashes):
    folder = folder.resolve(strict=True)
    project, = folder.glob("Lab-*/*.eprj3")
    sheet, = project.parent.rglob("*.esch2")
    pcb, = project.parent.rglob("*.epcb2")
    paths = [project,sheet,pcb]
    require(isinstance(hashes,dict) and set(hashes) ==
            {p.relative_to(project.parent).as_posix() for p in paths}, "必须完整覆盖三份源文件")
    for path in paths:
        require(path.resolve() == path.absolute() and path.is_file() and path.stat().st_size > 0 and
                sha256(path.read_bytes()).hexdigest() == hashes[path.relative_to(project.parent).as_posix()],
                "源文件更改或路径异常")


def replay(folder, full=False):
    sch, pcb = (load(folder / (side + "-netlist.json")) for side in ("sch", "pcb"))
    events = [json.loads(line, object_pairs_hook=unique) for line in
              (folder / "evidence.jsonl").read_text(encoding="utf8").splitlines()]
    def single(step):
        matches = [e["result"] for e in events if e.get("step") == step and "result" in e]
        require(len(matches) == 1, "回读证据缺少或重复 " + step)
        return matches[0]
    board = single("read-pcb")
    require(single("read-sch")["netlist"] == sch and board["netlist"] == pcb, "文件与原始记录不同")
    require(single("eco")["imported"] is True, "ECO 未确认")
    verify_pair(sch, board)
    if full:
        require(not any(e.get("event") == "failure" for e in events), "存在中断，需人工复核")
        projects = [e["project"] for e in events if e.get("step") in ("initial", "reopened")]
        require(len(projects) == 2 and projects[0] == projects[1] and
                projects[0]["project"] == sch["projectId"], "重开工程身份不一致")
        closed = [e["session"] for e in events if e.get("event") == "session_closed"
                  and e.get("other_sessions_unchanged") is True]
        require(closed == ["lab-1", "lab-2"], "会话未完成回收")
        require(single("reopen-sch")["netlist"] == sch and single("reopen-pcb") == board,
                "重开回读不一致")
        route = single("route")
        check_geometry(route, board)
        require(route["saved"] is True and single("reopen-route") ==
                {k: route[k] for k in ("tracks", "outlines")}, "重开布线回读不一致")
        require(single("drc") == {"passed": True, "groups": []}, "DRC 结论异常")
        hashes, = [e["saved_files"] for e in events if "saved_files" in e]
        check_sources(folder, hashes)
        require(load(folder / "pcb-drc.json") == single("drc"), "DRC 文件与事件不符")
        print("PASS 重开身份、网表、几何、DRC 记录、双会话回收和当前源文件摘要")
    for case in ("identity", "short", "polarity", "value", "owner", "duplicate", "missing", "wrong_fp"):
        s, b = deepcopy(sch), deepcopy(board)
        c = {item["props"]["Designator"]: item for item in s["components"].values()}
        part = b["components"][0]
        if case == "identity":
            b["netlist"]["projectId"] += "-other"
        elif case == "short":
            c["R1"]["pinInfoMap"]["1"]["net"] = "LAB_LED"
        elif case == "polarity":
            c["LED1"]["pinInfoMap"]["2"]["name"] = "A"
        elif case == "value":
            c["R1"]["props"]["Value"] = "1Ω"
        elif case == "owner":
            part["pads"][0]["owner"] = "other"
        elif case == "duplicate":
            part["pads"].append(deepcopy(part["pads"][1]))
        elif case == "missing":
            part["pads"].pop()
        else:
            part["footprint"]["name"] += "-other"
        try:
            verify_pair(s, b)
        except ValueError:
            continue
        raise AssertionError("未拦截 " + case)
    print("PASS 单网原始记录与两份网表一致，已拒绝 8 项变异。")


def negative_checks(folder):
    """只改临时副本。每种失败必须命中预期检查，防止无关异常冒充通过。"""
    from tempfile import TemporaryDirectory
    from shutil import copytree
    from 单网导出核验 import check_exports

    def rejected(action, diagnostic):
        try:
            action()
        except ValueError as exc:
            if diagnostic in str(exc):
                return
            raise
        raise AssertionError("反例未拦截 " + diagnostic)

    check_exports(folder / "exports", load(folder / "export-results.json"))
    with TemporaryDirectory() as temp:
        work = copytree(folder, Path(temp) / "样例")
        log = work / "evidence.jsonl"
        original = log.read_text(encoding="utf8")
        for case, reason in (("line","一线一框"), ("layer","线宽异常"), ("end","线端不匹配"),
                             ("outline","矩形板框异常"), ("empty","完整覆盖"), ("partial","完整覆盖")):
            events = list(map(json.loads, original.splitlines()))
            for e in events:
                if e.get("step") in ("route","reopen-route") and "result" in e:
                    result = e["result"]
                    if case == "line":
                        result["tracks"] = []
                    elif case == "layer":
                        result["tracks"][0]["layer"] = 2
                    elif case == "end":
                        result["tracks"][0]["end"][0] += 1
                    elif case == "outline":
                        result["outlines"][0]["polygon"][2] -= 1000
                if "saved_files" in e:
                    if case == "empty":
                        e["saved_files"].clear()
                    elif case == "partial":
                        e["saved_files"].popitem()
            log.write_text("".join(json.dumps(e)+"\n" for e in events), encoding="utf8")
            rejected(lambda: replay(work, True), reason)
        import csv
        source = work / "exports/coordinates.tsv"
        with source.open(encoding="utf-16", newline="") as f:
            table = list(csv.reader(f,delimiter="\t"))
        for axis in ("Pad X","Pad Y"):
            for row in (1,2):
                changed = deepcopy(table)
                changed[row][changed[0].index(axis)] = "600mm"
                with source.open("w",encoding="utf-16",newline="") as f:
                    csv.writer(f,delimiter="\t").writerows(changed)
                evidence = load(work / "export-results.json")
                evidence["coordinates"]["sha256"] = sha256(source.read_bytes()).hexdigest()
                rejected(lambda: check_exports(work / "exports", evidence), "1 脚坐标")
    print("PASS 六个几何及摘要反例、四个重新计算摘要的坐标反例")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("folder",type=Path)
    parser.add_argument("--full",action="store_true")
    parser.add_argument("--negative",action="store_true")
    args = parser.parse_args()
    replay(args.folder, args.full or args.negative)
    if args.negative:
        negative_checks(args.folder)
