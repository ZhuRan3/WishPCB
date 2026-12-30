"""只接受当前双 0603 实验的固定格式。不是通用 Gerber 解析器。"""
import csv
import re
from pathlib import Path
from zipfile import ZipFile
from hashlib import sha256

from 器件核验 import EXPECTED
from reconcile_batch import load, require


def rows(path):
    with path.open(encoding="utf-16", newline="") as stream:
        body = list(csv.DictReader(stream, delimiter="\t"))
    require(sorted(r["Designator"] for r in body) == sorted(EXPECTED), "导出位号异常")
    return {r["Designator"]: r for r in body}


def points(text):
    require("%FSLAX45Y45*%" in text and "%MOMM*%" in text, "不支持的单位或位数")
    return [(int(x)/100000, int(y)/100000, op) for x,y,op in
            re.findall(r"^G01X(-?\d+)Y(-?\d+)D(0[123])\*$", text, re.M)]


def check_exports(folder, results):
    for key, name in (("bom", "bom.csv"), ("coordinates", "coordinates.tsv"),
                      ("gerber", "gerber.zip"), ("netlist", "netlist.net")):
        row = results[key]
        require(row["status"] == "verified_file" and row["path"] == name and
                row["sha256"] == sha256((folder / name).read_bytes()).hexdigest(), "文件回读或摘要异常")
    bom = rows(folder / "bom.csv")
    coords = rows(folder / "coordinates.tsv")
    for ref, (code, mpn, fp) in EXPECTED.items():
        b, c = bom[ref], coords[ref]
        require((b["Quantity"], b["Supplier Part"], b["Manufacturer Part"], b["Footprint"])
                == ("1", code, mpn, fp), "BOM 物料异常")
        require((c["Device"], c["Footprint"], c["Pins"], c["Layer"], c["Rotation"])
                == (mpn, fp, "2", "T", "0"), "坐标物料、层或旋转异常")
    require(bom["R1"]["Value"] == "1kΩ", "BOM 阻值异常")
    net = (folder / "netlist.net").read_text(encoding="utf-8-sig")
    blocks = re.findall(r"^\(\n(.*?)^\)$", net, re.M | re.S)
    require(len(blocks) == 1 and [line.split()[0] for line in blocks[0].splitlines()] in
            (["LAB_LED", "R1-2", "LED1-2"], ["LAB_LED", "LED1-2", "R1-2"]), "Protel 网表异常")
    with ZipFile(folder / "gerber.zip") as z:
        outline = points(z.read("Gerber_BoardOutlineLayer.GKO").decode("utf-8-sig"))
        copper = points(z.read("Gerber_TopLayer.GTL").decode("utf-8-sig"))
    require([p[2] for p in outline] == ["02","01","01","01","01"] and
            outline[0][:2] == outline[-1][:2], "板框未闭合")
    xs, ys = [sorted({p[i] for p in outline}) for i in (0,1)]
    require(len(xs) == len(ys) == 2 and len({p[:2] for p in outline}) == 4 and
            all(a[0] == b[0] or a[1] == b[1] for a,b in zip(outline, outline[1:])), "非预期矩形")
    pads = sorted((x,y) for x,y,op in copper if op == "03")
    require(len(pads) == 4 and len(copper) == 6 and [p[2] for p in copper[-2:]] == ["02","01"],
            "顶层图元数或类型不一致")
    require(all(xs[0]+0.5 < x < xs[1]-0.5 and ys[0]+0.5 < y < ys[1]-0.5
                for x,y,_ in copper), "顶层焊盘或线端不在板框内侧 0.5 mm 安全范围")
    for ref, pair in (("R1", pads[:2]), ("LED1", pads[2:])):
        # 本实验两个固定封装均为顶层零旋转。LED1 的 1 脚在右，R1 在左。
        first = pair[1 if ref == "LED1" else 0]
        for i, axis in enumerate(("Pad X", "Pad Y")):
            value = coords[ref][axis]
            require(value.endswith("mm") and abs(float(value[:-2]) - first[i]) <= 0.002,
                    ref + " 的 1 脚坐标与铜层不符")
        for i, axis in enumerate(("Mid X", "Mid Y")):
            value = coords[ref][axis]
            require(value.endswith("mm") and
                    abs(float(value[:-2]) - sum(p[i] for p in pair)/2) <= 0.002, "贴装中心与铜层异常")
    for end, pad in zip(sorted(copper[-2:]), pads[1:3]):
        require(all(abs(end[i]-pad[i]) <= 0.003 for i in (0,1)), "走线偏离中间两个焊盘")
    return {"x_mm": xs, "y_mm": ys, "pads": pads}


if __name__ == "__main__":
    import sys
    root = Path(sys.argv[1])
    print(check_exports(root / "exports", load(root / "export-results.json")))
