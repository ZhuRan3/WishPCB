"""4.1.128 四网教学模板的显式视图配置。只生成新副本，不推断用户原有偏好。"""
import re

from tool_request import decode
from reconcile_batch import require

PCB = "pcb/PCB1.epcb2"
# 同版可见空板 getDocumentSource 的 0- 视图。不是无尾项的选择/拾取开关。
VIEWS = {"DRC": "#ffcc00", "PROHIBITEDREGION": "#9966ff", "PARTITION": "#c0c0c0"}


def template_bytes(data, uuid):
    """只接受单板、已知四缺项的本机模板。逐行保留其余字节。"""
    lines = data.splitlines(keepends=True)
    target = False
    found = set()
    boards = 0
    for index, line in enumerate(lines):
        body = line.rstrip(b"\r\n")
        header, sep, payload = body.partition(b"||")
        if index == len(lines)-1 and payload.endswith(b"}"):
            # 原生图层编辑追加的末条记录可直接在 JSON 后 EOF。只解析，不追加字节。
            decode(payload.decode("utf8"))
            payload += b"|"
        require(sep and (not payload or payload.endswith(b"|")), "模板记录边界异常")
        h = decode(header.decode("utf8"))
        kind = h["type"]
        if kind == "DOCHEAD":
            doc = decode(payload[:-1].decode("utf8"))
            target = doc["docType"] == "PCB"
            if target:
                boards += 1
                require(doc["uuid"] == uuid and doc["editVersion"] == "4.1.128", "模板 PCB 身份或版本不符")
            continue
        if not target or kind not in ("PRIMITIVE", "PREFERENCE"):
            continue
        key = h["id"]
        if kind == "PREFERENCE":
            require(key == "PREFERENCE", "未知偏好记录")
            entry = decode(payload[:-1].decode("utf8"))
            require("preferenceConfig" not in entry and "routingMode" in entry, "不覆盖已有叠层来源")
            # 此新模板明确选用无外部叠层偏好来源，不移植其他工程或封装的配置。
            suffix = b',"preferenceConfig":""'
        else:
            match = re.fullmatch(r'\["PRIMITIVE","(DRC|PROHIBITEDREGION|PARTITION)",0\]', key)
            if not match:
                continue
            entry = decode(payload[:-1].decode("utf8"))
            require(set(entry) == {"color"} and entry["color"].lower() == VIEWS[match[1]], "视图配置变化")
            suffix = b',"display":true'
        require(key not in found and body.endswith(b"}|"), "模板记录重复或不完整")
        found.add(key)
        lines[index] = body[:-2] + suffix + b"}|" + line[len(body):]
    require(boards == 1 and len(found) == 4, "缺少可确认的四条模板记录")
    return b"".join(lines)
