"""Reproducible reports. No provider call, free-form notes or source files."""
from collections import Counter
from .analytics import OUTCOME_LABELS, summarize_records, summarize_trials
from .semantics import EXPECTED_OPTIONS, expected_signature
from .diagnostics import diagnose_records

LABELS = {i["id"]: i["label"] for i in EXPECTED_OPTIONS}
LABELS["garbage"] = "算法拒识"


def layer(rule):
    if rule.startswith("POLICY_") or rule in ("CONFLICT","QUALITY_BLOCKED","CHIP_ONLY"):
        return "固件动作策略"
    if rule in ("UNMATCHED_FRAMES", "INIT_STEP_FAILURE", "NO_SCOPE_TELEMETRY", "PROTOCOL_VERSION_MISMATCH"):
        return "固件与协议"
    if rule.startswith("I2C") or rule in ("SHORT_READS", "NO_SENSOR_SAMPLES"):
        return "传感器与 I²C 通信"
    if rule.startswith("POSITION_") or rule in ("SIGNAL_CLIPPING", "DSP_NOT_RUNNING"):
        return "感应环境与位置算法"
    if rule in ("EVENT_WITHOUT_XYZ","GARBAGE_ONLY", "XYZ_WITHOUT_EVENTS", "TOUCH_ONLY"):
        return "手势分类与配置"
    return "串口与数据传输"


def evidence(records):
    """A small packet for models that cannot call tools."""
    frames = [r["frame"] for r in records if r.get("frame")]
    events = [f for f in frames if f.get("type") == "event"]
    samples = [f for f in frames if f.get("type") == "sample"]
    stats = next((f for f in reversed(frames) if f["type"] == "stats"), {})
    boot = next((f for f in reversed(frames) if f["type"] in ("hello", "heartbeat")), {})
    return {
        "device": {k:boot[k] for k in ("build_id","firmware_version","phase","init_step","init_status","init_message","init_code","probes","probe_errors","control") if k in boot},
        "sensor_counters": {k:stats[k] for k in ("polls","transfer_not_ready","matched_frames","unmatched_frames","i2c_read_failures","short_reads","config_errors","clipped_frames","valid_frames","probes","probe_errors") if k in stats},
        "trajectory_hints": dict(Counter(r["trajectory"]["class"] for r in records if r.get("trajectory"))),
        "events_with_xyz": sum(f.get("position_valid") is True and bool(f.get("xyz")) for f in events),
        "progress_samples": sum(bool((f.get("gesture_word") or 0) & 0x80000000) for f in samples),
        "sample_masks": dict(Counter(str(f.get("output_mask")) for f in samples)),
        "recent_events": [{"seq":f.get("seq"), "host_ms":r.get("host_ms"), "class":expected_signature("",f),"raw":f.get("gesture_code"),"clipping":f.get("clipping"),
                           "xyz":f.get("xyz") if f.get("position_valid") else None,
                           "decision":(f.get("policy") or {}).get("decision"),
                           "reason":(f.get("policy") or {}).get("reason"),
                           "action":(f.get("policy") or {}).get("action_id")}
                          for r in records if (f:=r.get("frame")) and f["type"]=="event"][-8:],
    }


