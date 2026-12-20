import { timeline, eventTitle } from '../lib/signals'
import { useEffect, useMemo, useRef, useState } from 'react'
import {
  AlertTriangle,
  ArchiveRestore,
  ChevronLeft,
  ChevronRight,
  Download,
  FastForward,
  FileJson,
  FileSpreadsheet,
  FlaskConical,
  History,
  Pause,
  Play,
  RadioTower,
  RotateCcw,
  SkipForward,
} from 'lucide-react'
import { api, downloadExport } from '../lib/api'
import { fmtDate, fmtMs, frameOf, semanticsOf, shortHex, sourceLabel } from '../lib/format'
import type { Finding, RecordEnvelope, ReplayPayload, ScopeState, SessionSummary } from '../types'
import { TimeSeries, XYPlot } from './CanvasChart'

interface Props {
  state: ScopeState
  onNotify: (message: string, kind?: 'error' | 'info') => void
}

const SPEEDS = [0.5, 1, 2, 4]

export default function ReplayView({ state, onNotify }: Props) {
  const [sessions, setSessions] = useState<SessionSummary[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [payload, setPayload] = useState<ReplayPayload | null>(null)
  const [loading, setLoading] = useState(false)
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState(1)
  const [playhead, setPlayhead] = useState(0)
  const [showAllEvents, setShowAllEvents] = useState(false)
  const lastFrame = useRef<number>(0)

  async function loadSessions() {
    try {
      const result = await api<{ sessions: SessionSummary[] }>('/api/sessions')
      setSessions(result.sessions)
      setSelectedId((current) => current ?? result.sessions[0]?.id ?? null)
      if (result.sessions.length && !payload) void loadReplay(result.sessions[0].id)
    } catch (error) {
      onNotify(error instanceof Error ? error.message : '读取会话列表失败', 'error')
    }
  }

  useEffect(() => { void loadSessions() }, [state.session_id])

  async function loadReplay(id: string) {
    setLoading(true)
    setPlaying(false)
    try {
      const result = await api<ReplayPayload>(`/api/sessions/${id}/replay`)
      setPayload(result)
      const times = result.records.map((record) => Number(record.host_ms ?? 0)).filter(Number.isFinite)
      setPlayhead(times.length ? times[times.length - 1] : 0)
      setSelectedId(id)
    } catch (error) {
      onNotify(error instanceof Error ? error.message : '载入回放失败', 'error')
    } finally { setLoading(false) }
  }

  const range = useMemo(() => {
    const times = (payload?.records ?? []).map((record) => Number(record.host_ms ?? 0)).filter(Number.isFinite)
    return { start: times.length ? times[0] : 0, end: times.length ? times[times.length - 1] : 0 }
  }, [payload])

  useEffect(() => {
    if (!playing || !payload || range.end <= range.start) return
    let animation = 0
    lastFrame.current = performance.now()
    const step = (now: number) => {
      const delta = now - lastFrame.current
      lastFrame.current = now
      setPlayhead((previous) => {
        const next = previous + delta * speed
        if (next >= range.end) {
          setPlaying(false)
          return range.end
        }
        return next
      })
      animation = requestAnimationFrame(step)
    }
    animation = requestAnimationFrame(step)
    return () => cancelAnimationFrame(animation)
  }, [playing, speed, payload, range.start, range.end])

  const visible = useMemo(() => {
    if (!payload) return []
    if (!playing && playhead >= range.end) return payload.records
    return payload.records.filter((record) => Number(record.host_ms ?? 0) <= playhead)
  }, [payload, playhead, range.end, playing])

  const samples = useMemo(() => visible.filter((record) => record.kind === 'sample'), [visible])
  const events = useMemo(() => visible.filter((record) => record.kind === 'event'), [visible])
  const data = timeline(samples,events)
  const latest = data.at(-1) ?? null
  const latestSem = latest ? semanticsOf(latest) : null

  function togglePlayback() {
    if (!payload) return
    if (!playing && playhead >= range.end) setPlayhead(range.start)
    setPlaying((current) => !current)
  }

  function jumpEvent(direction: 1 | -1) {
    if (!payload) return
    const eventTimes = payload.records.filter((record) => record.kind === 'event').map((record) => Number(record.host_ms ?? 0))
    const next = direction > 0
      ? eventTimes.find((time) => time > playhead + 0.5)
      : [...eventTimes].reverse().find((time) => time < playhead - 0.5)
    if (next !== undefined) {
      setPlaying(false)
      setPlayhead(next)
    }
  }

  async function doExport(kind: 'jsonl' | 'csv') {
    if (!payload) return
    try {
      await downloadExport(
        `/api/sessions/${payload.session.id}/export/${kind === 'jsonl' ? 'jsonl' : 'summary.csv'}`,
        kind === 'jsonl' ? `gesture-scope-${payload.session.id}.jsonl.gz` : `gesture-scope-${payload.session.id}-summary.csv`,
      )
      onNotify(`已生成${kind === 'jsonl' ? '压缩 JSONL 原始记录' : 'CSV 摘要'}`, 'info')
    } catch (error) {
      onNotify(error instanceof Error ? error.message : '导出失败', 'error')
    }
  }

  const displayedEvents = showAllEvents ? events : events.slice(-40)

  return (
    <div className="replay-layout">
      <aside className="panel archive-sidebar">
        <div className="panel-heading">
          <div><span className="eyebrow">LOCAL ARCHIVE</span><h2>采集会话</h2></div>
          <button className="icon-action" onClick={() => void loadSessions()} title="刷新历史"><RotateCcw size={14} /></button>
        </div>
        {!sessions.length ? (
          <div className="panel-empty compact-empty small"><ArchiveRestore size={24} /><span>还没有保存的会话。完成一次模拟或串口采集后会出现在这里。</span></div>
        ) : (
          <div className="session-list">
            {sessions.map((session) => (
              <button key={session.id} className={`session-card ${selectedId === session.id ? 'active' : ''}`} onClick={() => void loadReplay(session.id)}>
                <span className={`session-source ${session.is_simulated ? 'simulator' : 'serial'}`}>{session.is_simulated ? <FlaskConical size={14} /> : <RadioTower size={14} />}</span>
                <div className="session-main">
                  <strong>{session.scenario ? session.scenario.replaceAll('_', ' ') : session.source}</strong>
                  <span>{fmtDate(session.started_at)}</span>
                  <small><code>{session.id}</code>{session.status === 'live' && <i>LIVE</i>}</small>
                </div>
                <ChevronRight size={15} />
              </button>
            ))}
          </div>
        )}
        <div className="archive-note"><History size={14} /><span>回放直接读取已保存记录，与实时观测共用解码语义；修改规则不会改写原始帧。</span></div>
      </aside>

      <div className="replay-main">
        {!payload ? (
          <div className="panel replay-empty">
            {loading ? <div className="large-spinner" /> : <ArchiveRestore size={36} />}
            <h2>{loading ? '正在解压并载入记录…' : '选择一个会话开始回放'}</h2>
            <p>可以拖动时间轴、逐事件跳转，并检查真实记录中的有效性断点与策略镜像。</p>
          </div>
        ) : (
          <>
            <section className="panel replay-toolbar">
              <div className="replay-title">
                <span className={`source-mini ${payload.session.is_simulated ? 'simulator' : 'serial'}`}>{sourceLabel(payload.session.source, payload.session.is_simulated)}</span>
                <div><strong>{payload.session.scenario ?? payload.session.port ?? payload.session.id}</strong><small>{fmtDate(payload.session.started_at)} · 固件构建 {shortHex(payload.session.build_id)}</small></div>
              </div>
              <div className="replay-actions">
                <button className="btn" onClick={() => void doExport('jsonl')}><FileJson size={15} />JSONL.gz</button>
                <button className="btn" onClick={() => void doExport('csv')}><FileSpreadsheet size={15} />摘要 CSV</button>
              </div>
            </section>

            {payload.session.is_simulated && (
              <div className="simulated-banner"><FlaskConical size={14} /><strong>模拟数据</strong><span>此会话来自确定性模拟源，不代表真实传感器表现；导出文件会保留 is_simulated=true。</span></div>
            )}

            <section className="panel transport-panel">
              <button className="transport-main" onClick={togglePlayback} aria-label={playing ? '暂停' : '播放'}>{playing ? <Pause size={19} fill="currentColor" /> : <Play size={19} fill="currentColor" />}</button>
              <button className="transport-side" onClick={() => { setPlaying(false); jumpEvent(-1) }} title="上一个事件"><ChevronLeft size={17} /></button>
              <button className="transport-side" onClick={() => { setPlaying(false); jumpEvent(1) }} title="下一个事件"><SkipForward size={16} /></button>
              <button className="transport-side" onClick={() => { setPlaying(false); setPlayhead(range.start) }} title="回到开始"><RotateCcw size={15} /></button>
              <div className="timeline-wrap">
                <input
                  type="range"
                  min={range.start}
                  max={Math.max(range.end, range.start + 1)}
                  step="1"
                  value={Math.min(Math.max(playhead, range.start), Math.max(range.end, range.start + 1))}
                  onChange={(event) => { setPlaying(false); setPlayhead(Number(event.target.value)) }}
                  aria-label="回放时间轴"
                />
                <div className="timeline-meta"><span>{fmtMs(Math.max(0, playhead - range.start))}</span><span>会话时间轴 · 总时长 {fmtMs(range.end - range.start)}</span><span>{fmtMs(range.end)}</span></div>
              </div>
              <div className="speed-controls">
                <FastForward size={14} />
                {SPEEDS.map((value) => <button key={value} className={speed === value ? 'active' : ''} onClick={() => setSpeed(value)}>{value}×</button>)}
              </div>
            </section>

            <div className="replay-grid">
              <article className="panel replay-xy">
                <div className="panel-heading"><div><span className="eyebrow">REPLAY · XY</span><h2>回放轨迹</h2></div><span className="muted-small">截至 {fmtMs(playhead)} · {samples.length} 周期样本</span></div>
                <XYPlot samples={data} />
              </article>
              <article className="panel replay-state">
                <div className="panel-heading"><div><span className="eyebrow">STATE AT PLAYHEAD</span><h2>回放时刻状态</h2></div>{latest && <span className={`mono-tag ${latestSem?.position?.valid ? 'ok' : 'bad'}`}>{latestSem?.position?.valid ? 'VALID' : 'INVALID'}</span>}</div>
                {!latest ? (
                  <div className="panel-empty compact-empty small"><Play size={22} /><span>播放头尚未到达首个周期样本</span></div>
                ) : (
                  <div className="replay-state-body">
                    <div className="replay-big-gesture"><small>raw_gesture</small><b>{latestSem?.raw_gesture?.raw ?? 0}</b><strong>{latestSem?.raw_gesture?.label ?? '—'}</strong></div>
                    <div className="replay-position">
                      <span><small>X</small><b>{latestSem?.position?.valid ? latestSem?.position?.x : '—'}</b></span>
                      <span><small>Y</small><b>{latestSem?.position?.valid ? latestSem?.position?.y : '—'}</b></span>
                      <span><small>Z</small><b>{latestSem?.position?.valid ? latestSem?.position?.z : '—'}</b></span>
                    </div>
                    <div className="replay-flags"><span>touch {latestSem?.touch?.hex ?? '—'}</span><span>seq {latest?.frame?.seq ?? '—'}</span><span>{latest?.frame?.clipping ? 'clipping' : 'no clipping'}</span><span>DSP {latest?.frame?.dsp_running ? '运行' : '停止'}</span></div>
                  </div>
                )}
              </article>
              <article className="panel replay-time">
                <div className="panel-heading"><div><span className="eyebrow">REPLAY · X / Y / Z</span><h2>回放三轴曲线</h2></div></div>
                <TimeSeries key={payload.session.id} samples={data} height={190} />
              </article>
              <article className="panel replay-events">
                <div className="panel-heading"><div><span className="eyebrow">EVENTS AT PLAYHEAD</span><h2>回放事件</h2></div><button className="text-btn" onClick={() => setShowAllEvents((value) => !value)}>{showAllEvents ? '只看最近 40 条' : `显示全部 ${events.length} 条`}</button></div>
                {!events.length ? <div className="panel-empty compact-empty small"><span>播放头前尚无事件</span></div> : (
                  <div className="event-scroll replay-event-list">
                    {[...displayedEvents].reverse().map((record, index) => {
                      const sem = semanticsOf(record)
                      const title = eventTitle(record)
                      return <div className="mini-event" key={`${record.host_ms}-${index}`}><time>{fmtMs(record.host_ms)}</time><strong>{title}</strong><code>{sem.policy?.decision ?? 'unknown'}</code></div>
                    })}
                  </div>
                )}
              </article>
            </div>

            <section className="replay-bottom">
              <div className="panel replay-findings">
                <div className="panel-heading"><div><span className="eyebrow">WHOLE SESSION</span><h2>会话规则结论</h2></div><span className="count-badge">{payload.findings.length}</span></div>
                {!payload.findings.length ? <p className="muted-small pad">整段记录未触发确定性规则；这不表示硬件验收通过。</p> : (
                  <div className="compact-finding-list">{payload.findings.map((finding: Finding) => <div key={finding.id} className={`compact-finding ${finding.severity}`}><AlertTriangle size={14} /><div><strong>{finding.title}</strong><span>{finding.summary}</span></div></div>)}</div>
                )}
              </div>
              <div className="panel replay-meta">
                <div className="panel-heading"><div><span className="eyebrow">PROVENANCE</span><h2>记录来源与完整性</h2></div></div>
                <dl className="meta-dl">
                  <div><dt>会话 ID</dt><dd><code>{payload.session.id}</code></dd></div>
                  <div><dt>记录总数</dt><dd>{payload.records.length.toLocaleString()} 条</dd></div>
                  <div><dt>损坏尾行</dt><dd>{payload.skipped_lines}</dd></div>
                  <div><dt>启动／构建</dt><dd>{String(payload.summary.boot_changes ?? 0)} 次重启 · {shortHex(payload.session.build_id)}</dd></div>
                  <div><dt>JSONL 导出</dt><dd><Download size={12} /> gzip 压缩，含原始行与有效性</dd></div>
                </dl>
              </div>
            </section>
          </>
        )}
      </div>
    </div>
  )
}

