import { MonitorButton } from './components/Monitor'
import { labels, live } from './lib/signals'
import { useEffect, useRef, useState } from 'react'
import {
  Activity, BookOpen,
  BookOpenCheck,
  Bot,
  ChevronRight,
  CircleDot,
  Clock3,
  Cpu,
  FlaskConical,
  History,
  RadioTower,
  ShieldCheck,
  TriangleAlert,
} from 'lucide-react'
import { api, bootstrap, wsUrl } from './lib/api'
import { fmtMs, sourceLabel } from './lib/format'
import type { AIConfig, BuildState, Finding, RecordEnvelope, Scenario, ScopeState, Snapshot, TabId } from './types'
import DemoView from './components/DemoView'
import LiveView from './components/LiveView'
import ExperimentView from './components/ExperimentView'
import ReplayView from './components/ReplayView'
import DiagnosticsView from './components/DiagnosticsView'
import FirmwareView from './components/FirmwareView'

const IDLE_STATE: ScopeState = {
  source: 'idle',
  session_id: null,
  scenario: null,
  windows_port: { port: null, status: 'not_selected', detail: '尚未选择端口', open_age_ms: 0 },
  link: { status: 'idle', protocol: null, valid_frames: 0, total_bytes: 0, errors: {}, open_age_ms: 0, last_valid_host_ms: null, last_error: null },
  firmware: { phase: 'waiting', build_id: null, firmware_version: null, board: null, sketch: null, driver: null, boot_id: null, config: {}, capabilities: [], init_steps: {}, failed_steps: [] },
  stream: { records: 0, samples: 0, events: 0, heartbeats: 0, stats: 0, arrival_rate_hz: null, median_arrival_interval_ms: null, sequence_gaps: 0, boot_changes: 0, last_sample_host_ms: null, last_frame_host_ms: null, latest_stats: {} },
  position: { status: 'no_samples', samples: 0, valid: 0, invalid: 0, valid_ratio: null, last_valid: null },
}

const TABS: Array<{ id: TabId; label: string; sub: string; icon: typeof Activity }> = [
  { id: 'live', label: '实时观测', sub: 'Live scope', icon: Activity },
  { id: 'demo', label: '互动演示', sub: 'Demo studio', icon: CircleDot },
  { id: 'experiments', label: '实验记录', sub: 'Trials', icon: BookOpenCheck },
  { id: 'replay', label: '离线回放', sub: 'Archive', icon: History },
  { id: 'diagnose', label: '诊断与助手', sub: 'Evidence', icon: Bot },
  { id: 'firmware', label: '设备与固件', sub: 'Build & link', icon: Cpu },
]

function toneFor(ok: boolean, warn = false) {
  return ok ? 'ok' : warn ? 'warn' : 'idle'
}

function StatusChain({ state }: { state: ScopeState }) {
  const portOk = state.windows_port.status === 'open'
  const portWarn = ['busy', 'error', 'absent', 'opening'].includes(state.windows_port.status)
  const linkOk = live(state)
  const linkWarn = !linkOk && state.source !== 'idle' || state.link.status === 'corrupt' || state.link.status === 'protocol_mismatch' || state.link.status === 'unrecognized_text'
  const sensorOk = ['running', 'running_no_position', 'waiting_for_data'].includes(state.firmware.phase)
  const hasFailure = state.firmware.phase === 'init_failed'
  const posOk = state.position.status === 'valid'
  const posWarn = state.position.status === 'invalid' || state.position.status === 'intermittent'
  const items = [
    { label: '端口', value: state.source === 'simulator' ? '模拟通道' : state.source === 'idle' ? '未选择' : [state.windows_port.port,labels[state.windows_port.status]].join(' '), tone: state.source === 'idle' ? 'idle' : toneFor(portOk, portWarn) },
    { label: '链路', value: labels[state.link.status] ?? state.link.status, tone: linkOk ? 'ok' : toneFor(false, linkWarn) },
    { label: '传感器', value: ['stalled','port_unavailable'].includes(state.link.status) ? '状态未知' : labels[state.firmware.phase] ?? state.firmware.phase, tone: hasFailure ? 'bad' : sensorOk && linkOk ? 'ok' : 'idle' },
    { label: '位置', value: state.position.status === 'no_samples' ? '无样本' : state.position.status === 'valid' ? '有效' : state.position.status === 'invalid' ? '标志未置位' : '间歇', tone: posOk ? 'ok' : toneFor(false, posWarn) },
  ]
  return (
    <div className="status-chain">
      {items.map((item, index) => (
        <div className="chain-part" key={item.label}>
          <div className={`chain-node ${item.tone}`}><i /><div><small>{item.label}</small><strong>{item.value}</strong></div></div>
          {index < items.length - 1 && <ChevronRight size={13} className="chain-arrow" />}
        </div>
      ))}
    </div>
  )
}

