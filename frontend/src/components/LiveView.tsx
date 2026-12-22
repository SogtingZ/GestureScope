import { Field } from './Field'
import { ArrowLeft,ArrowRight,ArrowUp,ArrowDown,RotateCw,RotateCcw,Hand,Fingerprint,Scan,MousePointerClick,ChevronsLeft,ChevronsRight,AudioLines,MousePointer2,Box } from 'lucide-react'
import { Health } from './Monitor'
import { eventId, outputNote, eventTitle, timeline, progress, live } from '../lib/signals'
import { useEffect, useMemo, useState } from 'react'
import {
  AlertTriangle,
  Cable,
  ChevronDown,
  CircleStop,
  Cpu,
  FlaskConical,
  Play,
  Radio,
  RefreshCw,
  Usb,
} from 'lucide-react'
import { api, downloadExport } from '../lib/api'
import { fmtMs, frameOf, semanticsOf, shortHex } from '../lib/format'
import type { Finding, RecordEnvelope, Scenario, ScopeState } from '../types'
import { TimeSeries, XYPlot } from './CanvasChart'

interface Props {
  state: ScopeState
  samples: RecordEnvelope[]
  events: RecordEnvelope[]
  findings: Finding[]
  scenarios: Scenario[]
  onNotify: (message: string, kind?: 'error' | 'info') => void
}

interface PortInfo {
  port: string
  description: string
  manufacturer: string
  product: string
  hwid: string
  vid: string | null
  pid: string | null
}

function RawPanel({ latest, latestEvent }: { latest: RecordEnvelope | null; latestEvent: RecordEnvelope | null }) {
  const frame = latest ? frameOf(latest) : null
  const sem = latest ? semanticsOf(latest) : null
  const evSem = latestEvent ? semanticsOf(latestEvent) : null
  if (!latest || !frame || !sem) {
    return (
      <article className="panel raw-panel">
        <div className="panel-heading">
          <div><span className="eyebrow">RAW FRAME</span><h2>当前原始帧</h2></div>
        </div>
        <div className="panel-empty compact-empty">
          <Cpu size={26} />
          <strong>尚无传感器样本</strong>
          <span>启动模拟源或连接观测固件；零值不会被预先填入。</span>
        </div>
      </article>
    )
  }
  const pos = sem.position ?? { valid: false, x: null, y: null, z: null, label: '位置无效（不绘制原点）' }
  const raw = sem.raw_gesture
  const activeTouch = sem.touch?.active ?? []
  const policy = evSem?.policy
  return (
    <article className="panel raw-panel">
      <div className="panel-heading">
        <div><span className="eyebrow">RAW FRAME</span><h2>当前原始帧</h2></div>
        <span className={`mono-tag ${pos.valid ? 'ok' : 'bad'}`}>{pos.valid ? 'POSITION VALID' : 'POSITION INVALID'}</span>
      </div>
      <div className="raw-scroll">
        <div className="raw-hero">
          <div>
            <span className="micro-label">raw_gesture</span>
            <div className="raw-code-line"><b>{raw?.raw ?? 0}</b><strong>{raw?.label ?? '无手势'}</strong></div>
          </div>
          <div className="raw-position">
            {pos.valid && pos.x !== null && pos.y !== null && pos.z !== null ? (
              <div className="xyz-inline">
                <span><i>X</i>{pos.x}</span><span><i>Y</i>{pos.y}</span><span><i>Z</i>{pos.z}</span>
              </div>
            ) : (
              <span className="invalid-block">XYZ 无效<br /><small>图谱断线，不画原点</small></span>
            )}
          </div>
        </div>
        {!pos.valid && frame.library_xyz && (
          <div className="zero-fill-note">
            <span>库调用返回（零填充）</span>
            <code>X {frame.library_xyz[0]} · Y {frame.library_xyz[1]} · Z {frame.library_xyz[2]}</code>
          </div>
        )}
        <div className="raw-section">
          <div className="section-line"><span>触摸位图</span><code>{sem.touch?.hex ?? '0x00000000'}</code></div>
          {activeTouch.length ? (
            <div className="chip-row">
              {activeTouch.map((bit) => <span className="bit-chip" key={bit.id}>{bit.family} · {bit.electrode}<small>b{bit.bit}</small></span>)}
            </div>
          ) : <span className="muted-small">当前无触摸位</span>}
        </div>
        <div className="raw-section">
          <div className="section-line"><span>系统状态</span><code>0x{Number(frame.system_info ?? 0).toString(16).toUpperCase().padStart(2, '0')}</code></div>
          <div className="flag-grid">
            <span className={frame.dsp_running ? 'flag on' : 'flag off'}>DSP {frame.dsp_running ? '运行' : '停止'}</span>
            <span className={frame.clipping ? 'flag off' : 'flag'}>clipping {frame.clipping ? '是' : '否'}</span>
            <span className="flag">AirWheel {frame.airwheel_valid ? `有效 ${frame.airwheel_raw}` : '无效'}</span>
            <span className="flag">output mask {frame.output_mask}</span>
          </div>
        </div>
        {policy && (
          <div className="policy-box">
            <div className="section-line"><span>最近事件的输出策略</span><span className="mirror-tag">{policy.mirror_only ? '纯观测' : '键鼠模式'}</span></div>
            <strong>{policy.decision_label}</strong>
            <div className="policy-detail">
              <span>策略动作：{policy.action.code ? policy.action.label : '无'}</span>
              <code>{policy.reason || policy.decision}</code>
            </div>
            <small>{policy.mirror_only ? '纯观测，未发送 HID。' : '已启用 HID，目标软件响应请人工确认。'}</small>
          </div>
        )}
        <details className="raw-bytes">
          <summary><span>原始帧 · seq {frame.seq ?? '—'} / msg {frame.frame_seq ?? '—'}</span><ChevronDown size={14} /></summary>
          <code>{frame.raw_hex ?? '固件未提供原始字节'}</code>
          <div className="byte-meta">
            <span>boot {shortHex(frame.boot_id, 14)}</span>
            <span>host {fmtMs(latest.host_ms)}</span>
            <span>device {fmtMs(frame.t_ms)}</span>
          </div>
        </details>
      </div>
    </article>
  )
}

