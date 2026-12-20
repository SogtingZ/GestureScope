import { useState } from 'react'
import { createPortal } from 'react-dom'
import { PictureInPicture2 } from 'lucide-react'
import { eventTitle, outputNote, live, progress, labels, timeline } from '../lib/signals'
import { fmtMs, EXPECTED_NAMES } from '../lib/format'
import { TimeSeries } from './CanvasChart'
import type { ScopeState, RecordEnvelope } from '../types'

type Props = {state:ScopeState; samples:RecordEnvelope[]; events:RecordEnvelope[]}
export function Readout({state,samples,events}:Props) {
  const sample = samples.at(-1), event = events.at(-1)
  const recent = timeline(samples.slice(-20),events.slice(-1)).at(-1)
  const hint = samples.slice(-50).reverse().find(r=>r.trajectory)?.trajectory
  const showHint = live(state) && hint && (state.stream.last_frame_host_ms ?? 0)-hint.end_ms<1800
  const f = recent?.frame
  const xyz = live(state) && f?.position_valid ? f.xyz : null
  const age = Math.max(0,(state.stream.last_frame_host_ms ?? 0) - (event?.host_ms ?? 0) + (state.stream.frame_age_ms ?? 0))
  return <div className="scope-readout">
    <div>{['X','Y','Z'].map((k,i)=><span key={k}>{k} <b>{xyz?.[i] ?? '—'}</b></span>)}</div>
    <div><strong>{!live(state) ? labels[state.link.status] : f?.tap_pending && (event?.host_ms??-1)<(recent?.host_ms??0) ? '等待第二击' : progress(recent) ? '正在识别' : event ? '上次 · '+eventTitle(event) : '等待芯片手势'}</strong>
    {event && outputNote(event) && <small style={{color:'#ffca7a'}}>{outputNote(event)}</small>}
    {showHint && <small style={{color:'#c1abff'}}>软件候选 · {EXPECTED_NAMES[hint.class]} #{hint.start_seq}–{hint.end_seq}</small>}
    {event && <small>{fmtMs(age)} 前 · {event.frame?.position_valid ? event.frame.xyz?.join(' / ') : '该帧无定位'}</small>}</div>
  </div>
}

export function MonitorButton(props:Props) {
  const [popup, setPopup] = useState<Window|null>(null)
  const [error, setError] = useState('')
  async function open() {
    if (popup && !popup.closed) {popup.close(); setPopup(null);return}
    const pip = (window as Window & {documentPictureInPicture?:{requestWindow:(options:object)=>Promise<Window>}}).documentPictureInPicture
    try {
      const child = pip ? await pip.requestWindow({width:435,height:286}) : window.open('','GestureScopeMini','popup,width=435,height=286')
      if (!child) throw Error()
      const doc = child.document
      doc.title = 'Gesture Scope · 实时监测'
      document.querySelectorAll('link[rel=stylesheet],style').forEach(node=>doc.head.appendChild(node.cloneNode(true)))
      doc.body.className = 'mini-body'
      child.addEventListener('pagehide',()=>setPopup(null),{once:true})
      setPopup(child)
      setError(pip ? '' : '普通小窗 · 不保证置顶')
    } catch {setError('无法打开，请允许弹窗或使用桌面 Chrome / Edge')}
  }
  const {state, samples,events} = props
  return <><button className="btn accent-outline" onClick={open}><PictureInPicture2 size={16}/>{popup ? '关闭浮窗':'监测浮窗'}</button>
    {error && <small>{error}</small>}
    {popup && createPortal(<section className="mini-scope">
      <header><b>{state.source==='simulator'?'模拟数据':state.windows_port.port ?? '未连接'}</b>
      <strong style={{color:live(state)?'#55d6c2':'#ffb86b'}}>{labels[state.link.status]} · {labels[state.firmware.phase] ?? state.firmware.phase}</strong></header>
      <Readout {...props}/><TimeSeries samples={timeline(samples,events)} height={175} compact/>
    </section>,popup.document.body)}
  </>
}

export function Health({state:s}:{state:ScopeState}) {
  const steps = Object.values(s.firmware.init_steps)
  const stats = s.stream.latest_stats
  return <details className="panel health"><summary>初始化记录 · {steps.length} 步
    <span>{s.firmware.firmware_version || '版本未知'} · {s.source==='simulator'?'模拟':s.firmware.config.position_only?'位置对照':s.firmware.config.profile === 'keyboard_mouse' ? (s.firmware.config.mode===1?'PPT 控制':s.firmware.config.mode===2?'鼠标控制':'键鼠已开启') : s.firmware.config.profile === 'diagnostic_no_hid' ? '纯观测' : '模式未知'}</span>
    <span>心跳距今 {fmtMs(s.stream.heartbeat_age_ms)}　采样距今 {fmtMs(s.stream.sample_age_ms)}</span>
    <span>匹配 {String(stats.matched_frames ?? '—')}　未匹配 {String(stats.unmatched_frames ?? '—')}　I²C 失败 {String(stats.i2c_read_failures ?? '—')}</span></summary>
    {!steps.length && <p>未收到启动步骤。若已连接，可按一次 RESET 重新捕获，USB 重新枚举后可能需要重连。</p>}
    {steps.map(f=><p key={f.step}><b>{labels[f.step!] ?? f.step} · {labels[f.status!] ?? f.status}</b>　{f.message}　{f.attempt ? '尝试 '+f.attempt : ''}</p>)}
    <p>收到 {s.link.total_bytes} B　重启 {s.stream.boot_changes} 次　缺样 {s.stream.sequence_gaps}　短读 {String(stats.short_reads ?? '—')}　{ s.link.last_error?.message }</p>
  </details>
}
