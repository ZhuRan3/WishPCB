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
        props.update(Device="device-"+ref,Footprint="fp-"+ref)
        pins = {str(n):dict(number=str(n),net=name,name=["A","K"][n-1]) for n,name in enumerate(names,1)}
        components[ref] = dict(props=props,pinInfoMap=pins)
        pads = [dict(number=n,net=p["net"],owner=ref) for n,p in pins.items()]
        physical.append(dict(id=ref,code=code,ref=ref,pads=pads,footprint=dict(name=fp,uuid="fp-"+ref)))
    sch = dict(projectId="p",version="2.0.0",components=components)
    return sch, dict(components=physical,netlist=deepcopy(sch))


class Case(unittest.TestCase):
    def test_no_implicit_eco(self):
        from unittest.mock import patch
        with patch.object(loop,"begin") as begin:
            for value in (False, None, 1):
                with self.assertRaises(ValueError):
                    loop.run(control=value)
            begin.assert_not_called()

    def test_protected_sessions(self):
        from unittest.mock import patch
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            name="eda-probe-sim"
            folder=root/name/"Lab-1234567890"
            folder.mkdir(parents=True)
            (folder/"Lab-1234567890.eprj3").touch()
            row=dict(sessionId="sim",status="alive",headless=True,origin="cli")
            proof=dict(stable=True,disk_checked=True,write_authorized=False)
            with patch.object(loop,"ROOT",root), patch("loop_review.incident",return_value=proof), \
                 patch("live_readback.select",return_value=row):
                self.assertEqual(loop.protected_sessions([row],[name]),{"sim"})
                for base,names in (([row],[]),([row],[name,name]),([row,dict(row,sessionId="other")],[name])):
                    with self.assertRaises(ValueError):
                        loop.protected_sessions(base,names)
                for target,key,value in ((row,"headless",False),(row,"origin","user"),
                                         (proof,"stable",False),(proof,"disk_checked",False)):
                    with patch.dict(target,{key:value}), self.assertRaises(ValueError):
                        loop.protected_sessions([row],[name])

    def test_eco_baseline(self):
        net = dict(version="2.0.0", projectId="p", components={})
        board = dict(components=[], netlist=net)
        loop.require_empty_pcb(board, "p")
        for invalid in (None, {}, False, "", [1]):
            with self.subTest(physical=invalid), self.assertRaises(ValueError):
                loop.require_empty_pcb(dict(board, components=invalid), "p")
        for invalid in (None, [], False, "", {"R1": {}}):
            with self.subTest(logical=invalid), self.assertRaises(ValueError):
                loop.require_empty_pcb(dict(board, netlist=dict(net, components=invalid)), "p")
        for invalid in (None, {}, dict(net, projectId="other"), dict(net, version="1")):
            with self.subTest(netlist=invalid), self.assertRaises(ValueError):
                loop.require_empty_pcb(dict(board, netlist=invalid), "p")

    def test_erc_receipt(self):
        clean = dict(status="checked", strict_pass=True, violations=[])
        loop.require_clean_erc(clean)
        for bad in (None, {}, dict(clean, status="pending"), dict(clean, strict_pass=1),
                    dict(clean, violations=None), dict(clean, violations=["error"])):
            with self.subTest(receipt=bad), self.assertRaises(ValueError):
                loop.require_clean_erc(bad)

    def test_partial_eco(self):
        sch,pcb = fixture()
        pcb["netlist"]["components"].clear()
        with self.assertRaises(ValueError):
            loop.compare("p","rev",sch,pcb)

    def test_read_only_incident(self):
        import json
        from eco_readback import diagnose
        sch,pcb=fixture()
        pcb["netlist"]["components"].clear()
        links=[dict(id=k,uid=k,device="device-"+k) for k in sch["components"]]
        data=dict(board=deepcopy(pcb),file=json.dumps(pcb["netlist"]),names=list(loop.NETS),
                  links=links,remaining=0,more=False)
        def check():
            return diagnose(dict(project="p"),sch,pcb,data)
        self.assertEqual(check()["nested_devices"],0)
        links[0]["device"]=dict(uuid=links[0]["device"])
        result=check()
        self.assertEqual((result["nested_devices"],result["status"]),(1,"blocked"))
        self.assertFalse(result["write_authorized"] or result["connectivity_verified"] or result["stage_approved"])
        for key,value in (("more",True),("remaining",False),("file",json.dumps(sch)),
                          ("names",[]),("links",links+links)):
            old=data[key]
            data[key]=value
            with self.assertRaises(ValueError):
                check()
            data[key]=old
        links[0]["device"]["uuid"]="other"
        with self.assertRaises(ValueError):
            check()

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
            lambda s,p: p["netlist"]["components"]["J1"]["props"].update(Device="other"),
            lambda s,p: p["components"][0]["footprint"].update(uuid="wrong"),
            lambda s,p: s["components"]["R1"]["props"].pop("Footprint"),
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
