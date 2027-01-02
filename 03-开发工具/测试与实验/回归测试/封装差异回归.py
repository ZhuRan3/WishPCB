"""C2286 离线差异测试，无真实 EDA 依赖。"""
from pathlib import Path
import json
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"嘉立创EDA-CLI"))
from footprint_probe import candidate, atoms, GEOMETRY, PARTS


def page(old=False,change=False):
    title="LED-SMD_L1.6-W0.8-R-RD" if old else PARTS["LED1"][2]
    data=[("DOCHEAD",dict(docType="FOOTPRINT")),("META",dict(title=title))]
    for key in ("Name","Designator"):
        data.append(("ATTR",dict(key=key,**(dict(bold=False,italic=False) if old else {}))))
    for n in ("1","2"):
        pad=dict.fromkeys(GEOMETRY,0)
        pad.update(num=n,centerX=1 if change else 0)
        if old:
            pad["padLen"]=0
        data.append(("PAD",pad))
    data.append(("DOCHEAD",dict(docType="SCH_PAGE")))
    return b"".join((json.dumps(dict(type=t))+"||"+json.dumps(v)+"|\r\n").encode() for t,v in data)


class Test(unittest.TestCase):
    def test_narrow(self):
        result=candidate(page(),page(True))
        self.assertEqual(result.count(b"\r\n"),page().count(b"\r\n"))
        self.assertEqual(result.replace(b',"bold":false,"italic":false',b"").replace(b',"padLen":0',b""),page())
        self.assertEqual(len(list(atoms(result,PARTS["LED1"][2]))),4)

    def test_layer_contract(self):
        from footprint_probe import layer_contract, require_layer, run
        def line(kind, body, key=""):
            return (json.dumps(dict(type=kind,id=key))+"||"+json.dumps(body)+"|\n").encode()
        head=line("DOCHEAD",dict(docType="FOOTPRINT"))+line("META",dict(title=PARTS["LED1"][2]))
        layer=line("LAYER",dict(layerType="CUSTOM",use=True,layerName="LeadShapeLayer",
                                activeColor="#cc9999"),'["LAYER",71]')
        fill=line("FILL",dict(layerId=71))
        data=head+layer+fill*2
        from switch_loop import check_custom_layers
        layer_contract(data)
        check_custom_layers(data,(71,))
        check_custom_layers(head)
        for bad, allowed in [(data,()),(head+layer,(71,)),(head+fill,()),(data.replace(b'71',b'72'),(71,))]:
            with self.assertRaises(ValueError):
                check_custom_layers(bad,allowed)
        for bad in (head+layer+fill, data+layer, data.replace(b'71',b'72'),data.replace(b'true',b'false'),
                    data.replace(b'LeadShapeLayer',b'Custom1')):
            with self.assertRaises(ValueError):
                layer_contract(bad)
        valid=dict(type="CUSTOM",id=71,name="LeadShapeLayer",locked=False,layerStatus=1,color="#CC9999")
        require_layer([valid])
        for bad in ([],[valid,valid],[dict(valid,layerStatus=0)],[dict(valid,layerStatus=True)],
                    [dict(valid,name="Custom1")],[dict(valid,locked=True)],[dict(valid,id=72)]):
            with self.assertRaises(ValueError):
                require_layer(bad)
        with self.assertRaisesRegex(ValueError,"裸空板"):
            run("unused","unused",live=True)

    def test_block(self):
        for bad in (page(change=True),candidate(page(),page(True)),page()+page(),
                    page().replace(b'"Name"',b'"Other"'),page().replace(b'"num": "1"',b'"num": "2"')):
            with self.assertRaises(ValueError):
                candidate(bad,page(True))

    def test_source(self):
        for bad in (page(True,True),page(True).replace(b'"padLen": 0',b'"padLen": 3'),
                    page(True).replace(b'"bold": false',b'"bold": true')):
            with self.assertRaises(ValueError):
                candidate(page(),bad)


if __name__=="__main__":
    unittest.main()
