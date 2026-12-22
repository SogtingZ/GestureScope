"""Namespaced gesture, touch, and policy semantics.

Raw gesture values come from DFRobot_MGC3130's eGestureInfo_t enum. Firmware
sketch codes intentionally live in a separate namespace.
"""

from __future__ import annotations

from typing import Any

RAW_GESTURES: dict[int, dict[str, str]] = {
    0: {"id": "none", "label": "无手势", "kind": "idle"},
    1: {"id": "garbage", "label": "拒识（garbage）", "kind": "rejected"},
    2: {"id": "flick_lr", "label": "左→右划动", "kind": "gesture"},
    3: {"id": "flick_rl", "label": "右→左划动", "kind": "gesture"},
    4: {"id": "flick_du", "label": "下→上划动", "kind": "gesture"},
    5: {"id": "flick_ud", "label": "上→下划动", "kind": "gesture"},
    6: {"id": "circle_cw", "label": "顺时针画圈", "kind": "gesture"},
    7: {"id": "circle_ccw", "label": "逆时针画圈", "kind": "gesture"},
}

# These are the codes printed by StepByStep_Test_NanoESP32.ino, not raw codes.
FIRMWARE_CODES: dict[int, dict[str, str]] = {
    0: {"id": "none", "label": "无手势"},
    1: {"id": "flick_lr", "label": "左→右划动"},
    2: {"id": "flick_rl", "label": "右→左划动"},
    3: {"id": "flick_du", "label": "下→上划动"},
    4: {"id": "flick_ud", "label": "上→下划动"},
    5: {"id": "circle_cw", "label": "顺时针画圈"},
    6: {"id": "circle_ccw", "label": "逆时针画圈"},
    7: {"id": "touch_or_tap", "label": "触摸／点击（任意位）"},
    8: {"id": "position_present", "label": "存在位置信息"},
}

ACTION_CODES: dict[int, dict[str, Any]] = {
    0: {"id": "none", "label": "无动作"},
    1: {"id": "next_page", "label": "下一页"},
    2: {"id": "prev_page", "label": "上一页"},
    3: {"id": "first_page", "label": "第一页（Home）"},
    4: {"id": "last_page", "label": "最后一页（End）"},
    5: {"id": "scroll_down", "label": "向下滚动"},
    6: {"id": "scroll_up", "label": "向上滚动"},
    8: {"id":"double_click", "label":"鼠标左键双击"},
    9: {"id":"arm_pointer", "label":"准备悬停定位"},
    10: {"id":"track_pointer", "label":"开启指针跟随"},
    11: {"id":"page_down", "label":"向下翻页 · PgDn"},
    12: {"id":"page_up", "label":"向上翻页 · PgUp"},
    13: {"id":"volume_up", "label":"提高音量"},
    14: {"id":"volume_down", "label":"降低音量"},
    15: {"id":"brightness_up", "label":"提高亮度"},
    16: {"id":"brightness_down", "label":"降低亮度"},
    7: {"id": "left_click", "label": "鼠标左键单击"},
}

POLICY_DECISIONS: dict[str, str] = {
    "state":"感应状态改变",
    "quality_blocked":"信号异常，已阻止输出",
    "path_candidate":"芯片拒识 · 轨迹候选",
    "chip_only":"仅芯片候选 · 轨迹未验证",
    "contact":"仅接触，等待轻击",
    "conflict":"输入冲突，已拦截",
    "recognized": "已识别 · 仅预览",
    "same_state": "被同值去重拦截",
    "cooldown_blocked": "被冷却规则拦截",
    "ignored_no_gesture": "无原始手势",
    "ignored_garbage": "算法拒识，不映射动作",
    "touch_fallback": "由触摸信息命中动作",
    "unbound": "识别类型未绑定动作",
    "reported": "策略镜像事件",
    "unknown": "未知",
}

TOUCH_BITS: list[tuple[int, str, str, str]] = [
    (0, "touch_down", "touch", "下"),
    (1, "touch_left", "touch", "左"),
    (2, "touch_up", "touch", "上"),
    (3, "touch_right", "touch", "右"),
    (4, "touch_center", "touch", "中"),
    (5, "tap_down", "tap", "下"),
    (6, "tap_left", "tap", "左"),
    (7, "tap_up", "tap", "上"),
    (8, "tap_right", "tap", "右"),
    (9, "tap_center", "tap", "中"),
    (10, "double_tap_down", "double_tap", "下"),
    (11, "double_tap_left", "double_tap", "左"),
    (12, "double_tap_up", "double_tap", "上"),
    (13, "double_tap_right", "double_tap", "右"),
    (14, "double_tap_center", "double_tap", "中"),
]
TOUCH_MASKS = {
    "touch": 0x001F,
    "tap": 0x03E0,
    "double_tap": 0x7C00,
    "all": 0x7FFF,
}


def gesture_info(code: Any) -> dict[str, Any]:
    try:
        numeric = int(code)
    except (TypeError, ValueError):
        numeric = -1
    base = RAW_GESTURES.get(numeric)
    if base:
        return {"raw": numeric, **base, "known": True}
    return {"raw": numeric, "id": "reserved", "label": f"未定义原始码 {numeric}", "kind": "unknown", "known": False}


