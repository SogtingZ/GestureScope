import type { FramePayload, FrameSemantics, RecordEnvelope } from '../types'

export const RAW_GESTURE_NAMES: Record<number, { id: string; label: string; tone: string }> = {
  0: { id: 'none', label: '无手势', tone: 'muted' },
  1: { id: 'garbage', label: '拒识 garbage', tone: 'amber' },
  2: { id: 'flick_lr', label: '左→右划动', tone: 'cyan' },
  3: { id: 'flick_rl', label: '右→左划动', tone: 'cyan' },
  4: { id: 'flick_du', label: '下→上划动', tone: 'violet' },
  5: { id: 'flick_ud', label: '上→下划动', tone: 'violet' },
  6: { id: 'circle_cw', label: '顺时针画圈', tone: 'lime' },
  7: { id: 'circle_ccw', label: '逆时针画圈', tone: 'lime' },
}

export const EXPECTED_NAMES: Record<string, string> = {
  idle: '空闲／不应触发',
  flick_lr: '左→右划动',
  flick_rl: '右→左划动',
  flick_du: '下→上划动',
  flick_ud: '上→下划动',
  circle_cw: '顺时针画圈',
  circle_ccw: '逆时针画圈',
  tap: '单击',
  approach:'接近感应区', hover:'稳定悬停', multi_lr:'多电极右划', multi_rl:'多电极左划',
  tap_cancelled:'单击已取消',blocked:'无可用分类',unknown:'未知手势',
  double_tap: '双击',
  touch: '触摸电极',
  garbage: '拒识 garbage',
}

export const POLICY_DECISIONS: Record<string, string> = {
  chip_only:'芯片候选 · 轨迹未验证',quality_blocked:'质量异常 · 未执行',conflict:'条件不符 · 未执行',
  recognized: '已识别，镜像策略产生动作',
  same_state: '被同值去重拦截',
  cooldown_blocked: '被冷却规则拦截',
  ignored_no_gesture: '无原始手势',
  ignored_garbage: '拒识，不映射动作',
  touch_fallback: '由触摸兜底命中',
  unbound: '未绑定动作',
  unknown: '未知',
}

export function frameOf(record: RecordEnvelope): FramePayload | null {
  return record.record === 'frame' && record.frame ? record.frame : null
}

export function semanticsOf(record: RecordEnvelope): Partial<FrameSemantics> {
  const frame = frameOf(record)
  if (!frame) return {}
  if (record.semantics) return record.semantics
  const code = Number(frame.gesture_code ?? frame.gesture_raw ?? 0)
  const raw = RAW_GESTURE_NAMES[code] ?? { id: 'reserved', label: `未定义原始码 ${code}`, tone: 'amber' }
  return {
    raw_gesture: { raw: code, ...raw, kind: code === 1 ? 'rejected' : code === 0 ? 'idle' : 'gesture', known: code in RAW_GESTURE_NAMES },
    touch: {
      hex: `0x${Number(frame.touch_raw ?? 0).toString(16).toUpperCase().padStart(8, '0')}`,
      value: Number(frame.touch_raw ?? 0),
      active: [],
      families: { touch: false, tap: false, double_tap: false },
    },
    position:
      frame.position_valid === true && Array.isArray(frame.xyz)
        ? { valid: true, x: frame.xyz[0], y: frame.xyz[1], z: frame.xyz[2], label: '位置有效（传感器原始计数）' }
        : { valid: false, x: null, y: null, z: null, label: '位置无效（不绘制原点）' },
    policy: {
      decision: String(frame.policy?.decision ?? 'unknown'),
      decision_label: POLICY_DECISIONS[String(frame.policy?.decision ?? 'unknown')] ?? '未知',
      action: { code: Number(frame.policy?.action_code ?? 0), id: 'none', label: '无动作' },
      would_execute: false,
      mirror_only: true,
      reason: String(frame.policy?.reason ?? ''),
    },
  }
}

export function fmtMs(ms: number | null | undefined): string {
  if (ms === null || ms === undefined || Number.isNaN(ms)) return '—'
  if (ms < 1000) return `${ms.toFixed(0)} ms`
  if (ms < 60_000) return `${(ms / 1000).toFixed(2)} s`
  const minutes = Math.floor(ms / 60_000)
  const seconds = Math.floor((ms % 60_000) / 1000)
  return `${minutes}m ${seconds.toString().padStart(2, '0')}s`
}

export function fmtDuration(ms: number): string {
  if (ms < 1000) return `${Math.max(0, Math.round(ms))} ms`
  const seconds = Math.floor(ms / 1000)
  return `${Math.floor(seconds / 60)}:${(seconds % 60).toString().padStart(2, '0')}`
}

export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.valueOf())) return iso
  return date.toLocaleString('zh-CN', { hour12: false, month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit' })
}

export function shortHex(value: string | null | undefined, length = 12): string {
  if (!value) return '—'
  return value.length > length ? `${value.slice(0, length)}…` : value
}

export function sourceLabel(source: string, isSimulated?: boolean): string {
  if (isSimulated || source === 'simulator') return '模拟源'
  if (source === 'serial') return '真实串口'
  return '未开始'
}

