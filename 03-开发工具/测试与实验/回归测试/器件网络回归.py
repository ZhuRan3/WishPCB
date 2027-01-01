"""隔离逻辑样例，编号为合成约定，不能视为实物极性或装配依据。"""
from pathlib import Path
from copy import deepcopy
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"自动化脚本"))
from check_nets import compare

intent = dict(project="SIM-LED", scope="loop", baseline="R1", complete=True, in_flight=False,
              role="intent", fixed_names=["VUSB", "GND"], nets={
    "VUSB": [["J1","1"], ["SW1","1"]],
    "SW": [["SW1","2"], ["R1","1"]],
    "LIGHT": [["R1","2"], ["D1","1"]],
    "GND": [["D1","2"], ["J1","2"]],
})
sch, pcb = deepcopy(intent), deepcopy(intent)
sch["role"], pcb["role"] = "schematic", "pcb"
for observed in (sch, pcb):
    del observed["fixed_names"]
pcb["nets"]["N3"] = pcb["nets"].pop("LIGHT")[::-1]
assert compare(intent, sch, pcb)["match"]
for side in ("schematic","pcb"):
    for case in ("swap","split","merge","missing","extra","name","duplicate","revision","pending","partial"):
        a, b = deepcopy(sch), deepcopy(pcb)
        data = a if side=="schematic" else b
        nets = data["nets"]
        if case=="swap":
            nets["VUSB"][0], nets["GND"][1] = nets["GND"][1], nets["VUSB"][0]
        if case=="split":
            nets["SW"] = [["SW1","2"],["TP1","1"]]
            nets["NEW"] = [["R1","1"],["TP2","1"]]
        if case=="merge": nets["VUSB"].extend(nets.pop("SW"))
        if case=="missing": del nets["SW"]
        if case=="extra": nets["STRAY"] = [["X1","1"],["X2","1"]]
        if case=="name": nets["FLOAT"] = nets.pop("GND")
        if case=="duplicate": nets["GND"].append(["J1","1"])
        if case=="revision": data["baseline"]="R0"
        if case=="pending": data["in_flight"]=True
        if case=="partial": data["complete"]=False
        try:
            assert not compare(intent,a,b)["match"], (side,case)
        except ValueError:
            assert case in ("duplicate","revision","pending","partial")
print("端点正例及两侧 20 个异常通过")
