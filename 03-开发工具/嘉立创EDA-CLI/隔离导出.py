"""从已核验的隔离实验会话生成候选导出件并回读。"""

import csv
import hashlib
import io
from zipfile import BadZipFile, ZipFile


FOCUS_DOCUMENT = """
const expected = __CLI__.args;
const tab = await eda.dmt_EditorControl.openDocument(expected.document);
if (!tab || !(await eda.dmt_EditorControl.waitForDocumentReady(tab, 5000))) {
    throw new Error('Target document did not become ready');
}
async function verifyDocument() {
    const active = await eda.dmt_SelectControl.getCurrentDocumentInfo();
    if (!active || active.uuid !== expected.document || active.tabId !== tab ||
        active.parentProjectUuid !== expected.project || active.documentType !== expected.type) {
        throw new Error('Target document identity mismatch');
    }
}
await verifyDocument();
if (expected.type === 1) {
    const consistent = await eda.sch_Document.waitForAllDocsConsistent({timeoutMs: 5000});
    if (!consistent.ok) throw new Error('Schematic consistency check failed');
    await verifyDocument();
}
"""

SAVE_FILE = """
let file;
try {
    file = await EXPORT_EXPRESSION;
} catch (error) {
    return {status: 'generation_error', error: String(error)};
}
await verifyDocument();
if (!file || !file.size) return {status: 'empty'};

const metadata = {original_name: file.name, bytes: file.size, mime_type: file.type};
try {
    const saved = await eda.sys_FileSystem.saveFileToFileSystem(expected.output, file);
    return {...metadata, status: saved === true ? 'saved' : 'save_rejected'};
} catch (error) {
    return {...metadata, status: 'save_error', error: String(error)};
}
"""

CHECK_ERC = """
const errors = await eda.sch_Drc.check(true, false, true);
await verifyDocument();
if (!Array.isArray(errors)) throw new Error('Unknown ERC result');
return {status: 'checked', strict_pass: errors.length === 0, violations: errors};
"""

EXPORTS = {
    "bom": ("pcb", "bom.csv", "eda.pcb_ManufactureData.getBomFile('bom', 'csv')"),
    "coordinates": (
        "pcb", "coordinates.tsv",
        "eda.pcb_ManufactureData.getPickAndPlaceFile('coordinates.tsv', 'csv', 'mm')",
    ),
    "gerber": ("pcb", "gerber.zip", "eda.pcb_ManufactureData.getGerberFile('gerber', false, 'mm')"),
    "netlist": ("sch", "netlist.net", "eda.sch_ManufactureData.getNetlistFile('netlist', 'Protel2')"),
    "erc": ("sch", None, None),
}


def inspect_file(kind, path, expected_size):
    data = path.read_bytes()
    if not data or len(data) != expected_size:
        raise ValueError("磁盘文件长度与 EDA 返回不一致")
    evidence = {"path": path.name, "sha256": hashlib.sha256(data).hexdigest()}
    if kind in ("bom", "coordinates"):
        if not data.startswith(b"\xff\xfe"):
            raise ValueError("导出件缺少 UTF-16LE BOM")
        rows = list(csv.reader(io.StringIO(data.decode("utf-16")), delimiter="\t"))
        if not rows or len(rows[0]) < 2:
            raise ValueError("导出件缺少有效的 TSV 表头")
        body = [row for row in rows[1:] if any(row)]
        if not body or any(len(row) != len(rows[0]) for row in body):
            raise ValueError("导出件无数据或行列数不一致")
        evidence.update(header=rows[0], data_rows=len(body))
    elif kind == "gerber":
        with ZipFile(io.BytesIO(data)) as archive:
            files = [item for item in archive.infolist() if not item.is_dir()]
            if archive.testzip() is not None or not files:
                raise ValueError("Gerber ZIP 未通过完整性检查")
            if not any(b"M02*" in archive.read(item) for item in files):
                raise ValueError("Gerber ZIP 中未发现 Gerber 文件结束标记")
            evidence["members"] = [item.filename for item in files]
    elif kind == "netlist":
        encoding = "utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
        content = data.decode(encoding)
        if not content.strip():
            raise ValueError("网表没有可读文本")
        evidence["nonempty_lines"] = sum(bool(line.strip()) for line in content.splitlines())
    return evidence


def run_exports(lab, session, info, kinds=None):
    """调用者负责会话、工程路径、当前修订及隔离输出授权的核验。"""
    kinds = tuple(EXPORTS) if kinds is None else tuple(kinds)
    if len(set(kinds)) != len(kinds) or set(kinds) - EXPORTS.keys():
        raise ValueError("存在重复或未知的导出类别")
    if not kinds:
        return {}
    output = lab.workdir.resolve() / "exports"
    output.mkdir()
    results = {}
    for kind in kinds:
        document, filename, expression = EXPORTS[kind]
        step = f"export-{kind}"
        arguments = {
            "project": info["project"],
            "document": info[document],
            "type": 1 if document == "sch" else 3,
        }
        path = None
        if filename:
            path = output / filename
            arguments["output"] = path.as_posix()
        script = CHECK_ERC if path is None else SAVE_FILE.replace("EXPORT_EXPRESSION", expression)
        result = lab.invoke(session, step, FOCUS_DOCUMENT + script, arguments)
        if path is not None and result["status"] == "saved":
            try:
                result.update(inspect_file(kind, path, result["bytes"]), status="verified_file")
            except (BadZipFile, OSError, ValueError) as error:
                result.update(status="verification_failed", verification_error=str(error))
        elif path is not None and path.exists():
            result["unexpected_output"] = path.name
        lab.record(step=step, result=result)
        results[kind] = result
        if result["status"] == "save_error" or result.get("unexpected_output"):
            break
    return results
