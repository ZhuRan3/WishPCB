"""离线重放指定单网试验的原始回读。仅复核端点与实体，不能证明保存或 DRC。"""
import json
import sys
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "嘉立创EDA-CLI"))
from 器件核验 import verify_pair
from reconcile_batch import load, require, unique


def replay(folder):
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


if __name__ == "__main__":
    replay(Path(sys.argv[1]))