export default function App() {
  const [visited,setVisited] = useState(false)
  const [tab, setTab] = useState<TabId>('live')
  const [ready, setReady] = useState(false)
  const [wsConnected, setWsConnected] = useState(false)
  const [state, setState] = useState<ScopeState>(IDLE_STATE)
  const [samples, setSamples] = useState<RecordEnvelope[]>([])
  const [events, setEvents] = useState<RecordEnvelope[]>([])
  const [findings, setFindings] = useState<Finding[]>([])
  const [firmwareBuild, setFirmwareBuild] = useState<BuildState | null>(null)
  const [scenarios, setScenarios] = useState<Scenario[]>([])
  const [toast, setToast] = useState<{ message: string; kind: 'error' | 'info' } | null>(null)
  const [trialTick, setTrialTick] = useState(0)
  const toastTimer = useRef<number | null>(null)

  function notify(message: string, kind: 'error' | 'info' = 'info') {
    setToast({ message, kind })
    if (toastTimer.current) window.clearTimeout(toastTimer.current)
    toastTimer.current = window.setTimeout(() => setToast(null), kind === 'error' ? 6500 : 4000)
  }

  useEffect(() => {
    let socket: WebSocket | null = null
    let stopped = false
    let session: string | null = null
    let retryTimer: number | null = null

    async function connect() {
      try {
        await bootstrap()
        if (stopped) return
        setReady(true)
        socket = new WebSocket(wsUrl())
        socket.onopen = () => setWsConnected(true)
        socket.onmessage = (message) => {
          const payload = JSON.parse(message.data)
          if (payload.type === 'snapshot') {
            const snapshot = payload as Snapshot
            session = snapshot.state.session_id
            setState(snapshot.state)
            setSamples(snapshot.samples ?? [])
            setEvents(snapshot.events ?? [])
            setFindings(snapshot.findings ?? [])
            setFirmwareBuild(snapshot.firmware)
            setScenarios(snapshot.scenarios ?? [])
          } else if (payload.type === 'state') {
            if (session !== payload.state.session_id) {
              session = payload.state.session_id
              setSamples([]); setEvents([]); setFindings([])
            }
            setState(payload.state)
          } else if (payload.type === 'frame') {
            const record = payload.record as RecordEnvelope
            if (record.kind === 'sample') {
              setSamples((previous) => [...previous.slice(-1799), record])
            } else if (record.kind === 'event') {
              setEvents((previous) => [...previous.slice(-399), record])
              setTrialTick((value) => value + 1)
            }
          } else if (payload.type === 'findings') {
            setFindings(payload.findings ?? [])
          } else if (payload.type === 'firmware') {
            setFirmwareBuild(payload.state)
          } else if (payload.type === 'firmware_log') {
            setFirmwareBuild(payload.state)
          } else if (payload.type === 'session_ended' || payload.type === 'boot_changed') {
            setSamples([])
            setEvents([])
            setFindings([])
          } else if (payload.type === 'trial') {
            setTrialTick((value) => value + 1)
          }
        }
        socket.onclose = () => {
          setWsConnected(false)
          setState(prev => ({...prev, windows_port:{...prev.windows_port,status:'error',detail:'后台连接已断开'},link:{...prev.link,status:'stalled'},position:{...prev.position,status:'no_samples'}}))
          if (!stopped) retryTimer = window.setTimeout(() => void connect(), 1200)
        }
        socket.onerror = () => setWsConnected(false)
      } catch {
        if (!stopped) retryTimer = window.setTimeout(() => void connect(), 1800)
      }
    }
    void connect()
    return () => {
      stopped = true
      if (retryTimer) window.clearTimeout(retryTimer)
      socket?.close()
    }
  }, [])

  const activeTab = TABS.find((item) => item.id === tab)!

  if (!ready) {
    return (
      <div className="boot-screen">
        <div className="boot-mark"><CircleDot size={30} /><span /></div>
        <h1>Gesture Scope</h1>
        <p>正在建立本地观测会话…</p>
      </div>
    )
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <svg width="39" height="39" viewBox="0 0 40 40" aria-hidden="true">
            <defs><linearGradient id="spectrum" x2="100%" y2="70%"><stop stopColor="#63ffeb"/><stop offset=".52" stopColor="#83afff"/><stop offset="1" stopColor="#dca3ff"/></linearGradient></defs>
            {[0,1,2,3,4].map(i=><path key={i} d="M3 21 C12 2 23 41 37 17" transform={'translate(0 '+(i*3-6)+')'} fill="none" stroke="url(#spectrum)" strokeWidth="2" strokeLinecap="round"/>)}
          </svg>
          <div><strong>Gesture Scope</strong><span>MGC3130</span></div>
        </div>
        <nav className="nav-list" aria-label="主导航">
          
          {TABS.map((item) => {
            const Icon = item.icon
            return (
              <button key={item.id} className={`nav-item ${tab === item.id ? 'active' : ''}`} onClick={() => {if(item.id==='firmware')setVisited(true);setTab(item.id)}}>
                <Icon size={18} strokeWidth={1.8} />
                <span><strong>{item.label}</strong></span>
                
              </button>
            )
          })}
        </nav>
        <div className="sidebar-bottom"><a className="help" href="/guide.pdf" target="_blank" rel="noopener"><BookOpen size={17}/>组员使用指南</a>
          <a className="help" href="/workbench.html" target="_blank" rel="noopener"><RadioTower size={17}/>零依赖多芯片工作台</a>
          <div className={`ws-state ${wsConnected ? 'online' : ''}`}><i /><span>{wsConnected ? '本地后台在线' : '正在重连后台'}</span></div>
          <span className="version">v0.3.8 · 本地存储</span>
        </div>
      </aside>

      <div className="main-column">
        <header className="topbar">
          <div className="page-title">

            <h1>{activeTab.label}</h1>
          </div>
          <StatusChain state={state} />
          <div className="topbar-meta">

            {state.source !== 'idle' && (
              <div className={`source-badge ${state.source}`}>
                {state.source === 'simulator' ? <FlaskConical size={14} /> : <RadioTower size={14} />}
                <span>{sourceLabel(state.source, state.source === 'simulator')}</span>

              </div>
            )}
            <div className="top-stat"><Clock3 size={14} /><span><small>会话时间</small><b>{state.stream.last_frame_host_ms !== null ? fmtMs(state.stream.last_frame_host_ms) : '—'}</b></span></div>
            <MonitorButton state={state} samples={samples} events={events}/>
          </div>
        </header>

        <main className="content">
          {tab === 'demo' && <DemoView state={state} samples={samples} events={events} />}
          {tab === 'live' && <LiveView state={state} samples={samples} events={events} findings={findings} scenarios={scenarios} onNotify={notify} />}
          {tab === 'experiments' && <ExperimentView state={state} samples={samples} events={events} trialTick={trialTick} onNotify={notify} />}
          {tab === 'replay' && <ReplayView state={state} onNotify={notify} />}
          {tab === 'diagnose' && <DiagnosticsView state={state} events={events} findings={findings} onNotify={notify} />}
          {visited && <div hidden={tab !== 'firmware'}><FirmwareView state={state} build={firmwareBuild} onNotify={notify} /></div>}
        </main>
      </div>

      {toast && (
        <div className={`toast ${toast.kind}`}>
          {toast.kind === 'error' ? <TriangleAlert size={17} /> : <ShieldCheck size={17} />}
          <span>{toast.message}</span>
          <button aria-label="关闭提示" onClick={() => setToast(null)}>×</button>
        </div>
      )}
    </div>
  )
}

