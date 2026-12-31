"""仅合成数据，检查双件扩展的锁定范围。"""
import sys
from pathlib import Path
from copy import deepcopy
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"嘉立创EDA-CLI"))
import incremental_loop as inc


def sample():
    sch=dict(version="2.0.0",projectId="p",components={})
    pcb=dict(components=[])
    for ref,(code,model,fp) in inc.BOM.items():
        props={"Supplier Part":code,"Manufacturer Part":model,"FootprintName":fp,
               "Value":"1kΩ","Designator":ref,"Unique ID":ref}
        nets={"J1":["VIN","RETURN"],"SW1":["VIN","LED_A"],"LED1":["LED_A","LAB_LED"],
              "R1":["RETURN","LAB_LED"]}[ref]
        pins={str(i):dict(number=str(i),name=["A","K"][i-1],net=n) for i,n in enumerate(nets,1)}
        sch["components"][ref]=dict(props=props,pinInfoMap=pins)
        pads=[dict(number=n,owner=ref,x=10,y=5,net=p["net"]) for n,p in pins.items()]
        pcb["components"].append(dict(ref=ref,id=ref,code=code,footprint=dict(name=fp),pads=pads))
    pcb["netlist"]=deepcopy(sch)
    old=deepcopy(pcb)
    old["components"]=[c for c in old["components"] if c["ref"] in ("R1","LED1")]
    for c in old["components"]:
        c["pads"][0]["net"]=""
    return sch,pcb,old


class Test(unittest.TestCase):
    def test_local_library(self):
        _,_,old=sample()
        for c in old["components"]:
            c["footprint"]["libraryUuid"]="p"
        new=inc.rebind(old,"p","q")
        self.assertEqual(inc.rebind(new,"q","p"),old)
        old["components"][0]["footprint"]["libraryUuid"]="unexpected"
        with self.assertRaises(ValueError):
            inc.rebind(old,"p","q")

    def test_pass(self):
        self.assertEqual(inc.compare("p","b",*sample())["status"],"matched")

    def test_bad(self):
        for edit in (lambda s,p,o: o["components"][0]["pads"][0].update(x=11),
                     lambda s,p,o: p["netlist"]["components"].clear(),
                     lambda s,p,o: s["components"]["LED1"]["pinInfoMap"]["1"].update(name="K"),
                     lambda s,p,o: p["components"].pop(),
                     lambda s,p,o: p["components"][-1]["pads"][0].update(owner="other"),
                     lambda s,p,o: s["components"]["SW1"]["pinInfoMap"]["1"].update(net="RETURN")):
            args=sample()
            edit(*args)
            with self.assertRaises(ValueError):
                inc.compare("p","b",*args)


if __name__=="__main__":
    unittest.main()