function GestureBadge({latest, event, state}:{latest:RecordEnvelope|null;event:RecordEnvelope|null;state:ScopeState}) {
  const policy = event ? semanticsOf(event).policy : null
  const id=event ? eventId(event) ?? semanticsOf(event).raw_gesture?.id : ''
  const note=event ? outputNote(event) : ''
  const raw=event?.frame?.gesture_code
  const icons: Record<string,typeof ArrowRight> = {
    flick_lr:ArrowRight,flick_rl:ArrowLeft,flick_du:ArrowUp,flick_ud:ArrowDown,circle_cw:RotateCw,circle_ccw:RotateCcw,
    double_tap:MousePointerClick,tap:MousePointerClick,touch:Fingerprint,approach:Hand,hover:Scan,
    multi_lr:ChevronsRight,multi_rl:ChevronsLeft,blocked:AlertTriangle,garbage:AlertTriangle
  }
  const Icon = icons[id??''] ?? AudioLines
  const f=latest?.frame
  const status=!live(state)?'等待连接':f?.tap_pending && (latest?.host_ms??0)>(event?.host_ms??0)?'等待第二击':progress(latest??undefined)?'正在识别':f?.pointer_active?'指针跟随中':'监听中'
  const reason:Record<string,string>={ppt_timed_recovery:'芯片拒识 · 电极时序和 X 位移一致',ppt_timing:'东西电极时序与芯片一致',ppt_short:'芯片与短轨迹一致',ppt_preview:'芯片手势',sd_loop:'电极轨迹画圈',sd_tap:'下压回撤',sd_double:'连续两次下压',ppt_confirmed:'方向和轨迹一致',ppt_chip:'芯片方向 · 无有效轨迹',ppt_path:'独立轨迹翻页',ppt_path_recovery:'芯片拒识 · 轨迹补判',ppt_sd_recovery:'芯片拒识 · 电极补判',ppt_sd:'电极方向确认',electrode_confirmed:'电极方向确认',electrode_path:'电极独立候选',missing_path:'轨迹不足，未执行',mode_filter:'当前模式已过滤',recovering:'等待信号恢复',chip:'芯片手势',chip_double:'芯片双击',two_taps:'同电极两次轻击',tap_confirmed:'单击窗口结束',demo:'模拟序列',opposite_path:'方向与轨迹冲突',touch_priority:'触摸优先',pointer_active:'跟随中，暂停翻页',clipping:'信号削顶',dsp_off:'DSP 未运行',path_fallback:'轨迹补判',electrode_overlap:'多电极重叠',action_spacing:'冷却期内',stable_xyz:'三轴稳定',position_dwell:'持续有效定位',no_click_on_contact:'仅接触',late_double:'迟到的双击',garbage_model:'芯片拒识'}
  return <article className="panel result-panel">
    <div className="panel-heading"><h2>手势识别</h2><span className={'listen'+(live(state)?' on':'')}>{status}</span></div>
    <div className="result-core" key={event?.host_ms??0}>
      <div className="medallion"><Icon size={49} strokeWidth={1.75}/></div>
      <strong>{event ? eventTitle(event) : '等待手势'}</strong>
      <span>{event?.frame?.clipping?'削顶 · ':''}{event ? '最近一次 · '+fmtMs(event.host_ms)+' · '+(note?'raw '+(raw??'—')+(raw===1?' · 芯片拒识':raw && raw>=2 && raw<=7?' · 芯片候选':' · 原始事件'):(reason[policy?.reason??'']??policy?.decision_label??'事件')) : '识别后将在这里显示结果'}</span>
    </div>
    <div className="result-action"><span><MousePointer2 size={17}/>{note?'输出状态':policy?.decision==='state'?'状态变化':policy?.mirror_only===false?'键鼠模式':'动作预览'}</span>
    <b style={note?{color:'#ffca7a'}:undefined}>{note || (policy?.action.code?policy.action.label:policy?.decision_label??'—')}</b></div>
  </article>
}