def firmware_code_info(code: Any) -> dict[str, Any]:
    try:
        numeric = int(code)
    except (TypeError, ValueError):
        numeric = -1
    base = FIRMWARE_CODES.get(numeric)
    return {"code": numeric, **(base or {"id": "unknown", "label": f"未知固件码 {numeric}"})}


def action_info(code: Any) -> dict[str, Any]:
    try:
        numeric = int(code) if code is not None else 0
    except (TypeError, ValueError):
        numeric = 0
    base = ACTION_CODES.get(numeric)
    return {"code": numeric, **(base or {"id": "unknown", "label": f"未知动作码 {numeric}"})}


def decode_touch(mask: Any) -> dict[str, Any]:
    try:
        numeric = int(mask) & 0x7FFFFFFF
    except (TypeError, ValueError):
        numeric = 0
    active = []
    for bit, identifier, family, electrode in TOUCH_BITS:
        if numeric & (1 << bit):
            active.append({"bit": bit, "id": identifier, "family": family, "electrode": electrode})
    families = {
        family: any(item["family"] == family for item in active)
        for family in ("touch", "tap", "double_tap")
    }
    return {"hex": f"0x{numeric:08X}", "value": numeric, "active": active, "families": families}


def enrich_frame(payload: dict[str, Any]) -> dict[str, Any]:
    """Return a UI-ready copy; never overwrite the original wire payload."""
    frame_type = payload.get("type")
    result: dict[str, Any] = {}
    if frame_type in ("sample", "event"):
        valid = payload.get("position_valid") is True
        xyz = payload.get("xyz")
        if valid and isinstance(xyz, (list, tuple)) and len(xyz) == 3:
            position = {
                "valid": True,
                "x": xyz[0],
                "y": xyz[1],
                "z": xyz[2],
                "label": "位置有效（传感器原始计数）",
            }
        else:
            # Even if a producer accidentally includes numeric coordinates, an unset or
            # false validity flag wins. This is the central zero-versus-invalid rule.
            position = {"valid": False, "x": None, "y": None, "z": None, "label": "位置无效（不绘制原点）"}
        policy = payload.get("policy")
        if not isinstance(policy, dict):
            policy = {}
        decision = str(policy.get("decision") or "unknown")
        result["semantics"] = {
            "raw_gesture": gesture_info(payload.get("gesture_code", 0)),
            "touch": decode_touch(payload.get("touch_raw", 0)),
            "position": position,
            "policy": {
                "decision": decision,
                "decision_label": "固件已请求键鼠输出" if decision=="recognized" and policy.get("mirror_only") is False else POLICY_DECISIONS.get(decision, decision),
                "action": action_info(policy.get("action_code", 0)) if decision in ("recognized", "touch_fallback","state") else action_info(0),
                "would_execute": decision in ("recognized", "touch_fallback") and int(policy.get("action_code") or 0) != 0,
                "mirror_only": policy.get("mirror_only") is not False,
                "reason": str(policy.get("reason") or ""),
            },
        }
    return result


def expected_signature(expected: str, payload: dict[str, Any]) -> str | None:
    """Classify an event relative to an operator's expected label.

    Returns the observed class id for event frames that represent a user-level
    event, or None for empty/sample/heartbeat frames.
    """
    if payload.get("type") != "event":
        return None
    gid = payload.get("gesture_id")
    if gid == "blocked":
        # Older firmware used this id even for a directional raw code.
        gid = None
    if gid in ("tap_cancelled", "unknown"):
        return "garbage"
    if gid in {opt["id"] for opt in EXPECTED_OPTIONS if opt["id"] != "idle"}:
        return gid
    gesture = gesture_info(payload.get("gesture_code", 0))
    touch = decode_touch(payload.get("touch_raw", 0))
    gid = gesture["id"]
    if gid not in ("none",):
        return gid
    if touch["families"]["double_tap"]:
        return "double_tap"
    if touch["families"]["tap"]:
        return "tap"
    if touch["families"]["touch"]:
        return "touch"
    return None


def matches_expected(expected: str, observed: str | None) -> bool:
    if observed is None:
        return False
    if expected == "tap":
        return observed == "tap"
    if expected == "touch":
        return observed == "touch"
    if expected == "double_tap":
        return observed == "double_tap"
    return observed == expected


EXPECTED_OPTIONS: list[dict[str, str]] = [
    {"id": "flick_lr", "label": "左→右划动"},
    {"id": "flick_rl", "label": "右→左划动"},
    {"id": "flick_du", "label": "下→上划动"},
    {"id": "flick_ud", "label": "上→下划动"},
    {"id": "circle_cw", "label": "顺时针画圈"},
    {"id": "circle_ccw", "label": "逆时针画圈"},
    {"id": "tap", "label": "轻触／Tap"},
    {"id": "double_tap", "label": "双击／Double Tap"},
    {"id": "touch", "label": "触摸电极（Touch）"},
    {"id":"approach","label":"接近感应区"},
    {"id":"hover","label":"稳定悬停"},
    {"id":"multi_lr","label":"多电极右划（实验）"},
    {"id":"multi_rl","label":"多电极左划（实验）"},
    {"id": "idle", "label": "空闲／不应触发"},
]

