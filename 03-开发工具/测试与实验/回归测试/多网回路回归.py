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
    def test_project_readiness(self):
        import 隔离工程实验 as api
        from unittest.mock import Mock, patch
        lab = Mock()
        path = Path("Lab-1234567890.eprj3").resolve()
        lab.list_sessions.return_value = [dict(sessionId="lab", status="alive", origin="cli",
                                               headless=True, path=str(path))]
        ready = dict(ready=True, project="own", sch="page", pcb="pcb")
        pending = dict(ready=False, pending="documents")
        def read(sequence):
            lab.reset_mock()
            lab.invoke.side_effect = sequence
            with patch.object(api.time, "sleep"):
                return api.read_project(lab, path, "lab", [], "reopen")
        self.assertEqual(read([pending] * 5 + [ready]), ready)
        self.assertEqual(lab.list_sessions.call_count, 6)
        lab.record.assert_called_with(step="reopen", project=ready, waited=["documents"] * 5)
        self.assertFalse(any(c.kwargs.get("event") == "project_pending" for c in lab.record.call_args_list))
        self.assertTrue(all(c.args[2] == api.PROJECT_INFO for c in lab.invoke.call_args_list))
        for bad in (dict(ready=False), dict(ready=False, pending="identity"),
                    dict(ready=1), dict(ready, pcb="page"), dict(ready, project=""), TimeoutError()):
            with self.assertRaises(RuntimeError if not isinstance(bad, TimeoutError) else TimeoutError):
                read([bad, ready])
            self.assertEqual(lab.invoke.call_count, 1)
        with self.assertRaises(RuntimeError):
            read([pending] * 10)
        self.assertEqual(lab.invoke.call_count, 8)
        lab.list_sessions.return_value[0]["path"] += ".other"
        with self.assertRaises(RuntimeError):
            read([ready])
        lab.invoke.assert_not_called()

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

    def test_seeded_replay(self):
        from loop_review import seed_report
        from tool_request import digest
        sch,pcb = fixture()
        initial = {k:"1"*64 for k in ("board.eprj3","pcb/PCB1.epcb2","sch/Schematic1/P1.esch2")}
        saved = {k:("2"*64 if not k.startswith("sch/") else v) for k,v in initial.items()}
        fmt = dict(ok=True,fields=[],summary=dict(error=0,warning=0,info=0,byCode={}))
        layer = [dict(id=71,type="CUSTOM",name="LeadShapeLayer",layerStatus=1,locked=False,color="#cc9999")]
        project = dict(project="p",ready=True)
        clean = dict(status="checked",strict_pass=True,violations=[])
        rows = [dict(build=loop.BUILD,initial=initial),
                dict(event="preflight",valid=True,summary=fmt["summary"],files=initial),
                dict(event="pcb_format",files=initial,report=fmt)]
        def session(key,phase,items):
            rows.extend([dict(event="session_opened",session=key),dict(step=phase,project=project,waited=["project","documents"])])
            for step,value in items:
                rows.extend([dict(step=step),dict(step=step,result=value)])
            if phase=="initial":
                rows.append(dict(saved_files=saved))
            rows.append(dict(event="session_closed",session=key,other_sessions_unchanged=True))
        blank = dict(components=[],netlist=dict(projectId="p",version="2.0.0",components={}))
        session("a","initial",[("read-sch",dict(netlist=sch)),("erc",clean),("empty",blank),
                ("inspect-layer",layer),("eco",dict(imported=True)),("after",pcb),("save",True)])
        session("b","reopen",[("reopen-sch",dict(netlist=sch)),("reopen-erc",clean),
                ("reopen-pcb",pcb),("reopen-layer",layer)])
        rows.extend([dict(receipt=loop.compare("p",digest(saved),sch,pcb),erc_clean=True),
                     dict(event="pcb_format",files=saved,report=fmt)])
        self.assertEqual(seed_report(rows)["status"],"matched")
        for key in ("eco","reopen-erc","inspect-layer","reopen-layer","reopen-pcb"):
            pos = next(i for i,r in enumerate(rows) if r.get("step")==key and "result" in r)
            for bad in (rows[:pos]+rows[pos+1:],rows[:pos]+[rows[pos]]+rows[pos:]):
                with self.assertRaises(ValueError):
                    seed_report(bad)
        with self.assertRaises(ValueError):
            seed_report(rows[:-1]+[dict(rows[-1],files=initial)])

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

    def test_pending_placement_blocks_new_placement(self):
        from unittest.mock import patch
        with patch.object(loop, "placement_timeout",return_value=True), patch.object(loop, "begin") as begin:
            with self.assertRaisesRegex(ValueError, "未决放件"):
                loop.run(control=True, protected=["eda-loop-held"])
            begin.assert_not_called()

    def test_schema_diagnostics(self):
        problem=dict(docType="SCH_PAGE",code="REF_UNVERIFIABLE",severity="info")
        header=dict(error=0,warning=0,info=1,byCode={"REF_UNVERIFIABLE":1})
        loop.schema_ok(dict(ok=True,summary=header,problems=[problem]))
        for codes in ({"REF_UNVERIFIABLE":True},{"SCHEMA_REQUIRED":1},{},None):
            with self.assertRaises(ValueError):
                loop.schema_ok(dict(ok=True,summary=dict(header,byCode=codes),problems=[problem]))
        for bad in ({},None,False):
            with self.assertRaises(ValueError):
                loop.schema_ok(dict(ok=True,summary=dict(header,info=0,byCode={}),problems=bad))

    def test_red_route_replay(self):
        from loop_review import route_report
        from route_loop import RED_PATHS, BOX
        from tool_request import digest
        sch,pcb = fixture()
        ends = {k:[path[0],path[-1]] for k,path in RED_PATHS.items()}
        for part in pcb["components"]:
            for pad in part["pads"]:
                pad["x"],pad["y"]=ends[pad["net"]].pop()
        initial={k:"1"*64 for k in ("test.eprj3","pcb/PCB1.epcb2","sch/Schematic1/P1.esch2")}
        saved={**initial,"pcb/PCB1.epcb2":"2"*64}
        fmt=dict(ok=True,fields=[],summary=dict(error=0,warning=0,info=0,byCode={}))
        state=dict(project="p",ready=True)
        layer=[dict(id=71,type="CUSTOM",name="LeadShapeLayer",layerStatus=1,locked=False,color="#cc9999")]
        erc=dict(status="checked",strict_pass=True,violations=[])
        drc=dict(passed=True,groups=[])
        def geometry(nets):
            lines=[]
            for net in nets:
                path=RED_PATHS[net]
                for a,b in zip(path,path[1:]):
                    lines.append(dict(id=str(len(lines)),layer=1,width=10,net=net,a=a,b=b))
            return dict(lines=lines,outlines=[BOX] if nets else [],remaining=4-len(nets),more=False)
        rows=[dict(event="template_profile",files=initial,original=initial,report=fmt),
              dict(initial_files=initial,build=loop.BUILD,route_version=3,led="C2286")]
        def add(key,result):
            rows.extend([dict(step=key),dict(step=key,result=result)])
        for index,phase in enumerate(("before","reopen")):
            rows.extend([dict(event="session_opened",session=str(index),fixture="test.eprj3"),
                         dict(step="reopen" if index else "initial",project=state)])
            add(phase+"-sch",dict(ready=dict(ok=True),netlist=sch))
            add(phase+"-erc",erc)
            add(phase+"-layer",layer)
            add(phase+"-pcb",pcb)
            if not index:
                rows.append(dict(event="preflight",files=initial,valid=True,summary=fmt["summary"]))
                add("initial-geometry",geometry([]))
                for trial in ("trial","trial-check"):
                    add(trial,geometry(["SW_OUT"]))
                add("rest",geometry(RED_PATHS))
                add("before-save-pcb",pcb)
                add("save",True)
                add("after",geometry(RED_PATHS))
                add("drc",drc)
                rows.append(dict(saved_files=saved))
            else:
                add("reopened",geometry(RED_PATHS))
                add("again-drc",drc)
            rows.append(dict(event="session_closed",session=str(index),other_sessions_unchanged=True))
        rows.extend([dict(receipt=loop.compare("p",digest(saved),sch,pcb),passed=True),
                     dict(event="pcb_format",report=fmt,files=saved)])
        self.assertEqual(route_report(rows)["status"],"matched")
        for key in ("before-erc","before-layer","save","reopen-erc","reopen-layer","again-drc"):
            pos=next(i for i,r in enumerate(rows) if r.get("step")==key and "result" in r)
            for bad in (rows[:pos]+rows[pos+1:],rows[:pos]+[rows[pos-1]]+rows[pos:]):
                with self.assertRaises(ValueError):
                    route_report(bad)
        pos=next(i for i,r in enumerate(rows) if r.get("event")=="preflight")
        close=next(i for i,r in enumerate(rows) if r.get("event")=="session_closed")
        for bad in (rows[:pos]+rows[pos+1:],rows[:pos]+[rows[close]]+rows[pos:close]+rows[close+1:]):
            with self.assertRaises(ValueError):
                route_report(bad)
        for change in (dict(valid=False),dict(files=saved),dict(summary=dict(fmt["summary"],error=1))):
            with self.assertRaises(ValueError):
                route_report(rows[:pos]+[dict(rows[pos],**change)]+rows[pos+1:])
        for row in (dict(led="C2290"),dict(build="wrong")):
            with self.assertRaises(ValueError):
                route_report([rows[0],dict(rows[1],**row)]+rows[2:])

    def test_schema(self):
        empty=dict(ok=True,summary=dict(error=0,warning=0,info=0,byCode={}),problems=[])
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