function EventFeed({ events }: { events: RecordEnvelope[] }) {
  const recent = events.slice(-30).reverse()
  return (
    <article className="panel events-panel">
      <div className="panel-heading">
        <div><span className="eyebrow">EVENT STREAM</span><h2>事件序列</h2></div>
        <span className="count-badge">{events.length} 条</span>
      </div>
      {!recent.length ? (
        <div className="panel-empty compact-empty small">
          <Radio size={22} /><span>尚未观察到非零事件或触摸位变化</span>
        </div>
      ) : (
        <div className="event-scroll">
          {recent.map((record, index) => {
            const frame = frameOf(record)!
            const sem = semanticsOf(record)
            const decision = sem.policy?.decision ?? 'unknown'
            const tone = decision === 'recognized' ? 'accepted' : decision === 'same_state' || decision === 'cooldown_blocked' ? 'blocked' : ['ignored_garbage','quality_blocked','conflict'].includes(decision) ? 'rejected' : 'neutral'
            return (
              <div className="event-row" key={`${record.host_ms}-${frame.seq}-${index}`}>
                <span className={`event-rail ${tone}`} />
                <div className="event-main">
                  <strong>{eventTitle(record)}</strong>
                  <span className="event-meta">raw {frame.gesture_code ?? 0} · touch {sem.touch?.hex ?? '—'} · seq {frame.seq ?? '—'}</span>
                </div>
                <div className="event-side">
                  <span className={`decision-pill ${tone}`}>{outputNote(record) || (sem.policy?.action.code?sem.policy.action.label:sem.policy?.decision_label??'未知')}</span>
                  <small>{fmtMs(record.host_ms)}</small>
                </div>
              </div>
            )
          })}
        </div>
      )}
    </article>
  )
}

