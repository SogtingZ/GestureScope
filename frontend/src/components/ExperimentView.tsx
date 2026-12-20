import { Readout } from './Monitor'
import { TimeSeries } from './CanvasChart'
import { timeline } from '../lib/signals'
import { FormEvent, useEffect, useRef, useState } from 'react'
import { BookOpenCheck, Check, CircleStop, Clock3, Edit3, FlaskConical, Play, RotateCcw, Trash2 } from 'lucide-react'
import { api } from '../lib/api'
import { fmtMs, sourceLabel } from '../lib/format'
import type { ExpectedOption, RecordEnvelope, ScopeState, Trial, TrialSummary } from '../types'

interface Props {
  state: ScopeState
  samples: RecordEnvelope[]
  events: RecordEnvelope[]
  trialTick: number
  onNotify: (message: string, kind?: 'error' | 'info') => void
}

const EMPTY_SUMMARY: TrialSummary = {
  total: 0, completed: 0, active: 0, voided: 0, outcomes: {}, by_expected: {}, correct_like: 0, correct_rate: null, trials: [], definition: '',
}

function outcomeTone(outcome: string): string {
  if (outcome === 'correct' || outcome === 'correct_idle') return 'good'
  if (outcome === 'misclassified' || outcome === 'false_trigger' || outcome === 'duplicate') return 'bad'
  if (outcome === 'no_event' || outcome === 'rejected') return 'warn'
  return 'neutral'
}

