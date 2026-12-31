"""不启动 EDA，多网双侧篡改与焊盘负例。"""
from pathlib import Path
import sys
import unittest
from copy import deepcopy

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"嘉立创EDA-CLI"))
import switch_loop as loop


def fixture():
    components, physical = {}, []
    expected = {"J1":["VIN","RETURN"], "R1":["LED_A","SW_OUT"],
                "LED1":["LED_A","RETURN"], "SW1":["VIN","SW_OUT"]}
    for ref,names in expected.items():
        code,model,fp = loop.PARTS[ref][:3]
        props = {"Designator":ref,"Unique ID":ref,"Supplier Part":code,"Manufacturer Part":model,
                 "FootprintName":fp,"Value":"1kΩ"}
        pins = {str(n):dict(number=str(n),net=name,name=["A","K"][n-1]) for n,name in enumerate(names,1)}
        components[ref] = dict(props=props,pinInfoMap=pins)
        pads = [dict(number=n,net=p["net"],owner=ref) for n,p in pins.items()]
        physical.append(dict(id=ref,code=code,ref=ref,pads=pads,footprint=dict(name=fp)))
    sch = dict(projectId="p",version="2.0.0",components=components)
    return sch, dict(components=physical,netlist=deepcopy(sch))


class Case(unittest.TestCase):
    def test_partial_eco(self):
        sch,pcb = fixture()
        pcb["netlist"]["components"].clear()
        with self.assertRaises(ValueError):
            loop.compare("p","rev",sch,pcb)

    def test_schema(self):
        empty=dict(ok=True,summary=dict(error=0,warning=0,info=0),problems=[])
        loop.schema_ok(empty)
        for bad in (dict(empty,ok=False),dict(empty,summary=dict(error=6,warning=0,info=0)),
                    dict(empty,summary=dict(error=0,warning=1,info=0),
                         problems=[dict(severity="warning",docType="FOOTPRINT",code="OTHER")])):
            with self.assertRaises(ValueError):
                loop.schema_ok(bad)

    def test_match(self):
        sch,pcb = fixture()
        result = loop.compare("p","rev",sch,pcb)
        self.assertEqual(result["status"], "matched")
        self.assertFalse(result["stage_approved"])
        self.assertFalse(result["write_authorized"])

    def test_each_endpoint(self):
        for name,pins in loop.NETS.items():
            for ref,n in pins:
                for side in ("sch","pcb","both"):
                    with self.subTest(ref=ref,n=n,side=side),self.assertRaises(ValueError):
                        sch,pcb = fixture()
                        for k,item in (("sch",sch),("pcb",pcb["netlist"])):
                            if side in (k,"both"):
                                item["components"][ref]["pinInfoMap"][n]["net"]="other"
                        loop.compare("p","rev",sch,pcb)

    def test_protections(self):
        for change in (
            lambda s,p: s["components"]["LED1"]["pinInfoMap"]["1"].update(name="K"),
            lambda s,p: p["components"][0]["pads"][0].update(owner="bad"),
            lambda s,p: p["components"][1]["pads"].pop(),
            lambda s,p: p["netlist"].update(projectId="other"),
            lambda s,p: s["components"]["R1"]["props"].update(Value="0"),
            lambda s,p: p["netlist"]["components"].pop("SW1"),
            lambda s,p: s["components"]["SW1"]["props"].update({"FootprintName":"other"}),
        ):
            sch,pcb = fixture()
            change(sch,pcb)
            with self.assertRaises(ValueError):
                loop.compare("p","rev",sch,pcb)


if __name__ == "__main__":
    unittest.main()
