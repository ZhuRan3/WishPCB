"""验证候选文件的基本格式和导出拒绝分支，不启动 EDA。"""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "嘉立创EDA-CLI"))
from 隔离导出 import inspect_file, run_exports


def reject(kind, path, size):
    try:
        inspect_file(kind, path, size)
    except ValueError:
        return
    raise AssertionError(kind)


with TemporaryDirectory() as folder:
    root = Path(folder)
    p = root / "sample"
    for text in ("", "ref", "ref\tcode\n", "ref\tcode\nR1"):
        reject("bom", p, p.write_bytes(text.encode("utf-16")))
    n = p.write_bytes("ref\tcode\nR1\tC21190".encode("utf-16"))
    reject("coordinates", p, n + 1)
    for kind in ("bom", "coordinates"):
        assert inspect_file(kind, p, n)["data_rows"] == 1
    reject("netlist", p, p.write_bytes(b" "))
    assert inspect_file("netlist", p, p.write_bytes(b"LAB_LED"))["nonempty_lines"] == 1
    for content in (b"empty", b"M02*"):
        with ZipFile(p, "w") as z:
            z.writestr("test.gtl", content)
        if content == b"empty":
            reject("gerber", p, p.stat().st_size)
        else:
            assert inspect_file("gerber", p, p.stat().st_size)["members"] == ["test.gtl"]

    class Fake:
        workdir = root

        def invoke(self, session, step, code, args):
            assert step == "export-bom" and args["document"] == "board"
            return {"status": "save_error"}

        def record(self, **kwargs):
            assert kwargs["result"]["status"] == "save_error"

    info = dict(project="test", pcb="board", sch="sheet")
    assert list(run_exports(Fake(), "test", info)) == ["bom"]
    print("PASS 导出基本格式、长度、空表、列数、压缩包及保存错误中止")
