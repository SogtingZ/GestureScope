"""Deterministic, evidence-linked diagnostics. Rules never claim unobserved causes."""

from __future__ import annotations

from collections import Counter
from statistics import median
from math import isfinite
from typing import Any, Iterable

RULE_VERSION = "1.0"


def _finding(
    rule_id: str,
    severity: str,
    title: str,
    summary: str,
    evidence: list[dict[str, Any]],
    next_steps: list[str],
    confidence: str = "medium",
) -> dict[str, Any]:
    return {
        "id": rule_id,
        "severity": severity,
        "title": title,
        "summary": summary,
        "evidence": evidence,
        "next_steps": next_steps,
        "confidence": confidence,
        "rule_version": RULE_VERSION,
    }


def _frame(record: dict[str, Any]) -> dict[str, Any] | None:
    if record.get("record") == "frame" and isinstance(record.get("frame"), dict):
        return record["frame"]
    return None


def _latest_boot_id(records: list[dict[str, Any]]) -> str | None:
    for record in reversed(records):
        frame = _frame(record)
        if frame and isinstance(frame.get("boot_id"), str):
            return frame["boot_id"]
    return None


def diagnose_connection(state: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Translate the live connection state into actionable, non-speculative findings."""
    if not state:
        return []
    findings: list[dict[str, Any]] = []
    port = state.get("windows_port") or {}
    link = state.get("link") or {}
    firmware = state.get("firmware") or {}
    port_status = port.get("status")
    if link.get("status") in ("stalled", "no_samples"):
        silent = link["status"] == "stalled"
        findings.append(_finding("STALE_LINK" if silent else "NO_SENSOR_SAMPLES", "warning",
            "遥测中断" if silent else "固件在线，暂无周期采样",
            "串口仍打开，但有效帧超时。图上只剩历史数据。" if silent else "可能是无手时没有更新。将手移入感应区并观察匹配帧计数。",
            [{"kind":"link","label":"最近样本距今 ms","value":state["stream"].get("sample_age_ms")}],
            ["检查 USB、板卡复位和串口占用，重连后核对 boot_id。" if silent else "先看初始化和 I²C 计数，再检查 D2 数据就绪线、供电和输出掩码。"]))
    if port_status == "busy":
        findings.append(
            _finding(
                "PORT_BUSY",
                "warning",
                "串口正在被其他程序占用",
                "Windows 端口存在，但后台无法取得独占访问。常见占用者是 Arduino IDE Serial Monitor。",
                [{"kind": "port", "label": port.get("port") or "端口", "value": port.get("detail") or "被占用"}],
                ["关闭 Arduino IDE 的串口监视器或其他占用该 COM 口的程序。", "回到“设备与固件”重新连接，不要同时打开两个读取端。"],
                "high",
            )
        )
    elif port_status in ("error", "absent"):
        findings.append(
            _finding(
                f"PORT_{str(port_status).upper()}",
                "warning",
                "所选串口当前不可用",
                "没有向传感器推断任何原因；当前只确认 Windows 或串口驱动层未能使用该端口。",
                [{"kind": "port", "label": port.get("port") or "端口", "value": port.get("detail") or port_status}],
                ["核对 USB 数据线、COM 号和驱动状态，然后刷新端口列表。", "若端口已出现，重新建立连接以创建新的采集会话。"],
                "high",
            )
        )
    errors = link.get("errors") or {}
    for code in ("crc_mismatch", "bad_frame_header", "invalid_json", "non_object_json", "line_too_long"):
        count = int(errors.get(code, 0))
        if count:
            findings.append(
                _finding(
                    "FRAME_INTEGRITY_ERRORS",
                    "warning",
                    "串口收到过无法通过完整性检查的数据",
                    f"已记录 {count} 次格式或校验问题。若与有效帧混杂，可能是传输干扰、写入观测固件的打印冲突或协议版本不一致。",
                    [{"kind": "decoder", "label": code, "value": count}],
                    ["查看原始错误片段，并与固件使用的 @MGC1 协议和 CRC 实现逐项对照。", "确认没有第二个程序或旧草图同时向同一端口输出。"],
                    "high",
                )
            )
            break
    if int(errors.get("foreign_text", 0)) and not link.get("valid_frames"):
        findings.append(
            _finding(
                "NO_SCOPE_TELEMETRY",
                "warning",
                "端口有文本流量，但没有 Gesture Scope 遥测",
                "收到的内容不是 @MGC1 帧，可能是旧草图日志、波特率不符或其他设备。",
                [{"kind": "decoder", "label": "foreign_text", "value": int(errors["foreign_text"])}],
                ["确认 Nano ESP32 正运行观测草图，且波特率为 115200。", "查看原始文本片段；旧草图不能提供坐标有效性与原始帧。"],
                "high",
            )
        )
    if int(errors.get("unsupported_version", 0)):
        findings.append(
            _finding(
                "PROTOCOL_VERSION_MISMATCH",
                "warning",
                "固件协议版本与本工具不一致",
                "帧的 CRC 可以验证，但版本号不是本工具支持的 v1。",
                [{"kind": "decoder", "label": "unsupported_version", "value": int(errors["unsupported_version"])}],
                ["让固件与本工具使用同一版本的协议定义。", "保留原始帧，升级解析器后再重放，避免直接丢弃。"],
                "high",
            )
        )
    if state.get("source") == "serial" and port_status == "open" and not link.get("valid_frames"):
        age = int(link.get("open_age_ms") or 0)
        if age >= 1500:
            findings.append(
                _finding(
                    "NO_VALID_TELEMETRY",
                    "warning",
                    "串口已打开但没有可校验的遥测帧",
                    "可能是板子未运行观测固件、正在复位、波特率不符或 USB 数据线只能供电。此状态不能用于判断 MGC3130 是否识别到手。",
                    [{"kind": "link", "label": "端口已打开", "value": f"{age} ms，有效帧 0"}],
                    ["先烧录并运行 GestureScopeTelemetry 观测草图。", "检查串口参数 115200 8N1，尝试板卡复位，并查看下方原始解码错误。"],
                    "high",
                )
            )
    init_failures = firmware.get("failed_steps") or []
    if init_failures:
        latest = init_failures[-1]
        title = "传感器 I²C 初始化未找到设备" if "i2c" in str(latest.get("step", "")).lower() else "传感器初始化步骤失败"
        findings.append(
            _finding(
                "I2C_OR_INIT_FAILURE" if "i2c" in str(latest.get("step", "")).lower() else "INIT_STEP_FAILURE",
                "critical",
                title,
                "这是固件报告的初始化状态，不是主机对硬件的推断。后续步骤是否有效取决于该步骤的返回值。",
                [{"kind": "init", "label": str(latest.get("step")), "value": {k: v for k, v in latest.items() if k not in ("type", "v", "boot_id")}}],
                ["核对 SDA=A4、SCL=A5、EIO0=D2、MCLR=D4、3.3V 和共地。", "修正后用固件自检或初始化日志确认对应步骤返回成功。"],
                "high",
            )
        )
    return findings


def diagnose_records(
    records: Iterable[dict[str, Any]],
    *,
    connection_state: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    rows = list(records)
    findings = diagnose_connection(connection_state)
    sid = {f["id"] for f in findings}
    frame_rows = [(r, _frame(r)) for r in rows if _frame(r) is not None]
    typed = [(r, f) for r, f in frame_rows if f is not None]
    latest_boot = _latest_boot_id(rows)
    current = [(r, f) for r, f in typed if not latest_boot or f.get("boot_id") in (None, latest_boot)]
    samples = [(r, f) for r, f in current if f.get("type") == "sample"]
    events = [(r, f) for r, f in current if f.get("type") == "event"]
    errors = [r for r in rows if r.get("record") == "error"]

    last_stats = [f for _, f in current if f.get("type") == "stats"][-2:]
    for key, title, advice in [
        ("unmatched_frames", "收到未匹配的传感器帧", "核对 0x91 消息长度与输出掩码，检查固件版本。"),
        ("short_reads", "I²C 读取长度异常", "核对驱动读取长度与输出配置，再检查总线。"),
        ("i2c_read_failures", "I²C 读取失败", "复查供电、共地、SDA/SCL 和数据就绪线。")]:
        if len(last_stats) == 2:
            a, b = (row.get(key, 0) for row in last_stats)
            if isinstance(a, int) and isinstance(b, int) and b > a:
                findings.append(_finding(key.upper(), "warning", title, f"相邻统计帧新增 {b-a} 次。",
                    [{"kind":"stats","label":key,"value":[a,b]}], [advice]))
    if events and not any(f.get("position_valid") and f.get("xyz") for _,f in events):
        findings.append(_finding("EVENT_WITHOUT_XYZ","info","手势事件没有同帧定位",
            "结果可能在手离开感应区后送达。先看识别片段内有没有有效采样。",
            [{"kind":"event","label":"事件数","value":len(events)}],
            ["对照事件前的有效位置和输出掩码 bit4，若始终无定位，检查位置输出配置和覆盖材料。"]))
    position_only = any(f.get("position_only") or
                        (isinstance(f.get("config"), dict) and f["config"].get("position_only"))
                        for _, f in current if f.get("type") in ("hello","heartbeat"))
    if not position_only and len(samples) >= 40 and not any(f.get("gesture_id") not in ("approach","hover") for _, f in events) and any(f.get("position_valid") for _, f in samples):
        findings.append(_finding("XYZ_WITHOUT_EVENTS", "info", "有位置，尚无手势事件",
            "静止或空闲也可出现这种情况。若已做划动，检查手势字段及识别进行位。",
            [{"kind":"sample","label":"本窗样本","value":len(samples)}],
            ["标注一次单向划动，观察手势位和拒识码，检查 gestures_on 配置。"]))
    if not typed and errors:
        codes = Counter(str(r.get("code")) for r in errors)
        if "FRAME_INTEGRITY_ERRORS" not in sid and not any(k in codes for k in ("foreign_text", "unsupported_version")):
            findings.append(
                _finding(
                    "ONLY_DAMAGED_FRAMES",
                    "warning",
                    "只收到了无法解析的数据",
                    "会话中有解码错误，但没有一条通过全部校验的遥测帧，因此目前没有可用于判断传感器行为的样本。",
                    [{"kind": "decoder", "label": "错误统计", "value": dict(codes)}],
                    ["打开解码错误片段，核对波特率、固件协议版本和 CRC 字节序。", "不要用乱码中的偶然数字推断坐标或手势。"],
                    "high",
                )
            )
            sid.add("ONLY_DAMAGED_FRAMES")

    # Initialization messages can be present without data frames (e.g. failed I2C scan).
    if not firmware_init_already_reported(findings):
        latest_by_step: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
        for record, frame in current:
            if frame.get("type") == "init" and frame.get("step"):
                latest_by_step[str(frame["step"])] = (record, frame)
            if frame.get("type")=="heartbeat" and frame.get("init_status")=="failed" and frame.get("init_step"):
                latest_by_step[str(frame["init_step"])]=(record,dict(frame,status="failed",message=frame.get("init_message")))
        for step, (record, frame) in latest_by_step.items():
            if frame.get("status") == "failed":
                is_i2c = "i2c" in step.lower()
                findings.append(
                    _finding(
                        "I2C_OR_INIT_FAILURE" if is_i2c else "INIT_STEP_FAILURE",
                        "critical",
                        "固件报告 I²C 扫描失败" if is_i2c else f"固件报告初始化步骤“{step}”失败",
                        str(frame.get("message") or "初始化未完成，请检查固件上报的具体错误。"),
                        [{"kind": "init", "seq": frame.get("seq"), "host_ms": record.get("host_ms"), "value": step}],
                        ["核对供电、共地、SDA/SCL 与 EIO0/MCLR 接线。", "确认 0x42 能被找到且芯片配置步骤返回成功。"],
                        "high",
                    )
                )
                break

    # Distinguish capability from validity and ADC saturation.
    masks = [f["output_mask"] for _,f in samples if isinstance(f.get("output_mask"),int)]
    if masks and not any(m & 16 for m in masks):
        findings.append(_finding("NO_XYZ_FIELD","warning","数据帧未包含 XYZ 字段",
            "输出掩码 bit 4 始终为 0，先核对固件版本和输出配置。", [{"kind":"sample","label":"掩码","value":sorted(set(masks))}],
            ["刷入纯观测预设，检查 data_output_enable 和 data_output_lock 两项。"]))
    # Position validity and coordinates.
    if samples and not any(f.get("position_valid") is True for _, f in samples+events):
        findings.append(
            _finding(
                "POSITION_NEVER_VALID",
                "warning",
                "持续收到数据帧，但位置标志从未有效",
                "固件已经收到传感器数据输出帧；本诊断窗口内没有任何一帧的 position_valid 为真。库读取函数此时返回的 0 是零填充，不是测得的原点坐标。",
                [
                    {"kind": "position", "label": "有效位置帧", "value": f"0 / {len(samples)}"},
                    {"kind": "sample", "seq": samples[-1][1].get("seq"), "host_ms": samples[-1][0].get("host_ms"), "value": samples[-1][1].get("system_info")},
                ],
                ["先确认手进入感应区并保持移动，观察 position_valid 与坐标是否一起变化。", "若无手时仍从未置位，对照固定驱动版本核查数据输出配置和原始数据帧；不要先归因于接线。"],
                "high",
            )
        )
    valid_samples = [(r, f) for r, f in samples if f.get("position_valid") is True and isinstance(f.get("xyz"), (list, tuple)) and len(f["xyz"]) == 3]
    if samples:
        ratio = len(valid_samples) / len(samples)
        if 0.02 < ratio < 0.6 and len(samples) >= 20:
            findings.append(
                _finding(
                    "POSITION_INTERMITTENT",
                    "info",
                    "有效位置呈间歇状态",
                    "部分数据帧带有效位置，部分帧没有。它可能只是手离开感应区，也可能是跟踪不稳定；需要结合操作窗口判断。",
                    [{"kind": "position", "label": "有效比例", "value": f"{len(valid_samples)}/{len(samples)} ({ratio:.0%})"}],
                    ["比较空闲窗口与标记手势窗口的 valid 比例。", "同时查看连续无效发生在移动边缘、遮挡加厚还是整个回位阶段。"],
                    "medium",
                )
            )
    if len(valid_samples) >= 5:
        xs = [f["xyz"][0] for _, f in valid_samples]
        ys = [f["xyz"][1] for _, f in valid_samples]
        zs = [f["xyz"][2] for _, f in valid_samples]
        ranges = (max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs))
        if max(ranges) <= 1:
            findings.append(
                _finding(
                    "POSITION_STATIC",
                    "info",
                    "位置标志有效，但三轴读数没有变化",
                    "在足够多的有效样本中，XYZ 的极差都不超过 1 个原始计数。若实验员确实没有移动手，这可能正常。",
                    [
                        {"kind": "position", "label": "XYZ 范围", "value": list(ranges)},
                        {"kind": "position", "label": "样本数", "value": len(valid_samples)},
                    ],
                    ["在有效样本窗口内缓慢移动手掌，确认坐标是否随位置改变。", "若不随运动改变，再用原始帧和配置核对该版本驱动的坐标字段解析。"],
                    "medium",
                )
            )

    # CIC is a five-channel uncalibrated reading, with the documented 32000 offset.
    # Identify a channel with very little response relative to the other electrodes.
    cic = [f["cic"] for _,f in samples if isinstance(f.get("cic"), list) and len(f["cic"]) == 5
           and all(isinstance(v,(int,float)) and isfinite(v) for v in f["cic"])]
    if len(cic)>=20:
        ranges=[max(x[i] for x in cic)-min(x[i] for x in cic) for i in range(5)]
        labels=["南 S","西 W","北 N","东 E","中心 C"]
        if max(ranges)>20:
            quiet=[labels[i] for i,v in enumerate(ranges) if v<max(ranges)*0.02 and v<5]
            if quiet:
                findings.append(_finding("ELECTRODE_IMBALANCE","warning","电极响应明显不平衡",
                    " / ".join(quiet)+" 的变化范围远小于其他电极。需用定向移动对照接线、电极耦合和 AFE 匹配。",
                    [{"kind":"electrode","label":"CIC 峰峰值 S/W/N/E/C","value":[round(v,2) for v in ranges]}],
                    ["手离场后记录空场 CIC，分别沿南北、西东方向移动，比较对侧电极。","检查对应电极的连接和周围导体；空场匹配试验只在保持静止和无遮挡时进行。"]))
    rail=[f for r,f in samples if f.get("position_valid") and isinstance(f.get("xyz"),list)
          and any(isinstance(v,(int,float)) and (v<=128 or v>=65407) for v in f["xyz"])]
    if len(rail)>=5:
        findings.append(_finding("POSITION_RAIL","warning","有效坐标频繁达到边界",
            f"{len(rail)} 帧至少一轴接近量程边界。PPT 模式不会以接近 X/Y 边界的坐标确认轨迹。",
            [{"kind":"position","label":"边界样本数","value":len(rail)}],
            ["检查电极响应与空场校准，比较同一路径的芯片原始坐标。"]))
    # Flags from raw samples.
    clipping = [(r, f) for r, f in samples if f.get("clipping") is True]
    if clipping:
        findings.append(
            _finding(
                "SIGNAL_CLIPPING",
                "warning",
                "传感器系统状态报告了 clipping",
                "clipping 位来自数据帧的系统状态字样。它可能影响定位或识别质量，但仅凭该位不能区分距离、电极耦合或增益配置。",
                [{"kind": "sample", "seq": clipping[-1][1].get("seq"), "host_ms": clipping[-1][0].get("host_ms"), "value": len(clipping)}],
                ["比较不同手距、覆盖厚度与位置下的 occurrence。", "先固定环境做对照，再决定是否调整硬件或增益参数。"],
                "high",
            )
        )
    dsp_off = [(r, f) for r, f in samples if f.get("dsp_running") is False]
    if dsp_off:
        findings.append(
            _finding(
                "DSP_NOT_RUNNING",
                "critical",
                "系统状态报告 DSP 未运行",
                "数据帧中的 dsp_running=False。它不是正常识别结果，应先停止根据手势表现调参。",
                [{"kind": "sample", "seq": dsp_off[-1][1].get("seq"), "host_ms": dsp_off[-1][0].get("host_ms"), "value": len(dsp_off)}],
                ["核对原始帧位定义和固件解析，再检查传感器初始化的返回状态与供电。", "在 DSP 运行状态恢复前，不把手势缺失解释为动作太快。"],
                "high",
            )
        )

    # Event interpretation.
    event_classes = []
    for _, f in events:
        code = int(f.get("gesture_code") or 0)
        mask = int(f.get("touch_raw") or 0)
        if code:
            event_classes.append("garbage" if code == 1 else "gesture")
        elif mask & 0x03E0:
            event_classes.append("tap")
        elif mask & 0x7C00:
            event_classes.append("double_tap")
        elif mask & 0x001F:
            event_classes.append("touch")
    counts = Counter(event_classes)
    if counts.get("garbage") and not any(counts.get(k) for k in ("gesture", "tap", "double_tap", "touch")):
        findings.append(
            _finding(
                "GARBAGE_ONLY",
                "info",
                "只观察到算法拒识（garbage）",
                "原始码 1 是拒识类别，不是某一种方向或点击。它说明帧已经到达解码层，但现有识别结果没有产出一个可用手势。",
                [{"kind": "gesture", "label": "raw_gesture=1", "value": counts["garbage"]}],
                ["在标记尝试窗口内比较动作幅度、速度、手距和覆盖条件。", "观察拒识期间 position_valid 是否有效；这能区分拒识与完全没有跟踪。"],
                "high",
            )
        )
    if counts.get("touch") and not any(counts.get(k) for k in ("gesture", "tap", "double_tap")):
        findings.append(
            _finding(
                "TOUCH_ONLY",
                "info",
                "只观察到电极触摸位",
                "触摸位图发生了变化，没有看到 Tap、Double Tap 或原始划动事件。不同位图不能合并成一个“点击”。",
                [{"kind": "touch", "label": "touch bits", "value": counts["touch"]}],
                ["展开最近事件，核对具体电极与 touch/tap/double-tap 位族。", "若要验证点击，保持手指轻点后抬起，并确认策略镜像与人工观察都记录。"],
                "high",
            )
        )
    blocked_same = []
    blocked_cooldown = []
    for record, frame in events:
        policy = frame.get("policy") if isinstance(frame.get("policy"), dict) else {}
        decision = policy.get("decision")
        if decision == "same_state":
            blocked_same.append((record, frame))
        if decision == "cooldown_blocked":
            blocked_cooldown.append((record, frame))
    for cause, title, step in [
        ("conflict","手势与当前控制状态冲突","检查 pointer_active、接触位和轨迹方向。先离场再划动，PPT 测试可关闭指针跟随。"),
        ("chip_only","芯片有候选，轨迹不足","先检查有效定位。让手掌横跨感应区，保持运动方向和速度稳定。"),
        ("quality_blocked","信号质量保护已生效","若持续削顶，移开手和金属物，空场复位后观察 10 秒。若 DSP 暂停，检查运行状态与连接。")]:
        matches=[(r,f) for r,f in events if (f.get("policy") or {}).get("decision")==cause]
        if matches:
            row,frame=matches[-1]
            descriptions={"clipping":"削顶","dsp_off":"DSP 暂停","recovering":"恢复期","missing_path":"轨迹不足",
                          "touch_priority":"触摸优先","opposite_path":"方向冲突","mode_filter":"模式过滤","pointer_active":"指针跟随"}
            counts_by_reason=Counter(descriptions.get(f["policy"].get("reason"),"其他") for _,f in matches)
            summary=" · ".join(f"{key} {count} 次" for key,count in counts_by_reason.items())
            findings.append(_finding(cause.upper(),"warning",title,summary,
                [{"kind":"event","host_ms":row["host_ms"],"label":"最近原因","value":frame["policy"].get("reason")}],[step]))
    if blocked_cooldown:
        findings.append(
            _finding(
                "POLICY_COOLDOWN",
                "info",
                "镜像策略曾因冷却拦截事件",
                "传感器已经产出事件，但策略镜像按配置的冷却规则没有生成动作。这不等于硬件没有识别，也不等于真实 HID 已发送。",
                [{"kind": "event", "seq": blocked_cooldown[-1][1].get("seq"), "host_ms": blocked_cooldown[-1][0].get("host_ms"), "value": len(blocked_cooldown)}],
                ["对照事件间隔和配置的冷却时间。", "如需提高连续触发率，应单独记录漏触发与误触发，再决定是否缩短冷却。"],
                "high",
            )
        )
    if blocked_same:
        findings.append(
            _finding(
                "POLICY_SAME_STATE",
                "info",
                "镜像策略因同值状态没有重复执行",
                "这些事件的原始手势码与前态相同，固件按 code != lastGesture 的逻辑没有产生新动作。手是否完成回位需要由实验员和轨迹共同判断。",
                [{"kind": "event", "seq": blocked_same[-1][1].get("seq"), "host_ms": blocked_same[-1][0].get("host_ms"), "value": len(blocked_same)}],
                ["在单次试验后留出回位窗口，并观察 last-state 决策何时恢复。", "比较相同手势连续尝试与手离开后重做的差异。"],
                "high",
            )
        )

    # Stream quality from explicit counters and host arrival stamps.
    seq_values = [(r, f) for r, f in current if f.get("type") == "sample" and isinstance(f.get("seq"), int)]
    gaps = 0
    for (_, a), (_, b) in zip(seq_values, seq_values[1:]):
        diff = int(b["seq"]) - int(a["seq"])
        if diff > 1:
            gaps += diff - 1
    boot_ids = []
    for _, f in typed:
        boot = f.get("boot_id")
        if boot and (not boot_ids or boot_ids[-1] != boot):
            boot_ids.append(boot)
    if len(boot_ids) > 1:
        findings.append(
            _finding(
                "DEVICE_REBOOT",
                "info",
                "会话期间设备重新启动过",
                "启动标识发生变化，序号与初始化状态应从新的启动重新解释。采样缺口跨越重启时不应直接视为传感器漏帧。",
                [{"kind": "boot", "label": "启动标识", "value": boot_ids}],
                ["查看重启前后的初始化步骤与供电、复位事件。", "比较重启后的原始事件是否与重启前使用相同构建和配置。"],
                "high",
            )
        )
    if gaps:
        findings.append(
            _finding(
                "SEQUENCE_GAPS",
                "warning",
                "遥测样本序号不连续",
                "同一启动内存在缺失的 sample 序号。缺口可能来自发送队列丢弃、USB/串口传输或主机读取延迟，现有证据只能定位到遥测链未保持完整序号。",
                [{"kind": "sequence", "label": "估算缺失条数", "value": gaps}],
                ["同时查看固件 stats 中的发送丢弃与主机解码错误计数。", "若只在高频事件时出现，降低周期采样率并优先保留事件帧，再复测。"],
                "high",
            )
        )
    dropped_values = []
    for _, f in typed:
        if f.get("type") == "stats":
            value = f.get("tx_dropped", f.get("dropped"))
            if isinstance(value, (int, float)):
                dropped_values.append((_, f, value))
    if dropped_values and dropped_values[-1][2] > 0:
        record, f, value = dropped_values[-1]
        findings.append(
            _finding(
                "FIRMWARE_DROPPED_FRAMES",
                "warning",
                "固件统计显示有遥测帧未发送",
                "发送端主动报告丢弃计数大于零，说明当前记录可能不包含固件准备报告的全部遥测。",
                [{"kind": "stats", "seq": f.get("seq"), "host_ms": record.get("host_ms"), "value": value}],
                ["降低周期采样频率或串口流量，检查是否同时启用了额外调试打印。", "不要用该会话的完整率或漏检率直接给算法下结论。"],
                "high",
            )
        )
    if len(seq_values) >= 10:
        times = [float(r.get("host_ms", 0)) for r, _ in seq_values]
        span = times[-1] - times[0]
        if span >= 1500 and not gaps and len(boot_ids) <= 1:
            rate = (len(times) - 1) * 1000 / span
            hello = next((f for _, f in current if f.get("type") == "hello"), None)
            target = 20.0
            if hello and isinstance(hello.get("config"), dict):
                try:
                    target = float(hello["config"].get("sample_rate_hz", target))
                except (TypeError, ValueError):
                    pass
            if target > 0 and rate < 0.5 * target:
                intervals = [b - a for a, b in zip(times, times[1:]) if b >= a]
                findings.append(
                    _finding(
                        "LOW_SAMPLE_RATE",
                        "info",
                        "主机实际收到的周期样本低于配置目标",
                        "该速率由主机收包时间计算，只代表到达电脑的频率，不能直接换算成传感器内部采样率或端到端延迟。",
                        [
                            {"kind": "rate", "label": "实际到达", "value": f"{rate:.1f} 帧/秒"},
                            {"kind": "rate", "label": "配置目标", "value": f"{target:g} 帧/秒"},
                            {"kind": "rate", "label": "中位到达间隔", "value": f"{median(intervals):.0f} ms"},
                        ],
                        ["核对固件采样节拍、循环阻塞和发送丢弃。", "确认是否由模拟器的低速链路场景或主机负载造成，再调整周期采样率。"],
                        "high",
                    )
                )
    return findings


def firmware_init_already_reported(findings: list[dict[str, Any]]) -> bool:
    return any(f["id"] in ("I2C_OR_INIT_FAILURE", "INIT_STEP_FAILURE") for f in findings)

