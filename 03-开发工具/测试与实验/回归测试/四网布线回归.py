"""固定几何的离线反例。"""
from copy import deepcopy
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"嘉立创EDA-CLI"))
import route_loop as route


class Case(unittest.TestCase):
    def test_project_links(self):
        import json
        from template_profile import verify_links, PCB, PAGE, SCHEMATIC
        profile = dict(boards={"b":dict(uuid="b",title="Board1")},
                       pcbs={"p":dict(uuid="p",board="b",title="PCB1")},
                       schematics={"s":dict(uuid="s",board="b",name="Schematic1")},
                       sheets={"g":dict(uuid="g",schematic_uuid="s",title="P1")})
        def doc(kind,uid,title,**ref):
            def row(t,data):
                return (json.dumps(dict(type=t))+"||"+json.dumps(data)+"|\n").encode()
            return (row("DOCHEAD",dict(docType=kind,uuid=uid,editVersion="4.1.128"))+
                    row("META",dict(title=title,**ref)))
        idx="Lab-1234567890.eprj3"
        files={idx:json.dumps(dict(name=idx[:-6],profile=profile)).encode(),
               PCB:doc("PCB","p","PCB1",board="b"),PAGE:doc("SCH_PAGE","g","P1",schematic="s"),
               SCHEMATIC:doc("SCH","s","Schematic1",board="b"),"panel/Panel1.epan2":b""}
        ids=dict(pcb="p",sch="g")
        verify_links(files,idx,ids)
        for key,old in [(PCB,b'"b"'),(PAGE,b'"s"'),(SCHEMATIC,b'"b"'),(idx,b'"P1"'),(idx,b'"board": "b"')]:
            bad={**files,key:files[key].replace(old,b'"x"' if key!=idx or old==b'"P1"' else b'"board": "x"',1)}
            with self.assertRaises(ValueError):
                verify_links(bad,idx,ids)
        for key in (PCB,SCHEMATIC,PAGE):
            with self.assertRaises(ValueError):
                verify_links({**files,key:files[key]*2},idx,ids)
        with self.assertRaises(ValueError):
            verify_links(files,idx,dict(ids,pcb="other"))

    def test_seeded_routes(self):
        points = {"SW_OUT":[241.7,327.1],"VIN":[627.1,787.2],
                  "LED_A":[101.5,182.4],"RETURN":[42.4,887.2]}
        pads=[dict(net=k,x=x,y=-366.2 if x in (787.2,887.2) else -316.2)
              for k,ends in points.items() for x in ends]
        board=dict(components=[dict(pads=pads)])
        route.endpoints(board,route.RED_PATHS)
        with self.assertRaises(ValueError):
            route.endpoints(board)
        pads[0]["x"]+=0.1
        with self.assertRaises(ValueError):
            route.endpoints(board,route.RED_PATHS)

    def test_reject_false_zero(self):
        drc=dict(passed=True,groups=[])
        for value in (False,0.0,None):
            self.assertFalse(route.clean(dict(remaining=value,more=False),drc))

    def test_refuse_partial_archive(self):
        from unittest.mock import patch
        with patch.object(route, "source", side_effect=ValueError("incomplete")), \
             patch.object(route, "SessionReader") as reader, patch.object(route.tempfile,"mkdtemp") as create:
            with self.assertRaises(ValueError):
                route.run("eda-seeded-bad")
            reader.assert_not_called()
            create.assert_not_called()

    def test_template_scope(self):
        import json
        from template_profile import template_bytes
        def line(kind, key, payload):
            return (json.dumps(dict(type=kind, id=key))+"||"+json.dumps(payload)+"|\r\n").encode()
        head=line("DOCHEAD","",dict(docType="PCB",uuid="p",editVersion="4.1.128"))
        prefs=line("PREFERENCE","PREFERENCE",dict(routingMode="SURROUND"))
        plain=line("PRIMITIVE",'["PRIMITIVE","PARTITION"]',dict(display=False))
        view=b"".join(line("PRIMITIVE",'["PRIMITIVE","'+key+'",0]',dict(color=color))
                      for key,color in [("DRC","#FFCC00"),("PROHIBITEDREGION","#9966FF"),("PARTITION","#C0C0C0")])
        tail=b'{"type":"RULE_SELECTOR"}||'
        data=head+plain+prefs+view+tail
        expected=head+plain+prefs.replace(b'}|\r\n',b',"preferenceConfig":""}|\r\n')+view.replace(b'}|\r\n',b',"display":true}|\r\n')+tail
        self.assertEqual(template_bytes(data,"p"),expected)
        eof=line("LAYER","71",dict(use=True)).rstrip(b"|\r\n")
        self.assertEqual(template_bytes(data[:-len(tail)]+eof,"p"),expected[:-len(tail)]+eof)
        for bad in [expected, data.replace(head,b""), head+data, data.replace(prefs,b""),
                    data.replace(plain,plain+view), data.replace(b"#FFCC00",b"#FFFF00"),
                    data.replace(b'4.1.128',b'4.1.140'), data.replace(b'DRC',b'OTHER'),
                    data.replace(b'{"color":',b'{"display":false,"color":')]:
            with self.assertRaises(ValueError):
                template_bytes(bad,"p")
        with self.assertRaises(ValueError):
            template_bytes(data,"other")

    def test_source_gate(self):
        from unittest.mock import patch
        path=Path("fixture.eprj3")
        with patch.object(route,"source",return_value=(path,{},None,None,None)), \
             patch.object(route,"SessionReader") as reader, patch.object(route,"validate_pcb") as check, \
             patch.object(route.tempfile,"mkdtemp") as create:
            reader.return_value.verify_build.return_value=route.BUILD
            for ok,only,expected in [(False,False,2),(False,True,2),(True,True,0)]:
                check.return_value=dict(ok=ok,summary={},fields=[])
                self.assertEqual(route.run("fixture",check_only=only),expected)
            reader.return_value.sessions.assert_not_called()
            create.assert_not_called()

    def test_strict_validation(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            path=Path(tmp).resolve()/"sample.eprj3"
            path.write_bytes(b"index")
            pcb=path.parent/"pcb/PCB1.epcb2"
            pcb.parent.mkdir()
            pcb.write_bytes(b"abc")
            snapshot=route.hashes(route.files(path.parent))
            result=dict(ok=True,input=dict(path=str(pcb),bytes=3),
                        summary=dict(error=0,warning=0,info=0,byCode={}),problems=[])
            def query(*args):
                self.assertEqual(args,("format","validate","--file",str(pcb)))
                return result
            def validate():
                return route.validate_pcb(query,path,snapshot)
            self.assertTrue(validate()["ok"])
            for code,codes in [("SCHEMA_REQUIRED",{"SCHEMA_REQUIRED":1}),
                               ("REF_UNVERIFIABLE",{"REF_UNVERIFIABLE":True}),
                               ("REF_UNVERIFIABLE",{"OTHER":1})]:
                result.update(summary=dict(error=0,warning=0,info=1,byCode=codes),
                              problems=[dict(severity="info",code=code)])
                with self.assertRaises(ValueError):
                    validate()
            result.update(summary=dict(error=0,warning=0,info=0,byCode={}),problems=[])
            result["problems"].append(dict(severity="error",type="PRIMITIVE",field="display",code="SCHEMA_REQUIRED"))
            with self.assertRaises(ValueError):
                validate()
            result["summary"]["error"]=1
            with self.assertRaises(ValueError):
                validate()
            result["ok"]=False
            with self.assertRaises(ValueError):
                validate()
            result["summary"]["byCode"]={"SCHEMA_REQUIRED":1}
            self.assertFalse(validate()["ok"])
            result["problems"]=[dict(severity="error",code="COMPANION_MISSING")]
            from loop_review import format_details
            with self.assertRaises(ValueError):
                validate()
            result["summary"]["byCode"]={"COMPANION_MISSING":1}
            report=validate()
            self.assertEqual(report["fields"],[["COMPANION_MISSING",None]])
            self.assertEqual(format_details(report),(1,False))
            for code in ("OTHER","SCHEMA_REQUIRED"):
                with self.assertRaises(ValueError):
                    format_details(dict(report,fields=[[code,None]]))
            result["input"]["path"]=str(path)
            with self.assertRaises(ValueError):
                validate()
            result["input"]["path"]=str(pcb)
            def drift(*args):
                pcb.write_bytes(b"xyz")
                return result
            with self.assertRaises(ValueError):
                route.validate_pcb(drift,path,snapshot)
            with self.assertRaises(ValueError):
                validate()

    def test_historical_receipt(self):
        detail={"match":True}
        request=dict(version="1",tool="nets.compare",task="S13-switch-loop",event="H07",
                     operation="offline.compare",input_digest="1"*64,context="2"*64,implementation="3"*64)
        current=dict(status="matched",request=request,detail=detail,result_digest=route.digest(detail),
                     write_authorized=False,stage_approved=False)
        self.assertTrue(route.check_receipt(deepcopy(current),current))
        history=dict(current,request=dict(request,implementation="4"*64))
        self.assertFalse(route.check_receipt(history,current))
        for key in ("version","tool","task","event","operation","input_digest","context","implementation","extra"):
            with self.subTest(key=key),self.assertRaises(ValueError):
                route.check_receipt(dict(history,request=dict(history["request"],**{key:"changed"})),current)
        for change in (dict(status="blocked"),dict(write_authorized=0),dict(stage_approved=True),
                       dict(result_digest="0"*64),dict(detail={"match":1}),dict(extra=True),dict(request=None)):
            with self.subTest(change=change),self.assertRaises(ValueError):
                route.check_receipt(dict(history,**change),current)

    def test_geometry(self):
        lines=[]
        for name,points in route.PATHS.items():
            for a,b in zip(points,points[1:]):
                lines.append(dict(id=str(len(lines)),layer=1,width=10,net=name,a=b,b=a))
        data=dict(lines=lines,outlines=[route.BOX])
        self.assertEqual(len(route.geometry(data,route.PATHS)),10)
        for key,value in (("layer",2),("width",11),("id","1"),("net","bad"),("a",[0,0])):
            broken=deepcopy(data)
            broken["lines"][0][key]=value
            with self.assertRaises(ValueError):
                route.geometry(broken,route.PATHS)
        tiny=deepcopy(data)
        tiny["lines"][0]["a"][0]+=1e-12
        route.geometry(tiny,route.PATHS)
        tiny["lines"][0]["a"][0]+=1e-7
        with self.assertRaises(ValueError):
            route.geometry(tiny,route.PATHS)
        data["outlines"]=[]
        with self.assertRaises(ValueError):
            route.geometry(data,route.PATHS)

    def test_index(self):
        import json
        def snap(stamp,other=1):
            block={"target":dict(version=stamp,updateTime=stamp),"other":dict(version=other)}
            return {"test.eprj3":json.dumps(dict(profile=dict(pcbs=block))).encode(),
                    "pcb/PCB1.epcb2":str(stamp).encode(),"sch/other":b"unchanged"}
        path=Path("test.eprj3")
        route.saved_delta(snap(1),snap(2),path,"target")
        for invalid in (snap(2,2),snap(1),dict(snap(2),extra=b"x")):
            with self.assertRaises(ValueError):
                route.saved_delta(snap(1),invalid,path,"target")

    def test_clean(self):
        zero=dict(remaining=0,more=False)
        ok=dict(passed=True,groups=[])
        self.assertTrue(route.clean(zero,ok))
        self.assertFalse(route.clean(dict(zero,more=True),ok))
        self.assertFalse(route.clean(dict(zero,remaining=1),ok))
        self.assertFalse(route.clean(zero,dict(ok,groups=[{}])))
        self.assertFalse(route.clean(zero,dict(ok,passed=False)))


if __name__=="__main__":
    unittest.main()
