"""QA-015/016/017/019 的离线决策样例。使用归一化假设单位，不控制设备。"""


def budget(usb, battery, *, requested_load=4):
    """输入为可用预算，返回整机、充电、电池补足预算。None 表示无法维持可读显示。"""
    # requested_load 表示选定亮度对应的整机需求，非亮度百分比。
    normal, readable, charge_limit = requested_load, 3, 2
    if not readable <= normal <= 4:
        raise ValueError("样例只覆盖可读下限至默认满档")
    if usb >= normal:
        return normal, min(usb - normal, charge_limit), 0
    load = max(usb, readable)
    gap = load - usb
    if gap > battery:
        return None
    return load, 0, gap


def transition(paused, usb, battery, *, standby_ok, stable):
    """模拟持续播放。待机可用性与恢复稳定性由场景给定，不定义硬件阈值。"""
    if budget(usb, battery) is None:
        if not standby_ok:
            return "超出范围"
        return "保持暂停" if paused else "提示并暂停"
    if paused:
        return "自动恢复" if stable else "保持暂停"
    return "继续显示"


if __name__ == "__main__":
    cases = [
        (7, 2, (4, 2, 0)),
        (6, 2, (4, 2, 0)),
        (5, 2, (4, 1, 0)),
        (4, 2, (4, 0, 0)),
        (3.5, 2, (3.5, 0, 0)),
        (3, 2, (3, 0, 0)),
        (2, 2, (3, 0, 1)),
        (2, 0, None),
    ]
    for usb, battery, expected in cases:
        result = budget(usb, battery)
        if result != expected:
            raise AssertionError((usb, battery, expected, result))
    paused = False
    sequence = [
        (2, 1, True, "继续显示"),
        (2, 0, True, "提示并暂停"),
        (2, 0, True, "保持暂停"),
        (4, 0, False, "保持暂停"),
        (2, 0, True, "保持暂停"),
        (3, 0, True, "自动恢复"),
        (4, 0, True, "继续显示"),
    ]
    for usb, battery, stable, expected in sequence:
        event = transition(paused, usb, battery, standby_ok=True, stable=stable)
        if event != expected:
            raise AssertionError((expected, event))
        paused = event in ("提示并暂停", "保持暂停")
    if transition(False, 1, 0, standby_ok=False, stable=False) != "超出范围":
        raise AssertionError("不得把待机也无法维持的情况判为可恢复待机")
    print(f"{len(cases)} 个预算样例、{len(sequence)} 步暂停恢复及待机不可用边界通过")

    # 同一 USB 预算下，升亮先让出充电余量，弱输入仍受 QA-016/017 限制。
    controls = [
        (4, 0, 3, (3, 1, 0)),
        (4, 0, 4, (4, 0, 0)),
        (3.5, 1, 4, (3.5, 0, 0)),
        (2, 1, 4, (3, 0, 1)),
        (2, 0, 4, None),
    ]
    for usb, battery, request, expected in controls:
        actual = budget(usb, battery, requested_load=request)
        if actual != expected:
            raise AssertionError((usb, battery, request, expected, actual))
    print(f"QA-019 {len(controls)} 个亮度与供电联动算例通过")
