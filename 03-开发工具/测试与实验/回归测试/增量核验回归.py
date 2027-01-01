"""仅回归离线分支，不接入 EDA。"""
import sys
from pathlib import Path
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"自动化脚本"))
import loop_review as review


class Case(unittest.TestCase):
    def test_rename(self):
        result=review.simulation()
        self.assertEqual(result["status"],"matched")
        self.assertTrue(result["old_request_rejected"])
        self.assertFalse(result["write_authorized"] or result["stage_approved"])

    def test_lock(self):
        self.assertEqual(review.simulation(fault=True)["status"],"blocked")

    def test_collision(self):
        for name in ("","VIN","SW_OUT","LED_A","A/B","A"*25):
            with self.assertRaises(ValueError):
                review.simulation(name)

    def test_layers(self):
        from copy import deepcopy
        parts=[]
        for ref,(code,_,fp,*_) in review.PARTS.items():
            pads=[dict(owner=ref,number=n,net=name) for n,name in review.endpoints(ref).items()]
            parts.append(dict(id=ref,ref=ref,pads=pads,code=code,footprint=dict(name=fp)))
        pcb=dict(netlist=dict(projectId="p",version="2.0.0",components={}),components=parts)
        rows=[{},dict(step="post-eco-1",result=pcb,files={"p":"sha"}),
              dict(step="post-eco-2",result=pcb,files={"p":"sha"})]
        state={"project":"p"}
        self.assertNotIn("document_ready",review.layers(rows,state,0))
        diag=dict(ready="ready",names=list(review.NETS),total=0,physical=deepcopy(pcb))
        rows.append(dict(step="diagnostic",result=diag,source={"p":"sha"}))
        report=review.layers(rows,state,0)
        self.assertEqual((report["net_names"],report["ratlines_page"],report["status"]),(4,0,"blocked"))
        self.assertFalse(report["write_authorized"] or report["stage_approved"])
        for change in (lambda r:r[-1]["source"].clear(),
                       lambda r:r[-1]["result"]["names"].pop(),
                       lambda r:r[-1]["result"].update(total=False),
                       lambda r:r[-1]["result"]["physical"]["components"].pop(),
                       lambda r:r[1]["result"]["components"][0].update(code="unknown"),
                       lambda r:r[1]["result"]["components"][0].update(id="")):
            altered=deepcopy(rows)
            change(altered)
            with self.assertRaises(ValueError):
                review.layers(altered,state,0)

    def test_observation_chain(self):
        from copy import deepcopy
        opened=dict(event="session_opened",session="s",fixture="Lab-X.eprj3")
        listed=dict(command="session list",exit_code=0)
        rows=[opened,dict(step="eco"),{},{},dict(command="invoke",diagnostic=None),
              listed,dict(opened,event="session_verified"),listed,
              dict(step="post-eco-project"),dict(command="invoke",exit_code=0)]
        for n in (1,2):
            step=f"post-eco-{n}"
            rows.extend([listed.copy(),dict(opened,event="session_verified"),listed.copy(),
                         dict(step=step),dict(command="invoke",exit_code=0),dict(step=step,result={},files={"a":"b"})])
        self.assertEqual(review.observations(rows,3),("Lab-X.eprj3",{"a":"b"}))
        for i,change in ((9,dict(exit_code=1)),(6,dict(session="other")),(7,dict(exit_code=1)),
                         (-1,dict(command="save")),(-2,dict(diagnostic=None)),(-2,dict(exit_code=False)),(-2,dict(exit_code=1)),(-3,dict(step="post-eco-1")),
                         (-4,dict(exit_code=2)),(-5,dict(session="other")),(-1,dict(step="post-eco-3"))):
            bad=deepcopy(rows)
            bad[i].update(change)
            with self.assertRaises(ValueError):
                review.observations(bad,3)
        for tail in (dict(step="post-eco-3"),dict(event="session_closed"),dict(step="save"),
                     dict(command="invoke",exit_code=0),dict(command="invoke",diagnostic=None),
                     dict(command="save",exit_code=0),listed,dict(unexpected=True)):
            with self.assertRaises(ValueError):
                review.observations(rows+[tail],3)

    def test_format(self):
        fields=[["PREFERENCE","preferenceConfig"]]+[["PRIMITIVE","display"]]*3
        summary=dict(error=4,warning=0,info=1,byCode={"SCHEMA_REQUIRED":4,"REF_UNVERIFIABLE":1})
        data=dict(summary=summary,ok=False,fields=fields)
        self.assertEqual(review.format_details(data),(4,True))
        other=dict(summary,byCode={"OTHER":4,"REF_UNVERIFIABLE":1})
        self.assertEqual(review.format_details(dict(data,summary=other)),(4,False))
        for broken in (dict(data,ok=True),dict(data,fields=[]),dict(data,summary=dict(error=False))):
            with self.assertRaises(ValueError):
                review.format_details(broken)
        self.assertEqual(review.format_details(dict(data,fields=fields[::-1])),(4,True))
        self.assertEqual(review.format_details(dict(data,fields=fields[1:]+[["PAD","padLen"]])),(4,False))

    def test_summary_conflicts(self):
        good=dict(error=0,warning=0,info=1,byCode={"REF_UNVERIFIABLE":1})
        def read(summary):
            return review.format_details(dict(summary=summary,ok=True,fields=[]))
        self.assertEqual(read(good),(0,False))
        self.assertEqual(read(dict(good,info=0,byCode={})),(0,False))
        for change in (dict(byCode={"SCHEMA_REQUIRED":4,"REF_UNVERIFIABLE":1}),
                       dict(byCode={"SCHEMA_REQUIRED":1}),dict(byCode={"X":True}),
                       dict(warning=False),dict(info=-1),dict(byCode=None),dict(byCode={"":1})):
            with self.subTest(change=change),self.assertRaises(ValueError):
                read(dict(good,**change))

    def test_prefix(self):
        for bad in ("_", "a_","09_","A"*9+"_","A/B_","VIN"):
            with self.assertRaises(ValueError):
                review.validate_prefix(bad)
        with self.assertRaises(ValueError):
            review.simulation("PWR_",prefix="PWR_")
        self.assertEqual(review.validate_prefix("P1_"),"P1_")

    def test_path(self):
        for name in ("../","eda-loop-../x","D:/other","eda-loop-x/"):
            with self.assertRaises(ValueError):
                review.incident(name)


if __name__=="__main__":
    unittest.main()