def render(session, records, trials, skipped, state=None, log=False):
    s = summarize_records(records)
    ts = summarize_trials(trials, records)
    ev = evidence(records)
    findings = diagnose_records(records, connection_state=state)
    source = "模拟数据" if session["is_simulated"] else "真实串口"
    name = "实验日志" if log else "实验报告"
    lines = [f"# Gesture Scope · {name}", "", f"{source} · {session['id']} · {session['started_at']}",
             f"主机时间 {s['first_host_ms']} – {s['last_host_ms']} ms，跳过损坏记录 {skipped} 条。", ""]
    if state:
        lines += [f"采集中快照 · 端口 {state['windows_port']['status']} · 链路 {state['link']['status']} · 固件 {state['firmware']['phase']}", ""]
    if log:
        lines += ["## 运行时间线", "", "|主机 ms|类型|序号|内容|", "|---:|---|---:|---|"]
        previous = None
        for r in records:
            f = r.get("frame") or {}
            kind = f.get("type","error")
            if kind == "sample":
                key = (f.get("boot_id"), f.get("position_valid"), bool((f.get("gesture_word") or 0)&0x80000000))
                if hint:=r.get("trajectory"):
                    lines.append(f"|{r['host_ms']}|软件候选|{hint['start_seq']}–{hint['end_seq']}|{LABELS.get(hint['class'])} · 不计入芯片事件|")
                if previous == key:
                    continue
                previous = key
                msg = f"位置有效 {key[1]} · 识别进行中 {key[2]}"
            elif kind == "event":
                cls = expected_signature("",f)
                xyz = f.get("xyz") if f.get("position_valid") else "无定位"
                msg = f"{LABELS.get(cls,cls)} · raw {f.get('gesture_code','—')} · 削顶 {f.get('clipping','—')} · XYZ {xyz} · {(f.get('policy') or {}).get('decision','—')} · {(f.get('policy') or {}).get('reason','—')} · {(f.get('policy') or {}).get('action_id','—')}"
            elif kind == "error":
                msg = r.get("code")
            else:
                msg = " ".join(f"{k}={f[k]}" for k in ("boot_id","build_id","step","status","phase","init_step","init_status","init_message","init_code","probes","probe_errors","matched_frames","unmatched_frames","clipped_frames","valid_frames","i2c_read_failures","short_reads") if k in f)
            lines.append(f"|{r.get('host_ms')}|{kind}|{f.get('seq','—')}|{msg}|")
    else:
        rate = f"{ts['correct_rate']:.1%}" if ts["completed"] else "无已完成标注，暂不计算"
        metrics = ts["gesture_metrics"]
        def pct(key):
            v = metrics[key]
            return "无分母" if v is None else f"{v:.1%}"
        raw = s["raw_gesture_counts"]
        attempts = sum(raw.get(f"raw_{i}",0) for i in range(1,8))
        rejected = raw.get("raw_1",0)
        fraction = f"{rejected/attempts:.1%}" if attempts else "暂无原始码"
        recovered = sum((r["frame"].get("policy") or {}).get("decision")=="path_candidate"
                        for r in records if (r.get("frame") or {}).get("type")=="event")
        lines += ["## 采集与识别", "",
                  f"- 原始码 1 占比 {rejected}/{attempts}（{fraction}，分母为事件中的原始码 1–7），轨迹补判候选 {recovered} 条，未计入成功。",
                  f"- 有效动作试验 {metrics['attempts']} 次，检出 {metrics['detected']} 次，正确 {metrics['correct']} 次。",
                  f"- 检出率 {pct('detection_rate')}，检出后的分类正确率 {pct('classification_rate')}，完整识别成功率 {pct('success_rate')}。",
                  f"- 空闲误触 {metrics['false_triggers']} / {metrics['idle']}，已人工核对 HID 的动作中目视生效 {metrics['hid_ok']} / {metrics['hid_checked']}。",
                  f"- 位置有效 {s['position_valid_frames']} / {s['sample_frames']} 个周期样本，识别进行位出现 {ev['progress_samples']} 次。",
                  f"- 软件轨迹候选 {ev['trajectory_hints'] or '无'}。与芯片事件独立，可能重复或误判，不计入正确率。",
                  f"- 事件 {s['event_frames']} 条，其中同帧有效 XYZ {ev['events_with_xyz']} 条。拒识、触摸和策略拦截均可能计入事件。",
                  f"- 主机到达频率 {s['arrival_rate_hz'] or '—'} Hz，序号缺口 {s['sequence_gaps']}，解码错误 {s['decode_or_record_errors']}，重启 {s['boot_changes']} 次。",
                  f"- 设备最近自报 {ev['device'] or '未收到'}，最近计数 {ev['sensor_counters'] or '未收到'}。",
                  f"- 已完成 {ts['completed']} 次，正确 {ts['correct_like']} 次，含空闲的合计通过率 {rate}。进行中 {ts['active']} 次，作废 {ts['voided']} 次。",
                  ts['definition'], "原始事件和固件推断请对照日志，实验性多电极事件无法证明手指数量。", "",
                  "## 分项统计", "", "|预期|已完成|正确|结果分布|", "|---|---:|---:|---|"]
        for key, n in ts["by_expected"].items():
            counts = Counter(t["analysis"]["outcome"] for t in ts["trials"] if t["expected"]==key and t["status"]=="completed")
            distribution = "，".join(f"{OUTCOME_LABELS[k]} {v}" for k,v in counts.items())
            lines.append(f"|{LABELS.get(key,key)}|{n}|{counts['correct']+counts['correct_idle']}|{distribution}|")
        lines += ["", "## 排查顺序与复测", ""]
        if not findings:
            lines.append("未触发已有规则。建议以空闲和单向划动作对照，记录手距、覆盖材料和目标软件实际响应。")
        for f in findings:
            lines += [f"### {layer(f['id'])} · {f['title']}（{f['id']}）", f["summary"], *["- "+i for i in f["next_steps"]], ""]
    lines += ["", "## 试验明细", "", "|开始–结束 ms|预期|观察事件|判定|有效位置占比|", "|---|---|---|---|---|"]
    for t in ts["trials"]:
        a=t["analysis"]
        events="、".join(LABELS.get(c,c) for c in a["observed_classes"])
        ratio=a["position_valid_ratio"]
        lines.append(f"|{t['start_ms']}–{t.get('end_ms') or '—'}|{a['matching_label']}|{events or '—'}|{a['outcome_label']}|{format(ratio,'.1%') if ratio is not None else '—'}|")
    return "\n".join(lines)+"\n"