export default function ExperimentView({ state, samples, events, trialTick, onNotify }: Props) {
  const [options, setOptions] = useState<ExpectedOption[]>([])
  const [summary, setSummary] = useState<TrialSummary>(EMPTY_SUMMARY)
  const [expected, setExpected] = useState('flick_lr')
  const [material, setMaterial] = useState('无遮挡')
  const [thickness, setThickness] = useState('')
  const [hand, setHand] = useState('右手')
  const [distance, setDistance] = useState('5')
  const [region, setRegion] = useState('中心')
  const [hidResult, setHidResult] = useState('未验证（仅观测固件）')
  const [notes, setNotes] = useState('')
  const [busy, setBusy] = useState(false)
  const [editing, setEditing] = useState<string | null>(null)
  const requestId = useRef(0)
  const sessionId = state.session_id
  const scores=summary.gesture_metrics
  const percent=(v?:number|null)=>v==null?"—":(100*v).toFixed(1)+"%"
  const activeTrial = summary.trials.find((trial) => trial.status === 'active')

  async function loadTrials(showError = false) {
    if (!sessionId) {
      setSummary(EMPTY_SUMMARY)
      return
    }
    const thisId = ++requestId.current
    try {
      const result = await api<TrialSummary>(`/api/sessions/${sessionId}/trials`)
      if (thisId === requestId.current) setSummary(result)
    } catch (error) {
      if (showError) onNotify(error instanceof Error ? error.message : '读取试验失败', 'error')
    }
  }

  useEffect(() => {
    void bootstrapOptions()
  }, [])

  async function bootstrapOptions() {
    try {
      const response = await fetch('/api/bootstrap', { cache: 'no-store' })
      const data = await response.json()
      setOptions(data.expected_options ?? [])
    } catch {
      // The form can still show the default option if bootstrap is temporarily unavailable.
    }
  }

  useEffect(() => { void loadTrials() }, [sessionId, trialTick])
  useEffect(() => {
    if (!sessionId || state.source === 'idle') return
    const timer = window.setInterval(() => void loadTrials(), 1400)
    return () => window.clearInterval(timer)
  }, [sessionId, state.source])

  const currentElapsed = activeTrial && state.stream.last_frame_host_ms !== null
    ? Math.max(0, state.stream.last_frame_host_ms - activeTrial.start_ms)
    : 0

  async function startTrial(event: FormEvent) {
    event.preventDefault()
    if (!sessionId) return
    setBusy(true)
    try {
      const result = await api<{ summary: TrialSummary }>(`/api/sessions/${sessionId}/trials`, {
        method: 'POST',
        body: JSON.stringify({
          expected,
          material,
          thickness_mm: thickness === '' ? null : Number(thickness),
          hand,
          distance_cm: distance === '' ? null : Number(distance),
          region,
          hid_result: hidResult,
          notes,
        }),
      })
      setSummary(result.summary)
      setNotes('')
      onNotify('试验窗口已开始：现在完成标注动作，然后点击“结束本次试验”', 'info')
    } catch (error) {
      onNotify(error instanceof Error ? error.message : '创建试验失败', 'error')
    } finally { setBusy(false) }
  }

  async function stopTrial() {
    if (!activeTrial) return
    setBusy(true)
    try {
      const result = await api<{ summary: TrialSummary }>(`/api/trials/${activeTrial.id}/stop`, { method: 'POST' })
      setSummary(result.summary)
      onNotify(`试验窗口已结束：${result.summary.trials.find((t) => t.id === activeTrial.id)?.analysis.outcome_label ?? ''}`, 'info')
    } catch (error) {
      onNotify(error instanceof Error ? error.message : '结束试验失败', 'error')
    } finally { setBusy(false) }
  }

  async function patchTrial(trial: Trial, changes: Record<string, unknown>) {
    try {
      const result = await api<{ summary: TrialSummary }>(`/api/trials/${trial.id}`, { method: 'PATCH', body: JSON.stringify(changes) })
      setSummary(result.summary)
      onNotify('标注已修订并保留旧版本', 'info')
    } catch (error) {
      onNotify(error instanceof Error ? error.message : '修订失败', 'error')
    }
  }

  return (
    <div className="experiment-layout">
      {sessionId && <article className="panel"><Readout state={state} samples={samples} events={events}/><TimeSeries key={state.session_id+String(state.firmware.boot_id)} samples={timeline(samples,events)} height={170}/></article>}
      <section className="panel trial-form-panel">
        <div className="panel-heading">
          <div><span className="eyebrow">OPERATOR LABEL</span><h2>标注并开始一次试验</h2></div>
          {state.source !== 'idle' && <span className={`source-mini ${state.source}`}>{sourceLabel(state.source, state.source === 'simulator')}</span>}
        </div>
        {!sessionId ? (
          <div className="panel-empty">
            <BookOpenCheck size={30} />
            <strong>先在“实时观测”启动会话</strong>
            <span>期望动作由实验员标注；系统识别结果不会倒灌成期望。</span>
          </div>
        ) : (
          <form className="trial-form" onSubmit={(event) => void startTrial(event)}>
            <label className="field wide"><span>期望动作 <b>*</b></span>
              <select value={expected} onChange={(event) => setExpected(event.target.value)} disabled={!!activeTrial}>
                {(options.length ? options : [{ id: 'flick_lr', label: '左→右划动' }]).map((option) => <option key={option.id} value={option.id}>{option.label}</option>)}
              </select>
            </label>
            <label className="field"><span>覆盖材料</span><input value={material} onChange={(event) => setMaterial(event.target.value)} placeholder="无遮挡 / 亚克力" /></label>
            <label className="field"><span>厚度 <small>mm</small></span><input type="number" min="0" step="0.1" value={thickness} onChange={(event) => setThickness(event.target.value)} placeholder="—" /></label>
            <label className="field"><span>操作手</span><input value={hand} onChange={(event) => setHand(event.target.value)} placeholder="左手 / 右手" /></label>
            <label className="field"><span>手距 <small>cm，估计</small></span><input type="number" min="0" step="0.5" value={distance} onChange={(event) => setDistance(event.target.value)} placeholder="—" /></label>
            <label className="field"><span>感应区域</span><input value={region} onChange={(event) => setRegion(event.target.value)} placeholder="中心 / 边缘" /></label>
            <label className="field wide"><span>真实 HID／目标软件结果 <small>人工观察，策略镜像不会代填</small></span>
              <select value={hidResult} onChange={(event) => setHidResult(event.target.value)} disabled={!!activeTrial}>
                <option>未验证（仅观测固件）</option><option>目视生效</option><option>目视未生效</option><option>方向或动作错误</option><option>不适用</option>
              </select>
            </label>
            <label className="field wide"><span>备注 <small>不发送给模型；导出保留</small></span><input value={notes} onChange={(event) => setNotes(event.target.value)} placeholder="动作幅度、环境、本次假设…" disabled={!!activeTrial} /></label>
            <div className="form-actions wide">
              {activeTrial ? (
                <>
                  <div className="active-trial-live">
                    <span className="recording-dot" />
                    <div><small>正在记录“{activeTrial.expected_label ?? activeTrial.expected}”</small><strong>{fmtMs(currentElapsed)}</strong></div>
                  </div>
                  <button type="button" className="btn primary stop" onClick={() => void stopTrial()} disabled={busy}><CircleStop size={16} />结束本次试验</button>
                </>
              ) : (
                <>
                  <span className="form-hint"><Clock3 size={14} />开始后完成动作与回位，再结束窗口。</span>
                  <button type="submit" className="btn primary" disabled={busy}><Play size={15} fill="currentColor" />开始试验窗口</button>
                </>
              )}
            </div>
          </form>
        )}
      </section>

      <section className="experiment-summary-strip">
        <div className="metric-card"><small>手势检出率</small><strong>{percent(scores?.detection_rate)}</strong><span>检出 {scores?.detected??0} / 尝试 {scores?.attempts??0}</span></div>
        <div className="metric-card"><small>检出后分类正确率</small><strong>{percent(scores?.classification_rate)}</strong><span>唯一正确 {scores?.correct??0} / 检出 {scores?.detected??0}</span></div>
        <div className="metric-card accent"><small>整次成功率 · 识别层</small><strong>{percent(scores?.success_rate)}</strong><span>唯一正确 {scores?.correct??0} / 尝试 {scores?.attempts??0}</span></div>
        <div className="metric-card"><small>空闲误触发</small><strong>{scores?.false_triggers??0}<em> / {scores?.idle??0}</em></strong><span>目视生效 {scores?.hid_ok??0} / 已核实 {scores?.hid_checked??0}</span></div>
      </section>

      <section className="panel trial-list-panel">
        <div className="panel-heading">
          <div><span className="eyebrow">TRIAL LEDGER</span><h2>试验账本</h2></div>
          <div className="trial-legend"><span><i className="good" />正确</span><span><i className="bad" />错误或误触</span><span><i className="warn" />无事件或拒识</span></div>
        </div>
        <div className="definition-note">{summary.definition || '正确率只针对人工标注并完成的试验；observed_offset 是到达主机的相对偏移，不是芯片内部延迟。'}</div>
        {!summary.trials.length ? (
          <div className="panel-empty compact-empty small"><BookOpenCheck size={24} /><span>当前会话尚未标注试验。建议每种手势重复多次，并单独记录空闲窗口。</span></div>
        ) : (
          <div className="trial-table-wrap">
            <table className="trial-table">
              <thead><tr><th>#</th><th>期望动作</th><th>时间窗</th><th>原始事件观察</th><th>串口结果</th><th>有效位置</th><th>偏差</th><th>人工 HID 结果</th><th>修订</th></tr></thead>
              <tbody>
                {summary.trials.map((trial, index) => {
                  const a = trial.analysis
                  const tone = outcomeTone(a.outcome)
                  return (
                    <tr key={trial.id} className={trial.status}>
                      <td className="num">{String(index + 1).padStart(2, '0')}</td>
                      <td>
                        {editing === trial.id ? (
                          <select autoFocus value={trial.expected} onChange={(event) => { void patchTrial(trial, { expected: event.target.value }); setEditing(null) }} onBlur={() => setEditing(null)}>
                            {(options.length ? options : [{ id: trial.expected, label: trial.expected_label ?? trial.expected }]).map((option) => <option key={option.id} value={option.id}>{option.label}</option>)}
                          </select>
                        ) : (
                          <button className="cell-edit" onClick={() => setEditing(trial.id)}><strong>{trial.expected_label ?? trial.expected}</strong><Edit3 size={12} /></button>
                        )}
                        {(trial.material || trial.region) && <small>{[trial.material, trial.thickness_mm !== null ? `${trial.thickness_mm} mm` : '', trial.hand, trial.distance_cm !== null ? `${trial.distance_cm} cm` : '', trial.region].filter(Boolean).join(' · ')}</small>}
                      </td>
                      <td className="mono-cell"><span>{fmtMs(trial.start_ms)}</span><span>→ {trial.end_ms !== null ? fmtMs(trial.end_ms) : '进行中'}</span><small>宽 {trial.end_ms !== null ? fmtMs(trial.end_ms - trial.start_ms) : '—'}</small></td>
                      <td>
                        {a.events.length ? a.events.map((event, eventIndex) => <code className="observed-tag" key={eventIndex}>{String(event.observed_class)} @ +{String(event.offset_ms)} ms</code>) : <span className="muted-small">{trial.status === 'active' ? '等待结束' : '无事件'}</span>}
                      </td>
                      <td><span className={`outcome-pill ${tone}`}>{a.outcome_label}</span>{a.matching_events > 1 && <small className="dup-note">匹配 {a.matching_events} 次</small>}</td>
                      <td className="num">{a.position_valid_ratio !== null ? `${(a.position_valid_ratio * 100).toFixed(0)}%` : '—'}</td>
                      <td className="num">{a.observed_offset_ms !== null ? `+${a.observed_offset_ms} ms` : '—'}</td>
                      <td>
                        <select className="compact-select" value={trial.hid_result || '未填写'} onChange={(event) => void patchTrial(trial, { hid_result: event.target.value })} disabled={trial.status === 'active'}>
                          {!['未填写', '未验证（仅观测固件）', '目视生效', '目视未生效', '方向或动作错误', '不适用'].includes(trial.hid_result) && <option>{trial.hid_result}</option>}
                          <option>未填写</option><option>未验证（仅观测固件）</option><option>目视生效</option><option>目视未生效</option><option>方向或动作错误</option><option>不适用</option>
                        </select>
                      </td>
                      <td>
                        <span className="revision">r{trial.revision}</span>
                        {trial.status !== 'voided' && trial.status !== 'active' && <button className="icon-action" title="作废此试验并保留修订记录" onClick={() => void patchTrial(trial, { status: 'voided' })}><Trash2 size={13} /></button>}
                        {trial.status === 'voided' && <button className="icon-action" title="恢复试验" onClick={() => void patchTrial(trial, { status: 'completed' })}><RotateCcw size={13} /></button>}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
      <div className="experiment-footnote"><Check size={14} />窗口内原始事件来自实时样本；重标和作废都会增加修订号并保留旧标注。实际 HID／目标软件是否生效只来自人工字段。</div>
    </div>
  )
}

