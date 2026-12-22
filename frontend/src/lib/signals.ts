import type { RecordEnvelope as Row, ScopeState } from '../types'
import { EXPECTED_NAMES, semanticsOf } from './format'

export function eventId(row: Row) {
  const id=row.frame?.gesture_id
  // v0.3.0 and v0.3.1 replaced the gesture id with "blocked". Decode the retained payload.
  if(id==='blocked'){
    const raw=semanticsOf(row).raw_gesture
    if(raw?.raw)return raw.id
    const touch=Number(row.frame?.touch_raw??0)
    return touch&0x7c00?'double_tap':touch&0x3e0?'tap':touch&31?'touch':'blocked'
  }
  return id
}

export function outputNote(row: Row) {
  const p=semanticsOf(row).policy
  if(!p)return ''
  const reasons:Record<string,string>={
    clipping:'信号削顶',recovering:'信号恢复期',dsp_off:'DSP 暂停',missing_path:'轨迹不足',
    mode_filter:'模式过滤',pointer_active:'指针跟随中',opposite_path:'轨迹方向冲突',touch_priority:'触摸优先',
    action_spacing:'冷却期',late_double:'迟到的双击'
  }
  if(p.decision==='path_candidate')return p.reason==='electrode_path'?'电极候选 · 未执行':'轨迹候选 · 未执行'
  if(p.decision==='chip_only')return '仅芯片候选 · 轨迹不足'
  if(['conflict','quality_blocked','cooldown_blocked','same_state'].includes(p.decision))
    return reasons[p.reason] ? reasons[p.reason]+' · 未执行' : p.decision_label
  return ''
}

export function eventTitle(row: Row) {
  const id=eventId(row)
  if(id && row.frame?.policy?.decision==='path_candidate')return (row.frame?.policy?.reason==='electrode_path'?'电极推测 · ':'轨迹推测 · ')+(EXPECTED_NAMES[id]??id)
  if(id && EXPECTED_NAMES[id])return EXPECTED_NAMES[id]
  const sem = semanticsOf(row)
  const labels = sem.touch?.active.map(t => ({ touch: '触摸', tap: '轻触', double_tap: '双击' }[t.family] || t.family) + '·' + t.electrode) ?? []
  if (sem.raw_gesture?.raw) labels.unshift(sem.raw_gesture.label)
  return labels.join(' / ') || '事件'
}

export function progress(row?: Row) {
  return !!((row?.frame?.gesture_word ?? 0) & 0x80000000)
}

export function timeline(samples: Row[], events: Row[]) {
  // Keep both sources visible but count one physical reading only once.
  const rows = [...samples.slice(-500), ...events.slice(-400)].sort((a,b) => (a.host_ms ?? 0) - (b.host_ms ?? 0))
  const points = new Map<string, Row>()
  for (const r of rows) {
    const f = r.frame!
    const id = [f.boot_id, f.t_ms ?? r.host_ms, f.frame_seq, f.position_valid, f.xyz].join('/')
    const prior=points.get(id)
    const latency = Math.max(0,(f.decided_ms ?? 0) - (f.t_ms ?? 0))
    // Position delayed tap markers at capture time, without changing the ledger.
    if (!prior) points.set(id, latency ? {...r,host_ms:Math.max(0,(r.host_ms??0)-latency)} : r)
    else points.set(id,{...(r.kind==='event'?r:prior),host_ms:prior.host_ms,trajectory:prior.trajectory ?? r.trajectory})
  }
  return [...points.values()].sort((a,b)=>(a.host_ms??0)-(b.host_ms??0)).slice(-240)
}

export const labels: Record<string,string> = {
  streaming:'遥测在线', no_samples:'等待采样', stalled:'遥测中断', port_unavailable:'端口不可用',
  no_telemetry:'等待遥测', unrecognized_text:'非遥测文本', corrupt:'帧损坏', protocol_mismatch:'协议不符',
  opening:'连接中', idle:'未连接', running:'运行中', waiting:'等待握手', initializing:'初始化中',
  running_no_position:'运行中 · 无定位', degraded_dsp_not_running:'DSP 暂停', init_failed:'初始化失败',
  waiting_for_data:'初始化完成 · 等待数据', open:'已打开', absent:'未发现', error:'异常', busy:'被占用',
  approach_on:'启用接近检测',gestures_off:'关闭芯片手势',touch_off:'关闭触摸',approach_off:'关闭低功耗接近',data_output_enable:'启用坐标与手势输出',calibrate:'空场校准',i2c_scan:'I²C 扫描', sensor_reset_begin:'复位配置', airwheel_off:'关闭转轮', gestures_on:'开启手势',
  touch_on:'开启触摸', data_output_lock:'锁定输出', ok:'通过', failed:'失败', retrying:'重试', start:'进行中', skipped:'跳过',
}
export const live = (s:ScopeState) => s.link.status === 'streaming' && s.windows_port.status === 'open'
