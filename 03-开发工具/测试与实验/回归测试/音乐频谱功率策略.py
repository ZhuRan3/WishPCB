"""QA-015/016 的离线决策样例。使用归一化假设单位，不控制设备。"""


def budget(usb, battery):
    """输入为可用预算，返回整机、充电、电池补足预算。None 表示待决。"""
    normal, readable, charge_limit = 4, 3, 2
    if usb >= normal:
        return normal, min(usb - normal, charge_limit), 0
    load = max(usb, readable)
    gap = load - usb
    if gap > battery:
        return None
    return load, 0, gap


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
    print(f"QA-015/016 {len(cases)} 个离线算例通过，补足能力不足留给 QA-017")