export default function LiveView({ state, samples, events, findings, scenarios, onNotify }: Props) {
  const [mode,setMode]=useState(state.source==='serial'?'usb':'sim')
  const [smooth,setSmooth]=useState(false)
  const [spatial,setSpatial]=useState(true)
  const [scenario, setScenario] = useState('healthy')
  const [ports, setPorts] = useState<PortInfo[]>([])
  const [port, setPort] = useState('')
  const [portsLoading, setPortsLoading] = useState(false)
  const [busy, setBusy] = useState(false)
  const data = useMemo(()=>timeline(samples,events),[samples,events])
  const latest = live(state) ? data.at(-1) ?? null : null
  const latestEvent = events[events.length - 1] ?? null
  const activeFindings = useMemo(() => findings.filter((f) => f.severity === 'critical' || f.severity === 'warning').slice(0, 3), [findings])
  useEffect(()=>{if(state.source!=='idle')setMode(state.source==='serial'?'usb':'sim')},[state.source])
  const selectedScenario = scenarios.find((item) => item.id === scenario)

  async function refreshPorts() {
    setPortsLoading(true)
    try {
      const result = await api<{ ports: PortInfo[] }>('/api/ports')
      setPorts(result.ports)
      setPort(old=>old || result.ports[0]?.port || '')
    } catch (error) {
      onNotify(error instanceof Error ? error.message : '读取端口失败', 'error')
    } finally {
      setPortsLoading(false)
    }
  }

  useEffect(() => {
    void refreshPorts()
    const timer = setInterval(() => void refreshPorts(), 4000)
    return () => clearInterval(timer)
  }, [])

  async function startSim() {
    setBusy(true)
    try {
      await api('/api/simulator/start', { method: 'POST', body: JSON.stringify({ scenario, seed: 3130 }) })
      onNotify('已开始模拟，本次会话只预览动作', 'info')
    } catch (error) {
      onNotify(error instanceof Error ? error.message : '启动模拟源失败', 'error')
    } finally { setBusy(false) }
  }

  async function connect() {
    if (!port) {
      onNotify('没有可连接的串口，请先插入板卡并刷新列表', 'error')
      return
    }
    setBusy(true)
    try {
      const response = await api<{state:ScopeState}>('/api/serial/connect', { method: 'POST', body: JSON.stringify({ port, baud: 115200 }) })
      onNotify(response.state.windows_port.detail, ['open','opening'].includes(response.state.windows_port.status)?'info':'error')
    } catch (error) {
      onNotify(error instanceof Error ? error.message : '连接串口失败', 'error')
    } finally { setBusy(false) }
  }

  async function disconnect() {
    setBusy(true)
    try {
      await api('/api/disconnect', { method: 'POST' })
      onNotify('当前采集会话已结束并保存', 'info')
    } catch (error) {
      onNotify(error instanceof Error ? error.message : '结束会话失败', 'error')
    } finally { setBusy(false) }
  }

  const recent=samples.slice(-100)
  const field=recent.filter(r=>Number(r.frame?.output_mask)&16).length
  const clipped=recent.filter(r=>r.frame?.clipping).length
  const valid=recent.filter(r=>r.frame?.position_valid).length
  const stats=state.stream.latest_stats
  const direction=events.slice(-30).reverse().find(e=>Number(e.frame?.gesture_code)>=2 && Number(e.frame?.gesture_code)<=7)
  const failed=state.firmware.failed_steps.at(-1)
  const chipEvents=events.filter(e=>Number(e.frame?.gesture_code)>=1 && Number(e.frame?.gesture_code)<=7)
  const garbage=chipEvents.filter(e=>e.frame?.gesture_code===1).length
  const paired=chipEvents.filter(e=>e.frame?.position_valid && e.frame.xyz).length
  const guesses=chipEvents.filter(e=>e.frame?.policy?.decision==='path_candidate').length
  const problem=failed || (recent.length>0 && !valid) || !!recent.at(-1)?.frame?.clipping
  const xyz=latest?.frame?.position_valid ? latest.frame.xyz : null
  const filtered=latest?.frame?.filtered_xyz
  const useFiltered=smooth && filtered!==undefined
  const plotRows=useMemo(()=>useFiltered?data.map(row=>{
    const f=row.frame
    if(!f)return row
    const point=f.filtered_xyz??null
    return {...row,frame:{...f,xyz:point,position_valid:!!point && !!f.position_valid}}
  }):data,[data,useFiltered])
  const railCount=recent.filter(r=>r.frame?.position_valid&&r.frame.xyz?.some(x=>x<=128||x>=65407)).length
  const sdRows=recent.filter(r=>Array.isArray(r.frame?.sd) && r.frame.sd.length===5)
  const cicRows=recent.filter(r=>Array.isArray(r.frame?.cic) && r.frame.cic.length===5)
  const signalRows=sdRows.length?sdRows:cicRows
  const fieldName=sdRows.length?'sd':'cic'
  const signals=signalRows.at(-1)?.frame?.[fieldName] as number[]|undefined
  const signalRange=Math.max(1,...signalRows.flatMap(r=>(r.frame?.[fieldName] as number[]).map(Math.abs)))
  const modeLabel=state.firmware.config.position_only?'仅位置（手势关闭）':state.firmware.config.demo?'互动演示 · '+state.firmware.config.demo:state.firmware.config.mode===1?'PPT 控制':state.firmware.config.mode===2?'鼠标控制':'联合观测'
  const outputCount=events.filter(e=>e.frame?.policy?.mirror_only===false&&Number(e.frame?.policy?.action_code)>0).length
  const near=latestEvent && !latestEvent.frame?.position_valid ? data.slice().reverse().find(r=>{
    const ms=Number(latestEvent.frame?.t_ms)-Number(r.frame?.t_ms)
    return r.frame?.boot_id===latestEvent.frame?.boot_id && r.frame?.position_valid && r.frame.xyz && ms>=0 && ms<=250
  }) : null
  return (
    <div className="view-stack live-view">
      <div className="panel source-bar">
        <div className="switcher">
          <button aria-pressed={mode==='sim'} onClick={()=>setMode('sim')}><FlaskConical size={15}/>模拟数据</button>
          <button aria-pressed={mode==='usb'} onClick={()=>setMode('usb')}><Usb size={15}/>真实串口</button>
        </div>
        {mode==='sim' ? <div className="source-group">
          <div className="select-wrap">
            <select value={scenario} onChange={e=>setScenario(e.target.value)} aria-label="模拟场景">
              {scenarios.map(item => <option key={item.id} value={item.id}>{item.label}</option>)}
            </select><ChevronDown size={15}/>
          </div>
          <button className="btn primary" onClick={()=>void startSim()} disabled={busy || !scenarios.length}><Play size={14} fill="currentColor"/>启动模拟</button>
          <span className="scenario-hint">{selectedScenario?.description}</span>
        </div> : <div className="source-group">
          <div className="select-wrap port-select">
            <select value={port} onChange={e=>setPort(e.target.value)} aria-label="Windows 串口">
              {!ports.length && !port && <option value="">未发现 COM 端口</option>}
              {port && !ports.some(p=>p.port===port) && <option value={port}>{port} · 已移除</option>}
              {ports.map(item=><option key={item.port} value={item.port}>{item.port} · {item.description || '串口'}</option>)}
            </select><ChevronDown size={15}/>
          </div>
          <button className="btn icon-btn" title="刷新端口" onClick={()=>void refreshPorts()}><RefreshCw size={15} className={portsLoading?'spin':''}/></button>
          <button className="btn primary" onClick={()=>void connect()} disabled={busy || !ports.some(p=>p.port===port)}><Cable size={15}/>连接</button>
          <span className="scenario-hint">115200 8N1 · 请先关闭 IDE 串口监视器</span>
        </div>}
        {state.source!=='idle' && <button className="btn ghost danger-hover end-session" onClick={()=>void disconnect()} disabled={busy}><CircleStop size={15}/>结束会话</button>}
      </div>
      {state.source==='serial' && <div className={'serial-banner status-'+state.windows_port.status}>
        <span className="pulse-dot"/><strong>{state.windows_port.port}</strong>{state.windows_port.detail}</div>}
      {state.source!=='idle' && (problem||state.source==='serial'||state.scenario==='clipping_demo') && <div className="panel probe-card">
        <div><strong>{failed?'初始化失败 · '+failed.step:recent.length?'定位检查 · 最近 '+recent.length+' 帧':'等待传感器数据'}</strong>
        <span>含 XYZ 字段 {field}　有效 {valid}　削顶 {clipped}　探测请求 / 失败 {String(state.stream.latest_stats.probes??'—')} / {String(state.stream.latest_stats.probe_errors??'—')}</span>
        {chipEvents.length>0 && <p>最近 {chipEvents.length} 条原始码 1–7　同帧 XYZ {paired}　芯片拒识 {garbage}（{(100*garbage/chipEvents.length).toFixed(1)}%）　轨迹补判候选 {guesses}</p>}
        <p>板上模式 {modeLabel} · 本窗口 HID 动作请求 {outputCount} · 坐标接近边界 {railCount} / {recent.length}</p>
        {stats.clipped_frames!=null && <p>本次开机累计　匹配 {String(stats.matched_frames)} 帧　有效定位 {String(stats.valid_frames)} 帧　削顶 {String(stats.clipped_frames)} 帧</p>}
        {near && latestEvent && <p>上次事件无同帧定位 · 事件前 {Number(latestEvent.frame?.t_ms)-Number(near.frame?.t_ms)} ms 的实测 XYZ　{near.frame?.xyz?.join(' / ')}（历史点）</p>}
        {direction && problem && <p>最近划动或画圈原始码　{direction.frame?.gesture_code} · {semanticsOf(direction).raw_gesture?.label} · {fmtMs(direction.host_ms)}　{outputNote(direction)}</p>}
        {problem&&<p>{failed?failed.message:!field?'数据包不含 XYZ 字段。核对板上固件版本和输出掩码 bit 4。':clipped?'出现削顶。移开手和金属物，保持空场复位。静置 10 秒，观察削顶帧数是否继续增加，再从远处慢慢靠近。':'已收到位置字段，但芯片未标记有效。手离开后复位，等初始化完成，再无遮挡从边缘缓慢移入。'}</p>}
        </div>
        <button className="btn" disabled={!state.session_id} onClick={()=>downloadExport('/api/sessions/'+state.session_id+'/export/jsonl','GestureScope-'+state.session_id+'.jsonl.gz').catch(e=>onNotify(String(e),'error'))}>保存诊断数据</button>
      </div>}
      {activeFindings.length>0 && <div className="finding-strip">
        {activeFindings.map(f=><div className={'inline-finding '+f.severity} key={f.id}><AlertTriangle size={15}/><div><strong>{f.title}</strong><span>{f.summary}</span></div></div>)}
      </div>}
      <div className="live-grid">
        <article className="panel xy-panel">
          <div className="panel-heading"><div className="track-title"><h2>实时轨迹</h2><span>{state.stream.arrival_rate_hz!=null ? state.stream.arrival_rate_hz.toFixed(1)+' Hz' : '等待采样'}</span>{live(state)&&<small>有效位置 {state.position.valid} / {state.position.samples}</small>}</div>
            <div className="switcher compact">
              <button aria-pressed={spatial} onClick={()=>setSpatial(true)}><Box size={14}/>空间</button>
              <button aria-pressed={!spatial} onClick={()=>setSpatial(false)}>XY 平面</button>
            </div>
          </div>
          {spatial ? <Field rows={plotRows} active={live(state)}/> : <XYPlot samples={plotRows}/>}
          {latest?.frame?.filtered_xyz!==undefined && <p className="muted-small" style={{padding:'0 16px'}}><button aria-pressed={smooth} onClick={()=>setSmooth(!smooth)}>{smooth?'切换原始':'切换平滑'}</button>　{smooth?'平滑轨迹 · 原始 XYZ '+(xyz?.join(' / ')??'—'):'原始轨迹 · 平滑 XYZ '+(filtered?.join(' / ')??'—')} {xyz?.slice(0,2).some(v=>v<=128||v>=65407)?' · 坐标触边，注意定位质量':''}</p>}
          <div className="coordinates">
            {['X','Y','Z'].map((k,i)=><div key={k}><span>{k}</span><strong>{(useFiltered?filtered:xyz)?.[i]??'—'}</strong></div>)}
          </div>
        </article>
        <GestureBadge latest={latest} event={latestEvent} state={state}/>
        <article className="panel time-panel">
          <div className="panel-heading"><h2>三轴采样与识别片段</h2>
          <span className="muted-small">{latest&&!xyz?'位置无效，不绘制原点':'原始计数 · 最近 '+data.length+' 点'}</span></div>
          <TimeSeries key={state.session_id+String(state.firmware.boot_id)} samples={data} height={184}/>
        </article>
        <EventFeed events={events}/>
      </div>
      {state.source!=='idle' && <article className="panel" style={{padding:'16px'}}>
        <div className="panel-heading"><h2>五路电极信号</h2><small>{sdRows.length?'SD 信号变化':cicRows.length?'CIC 原始信号':'等待支持原始数据的固件'}</small></div>
        <p className="muted-small">南 S · 西 W · 北 N · 东 E · 中 C。每路独立记录，曲线采用统一幅值刻度。仅用于分析，不等同于 XYZ。</p>
        {cicRows.length>0 && <p>CIC 最新（S/W/N/E/C） {cicRows.at(-1)?.frame?.cic?.map(v=>v.toFixed(0)).join(' / ')} · 仅原始计数，非校准位置</p>}
        <div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(140px,1fr))',gap:12}}>
          {['南 S','西 W','北 N','东 E','中 C'].map((name,i)=><div key={name} style={{padding:10,border:'1px solid var(--line)',borderRadius:10}}>
            <strong>{name}</strong> <span style={{float:'right',color:'#59daca'}}>{signals?.[i]?.toFixed(1)??'—'}</span>
            <svg viewBox="0 0 150 50" width="100%" aria-label={name+'采样曲线'}>
              <line x1="0" y1="25" x2="150" y2="25" stroke="#58617b" strokeDasharray="3 3"/>
              <polyline fill="none" stroke="#59daca" strokeWidth="1.8" points={signalRows.map((r,j)=>[j*150/Math.max(1,signalRows.length-1),25-23*(r.frame?.[fieldName] as number[])[i]/signalRange].join(',')).join(' ')}/>
            </svg>
          </div>)}
        </div>
      </article>}
      {state.source!=='idle' && <Health state={state}/>}
      <RawPanel latest={latest} latestEvent={latestEvent}/>
    </div>
  )
}
