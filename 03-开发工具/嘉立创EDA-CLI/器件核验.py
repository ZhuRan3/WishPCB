"""仅用于 R1、LED1 单网隔离样例。固定判据独立于几何选脚和实际网表。"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "自动化脚本"))
from check_nets import compare
from reconcile_batch import label, require

EXPECTED = {
    "R1": ("C21190", "0603WAF1001T5E", "R0603"),
    "LED1": ("C2286", "KT-0603R", "LED-SMD_L1.6-W0.8-R-RD"),
}


def snapshot(raw, role):
    require(raw["version"] == "2.0.0" and label(raw["projectId"]), "网表版本或工程异常")
    ids = {}
    nets = {}
    for uid, item in raw["components"].items():
        props = item["props"]
        ref = props["Designator"]
        require(ref in EXPECTED and ref not in ids and uid == props["Unique ID"], "位号或唯一标识异常")
        ids[ref] = uid
        require((props["Supplier Part"], props["Manufacturer Part"], props["FootprintName"])
                == EXPECTED[ref], ref + " 物料或封装不符")
        if ref == "R1":
            require(props["Value"] == "1kΩ", "阻值错误")
        pins = item["pinInfoMap"]
        require(set(pins) == {"1", "2"} and pins["1"]["net"] == "", ref + " 预留端或引脚集合异常")
        if ref == "LED1" and role == "schematic":
            require([pins[n]["name"] for n in ("1", "2")] == ["A", "K"], "LED 极性异常")
        for number, pin in pins.items():
            require(pin["number"] == number, "引脚映射异常")
            if pin["net"] != "":
                nets.setdefault(pin["net"], []).append([ref, number])
    require(ids.keys() == EXPECTED.keys(), "位号缺失")
    return dict(project=raw["projectId"], baseline="lab-v1", scope="R1-LED1", role=role,
                complete=True, in_flight=False, nets=nets), ids


def verify_sch(raw):
    data, ids = snapshot(raw, "schematic")
    require(data["nets"].keys() == {"LAB_LED"} and
            sorted(data["nets"]["LAB_LED"]) == [["LED1", "2"], ["R1", "2"]], "原理图端点错误")
    return data, ids


def verify_pair(raw, board):
    # 同一次同步调用链内比较。会话、修订与无在途前置条件由执行器负责。
    sch, ids = verify_sch(raw)
    pcb, pcb_ids = snapshot(board["netlist"], "pcb")
    require(ids == pcb_ids, "ECO 前后唯一标识不一致")
    intent = dict(project=raw["projectId"], baseline="lab-v1", scope="R1-LED1", role="intent",
                  complete=True, in_flight=False, fixed_names=["LAB_LED"],
                  nets={"LAB_LED": [["R1", "2"], ["LED1", "2"]]})
    result = compare(intent, sch, pcb)
    require(result["match"], str(result))
    parts = board["components"]
    require(sorted(c["ref"] for c in parts) == sorted(EXPECTED) and
            len({c["id"] for c in parts}) == 2, "PCB 器件异常")
    for c in parts:
        code, _, fp = EXPECTED[c["ref"]]
        require(c["code"] == code and c["footprint"]["name"] == fp, "PCB 实体物料异常")
        require(all(p["owner"] == c["id"] for p in c["pads"]) and
                sorted((p["number"], p["net"]) for p in c["pads"]) == [("1", ""), ("2", "LAB_LED")],
                "实体焊盘数量、归属或连接异常")
    return result
