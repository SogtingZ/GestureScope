import { FormEvent, useEffect, useRef, useState } from 'react'
import {
  AlertOctagon,
  AlertTriangle,
  Bot,
  BrainCircuit,
  CheckCircle2,
  ChevronDown,
  CircleStop,
  Eraser,
  Info,
  KeyRound,
  LockKeyhole,
  Send,
  Settings2,
  ShieldCheck,
  Sparkles,
  Wrench,
} from 'lucide-react'
import { api, downloadExport } from '../lib/api'
import { fmtDate, shortHex, sourceLabel } from '../lib/format'
import type { AIConfig, ChatMessage, Finding, RecordEnvelope, ScopeState, SessionSummary } from '../types'

interface Props {
  state: ScopeState
  events: RecordEnvelope[]
  findings: Finding[]
  onNotify: (message: string, kind?: 'error' | 'info') => void
}

const SEVERITY_LABEL: Record<string, string> = { critical: '严重', warning: '警告', info: '线索' }

function EvidenceValue({ value }: { value: unknown }) {
  if (value === null || value === undefined) return <span>—</span>
  if (typeof value === 'object') return <code>{JSON.stringify(value)}</code>
  return <code>{String(value)}</code>
}

export default function DiagnosticsView({ state, events, findings, onNotify }: Props) {
  const [sessions, setSessions] = useState<SessionSummary[]>([])
  const [sessionId, setSessionId] = useState<string>(state.session_id ?? '')
  const [sessionFindings, setSessionFindings] = useState<Finding[]>(findings)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [config, setConfig] = useState<AIConfig | null>(null)
  const [baseUrl, setBaseUrl] = useState('')
  const [model, setModel] = useState('')
  const [apiKey, setApiKey] = useState('')
  const [consent, setConsent] = useState(false)
  const [input, setInput] = useState('')
  const [sending, setSending] = useState(false)
  const [showSettings, setShowSettings] = useState(false)
  const [expanded, setExpanded] = useState<Record<string, boolean>>({})
  const abortRef = useRef<AbortController | null>(null)
  const scrollRef = useRef<HTMLDivElement | null>(null)

  async function loadSessions() {
    try {
      const result = await api<{ sessions: SessionSummary[] }>('/api/sessions')
      setSessions(result.sessions)
      if (state.session_id) setSessionId(state.session_id)
      else setSessionId((current) => current || result.sessions[0]?.id || '')
    } catch (error) {
      onNotify(error instanceof Error ? error.message : '读取会话失败', 'error')
    }
  }

  async function loadConfig() {
    try {
      const result = await api<AIConfig>('/api/ai/config')
      setConfig(result)
      setBaseUrl(result.base_url)
      setModel(result.model)
    } catch (error) {
      onNotify(error instanceof Error ? error.message : '读取模型配置失败', 'error')
    }
  }

  useEffect(() => { void loadSessions(); void loadConfig() }, [])
  useEffect(() => { if (state.session_id) setSessionId(state.session_id) }, [state.session_id])

  useEffect(() => {
    if (!sessionId) {
      setMessages([])
      return
    }
    let cancelled = false
    const live = sessionId === state.session_id
    if (live) setSessionFindings(findings)
    else {
      api<{ findings: Finding[] }>(`/api/sessions/${sessionId}/diagnoses`).then((result) => !cancelled && setSessionFindings(result.findings)).catch(() => undefined)
    }
    api<{ messages: ChatMessage[] }>(`/api/ai/messages?session_id=${encodeURIComponent(sessionId)}`)
      .then((result) => !cancelled && setMessages(result.messages))
      .catch(() => undefined)
    return () => { cancelled = true }
  }, [sessionId])
  useEffect(() => { if (sessionId === state.session_id) setSessionFindings(findings) }, [findings, sessionId, state.session_id])
  useEffect(() => { if (scrollRef.current) scrollRef.current.scrollTop = scrollRef.current.scrollHeight }, [messages, sending])

  async function saveAIConfig() {
    try {
      const result = await api<AIConfig>('/api/ai/config', {
        method: 'POST',
        body: JSON.stringify({ base_url: baseUrl, model, timeout_seconds: config?.timeout_seconds ?? 30 }),
      })
      setConfig(result)
      setShowSettings(false)
      onNotify('模型地址与名称已保存；密钥没有落盘', 'info')
    } catch (error) {
      onNotify(error instanceof Error ? error.message : '保存模型配置失败', 'error')
    }
  }

  async function sendMessage(event: FormEvent) {
    event.preventDefault()
    if (!sessionId || !input.trim() || sending) return
    if (!consent) {
      onNotify('请先勾选同意发送本次分析上下文；未同意时不会发出请求', 'error')
      return
    }
    const text = input.trim()
    const optimistic: ChatMessage = { id: `pending-${Date.now()}`, session_id: sessionId, role: 'user', content: text }
    setMessages((current) => [...current, optimistic])
    setInput('')
    setSending(true)
    const controller = new AbortController()
    abortRef.current = controller
    try {
      const result = await api<{ message: ChatMessage }>('/api/ai/chat', {
        method: 'POST',
        body: JSON.stringify({
          session_id: sessionId,
          message: text,
          consent: true,
          base_url: baseUrl || config?.base_url,
          model: model || config?.model,
          api_key: apiKey || undefined,
        }),
        signal: controller.signal,
      })
      setMessages((current) => [...current.filter((m) => m.id !== optimistic.id), result.message])
    } catch (error) {
      setMessages((current) => current.filter((m) => m.id !== optimistic.id))
      setInput(text)
      if (error instanceof DOMException && error.name === 'AbortError') onNotify('已取消本次模型请求；确定性诊断不受影响', 'info')
      else onNotify(error instanceof Error ? error.message : '模型请求失败', 'error')
    } finally {
      setSending(false)
      abortRef.current = null
    }
  }

  async function clearHistory() {
    if (!sessionId) return
    try {
      await api(`/api/ai/messages?session_id=${encodeURIComponent(sessionId)}`, { method: 'DELETE' })
      setMessages([])
      onNotify('本会话的本地对话记录已清除', 'info')
    } catch (error) {
      onNotify(error instanceof Error ? error.message : '清除失败', 'error')
    }
  }

  const chosenSession = sessions.find((item) => item.id === sessionId)
  const isLive = sessionId === state.session_id

  return (
    <div className="diagnose-layout">
      <section className="diagnose-rules">
        <div className="section-intro">
          <div><span className="eyebrow">DETERMINISTIC FIRST</span><h2>规则诊断</h2><p>实时监测最近 600 条记录。报告汇总整场试验，日志按时间列出初始化、定位变化和识别事件。两者均可离线导出。</p></div>
          <div className="rule-count"><b>{sessionFindings.length}</b><span>条发现</span></div>
        </div>

        {!sessionId ? (
          <div className="panel panel-empty"><Wrench size={30} /><strong>尚无可分析会话</strong><span>先在实时观测页启动模拟源或串口采集。</span></div>
        ) : !sessionFindings.length ? (
          <div className="panel all-clear">
            <CheckCircle2 size={28} />
            <div><h3>当前证据未触发诊断规则</h3><p>这表示没有观察到内置规则覆盖的异常组合，不表示传感器精度、准确率或全部 HID 动作已经达标。继续用标注试验积累对照数据。</p></div>
          </div>
        ) : (
          <div className="finding-cards">
            {sessionFindings.map((finding) => {
              const open = expanded[finding.id] ?? true
              const Icon = finding.severity === 'critical' ? AlertOctagon : finding.severity === 'warning' ? AlertTriangle : Info
              return (
                <article className={`finding-card ${finding.severity}`} key={finding.id}>
                  <button className="finding-head" onClick={() => setExpanded((current) => ({ ...current, [finding.id]: !open }))}>
                    <span className="finding-icon"><Icon size={19} /></span>
                    <div><span className="finding-kicker">{SEVERITY_LABEL[finding.severity] ?? finding.severity} · {finding.id} · 置信度 {finding.confidence}</span><h3>{finding.title}</h3></div>
                    <ChevronDown size={17} className={open ? 'rotated' : ''} />
                  </button>
                  {open && (
                    <div className="finding-body">
                      <p>{finding.summary}</p>
                      <div className="evidence-grid">
                        {finding.evidence.map((evidence, index) => (
                          <div className="evidence-item" key={index}>
                            {"kind" in evidence && <span>{String(evidence.kind)}</span>}
                            {"label" in evidence && <strong>{String(evidence.label)}</strong>}
                            {"value" in evidence && <EvidenceValue value={evidence.value} />}
                            {"seq" in evidence && <small>seq {String(evidence.seq)}</small>}
                            {"host_ms" in evidence && <small>host {Number(evidence.host_ms).toFixed(0)} ms</small>}
                          </div>
                        ))}
                      </div>
                      <div className="next-steps"><span>建议的区分实验</span><ol>{finding.next_steps.map((step) => <li key={step}>{step}</li>)}</ol></div>
                    </div>
                  )}
                </article>
              )
            })}
          </div>
        )}
        <div className="rule-foot"><ShieldCheck size={14} /><span>规则版本 {sessionFindings[0]?.rule_version ?? '1.0'} · 这些发现不会修改固件、串口或实验记录。</span></div>
      </section>

      <section className="panel assistant-panel">
        <div className="assistant-head">
          <div className="assistant-avatar"><Bot size={21} /><span /></div>
          <div><span className="eyebrow">OPTIONAL AGENT</span><h2>证据助手</h2></div>
          <button className="icon-action" onClick={() => setShowSettings((value) => !value)} title="模型设置"><Settings2 size={16} /></button>
          <button className="icon-action" onClick={() => void clearHistory()} title="清除本会话对话"><Eraser size={16} /></button>
        </div>

        {showSettings && (
          <div className="assistant-config">
            <div className="config-note"><Settings2 size={14} /><span>兼容 OpenAI Chat Completions；可填写本机模型（如 localhost）或云端服务。</span></div>
            <label><span>服务地址 Base URL</span><input value={baseUrl} onChange={(event) => setBaseUrl(event.target.value)} placeholder="http://127.0.0.1:11434/v1" /></label>
            <label><span>模型名称</span><input value={model} onChange={(event) => setModel(event.target.value)} placeholder="本机模型名或云端模型名" /></label>
            <div className="config-inline">
              <label><span><KeyRound size={12} />临时 API 密钥 <small>仅内存，不保存</small></span><input type="password" autoComplete="off" value={apiKey} onChange={(event) => setApiKey(event.target.value)} placeholder={config?.env_key_present ? '已由环境变量提供' : '本机 localhost 服务可留空'} /></label>
              <button className="btn primary" onClick={() => void saveAIConfig()}>保存地址与模型</button>
            </div>
          </div>
        )}

        <div className="assistant-scope">
          <label><span>分析会话</span><select value={sessionId} onChange={(event) => setSessionId(event.target.value)}>
            {!sessions.length && <option value="">暂无会话</option>}
            {sessions.map((session) => <option key={session.id} value={session.id}>{fmtDate(session.started_at)} · {session.scenario ?? session.port ?? session.source} · {sourceLabel(session.source, session.is_simulated)}</option>)}
          </select></label>
          {chosenSession?.is_simulated && <span className="sim-chat-flag"><Sparkles size={12} />模拟会话</span>}
          {isLive && chosenSession && <span className="live-chat-flag"><i />当前实时</span>}
        </div>

        {sessionId && <div className="report-tools">
          <button className="btn" onClick={()=>setInput('请基于当前统计撰写实验报告，分手势总结正确率、漏识与重复，列出证据和复测计划。')}>助手写报告</button>
          <button className="btn" onClick={()=>setInput('请从串口、初始化、感应硬件、固件识别和动作策略依次排查，引用最近事件与相邻采样点，给出对照实验。')}>定位故障</button>
          {['report.md','log.md'].map(file=><button key={file} className="text-btn" onClick={()=>void downloadExport('/api/sessions/'+sessionId+'/export/'+file,sessionId+'-'+file).catch(e=>onNotify(String(e),'error'))}>{file==='report.md'?'导出报告':'导出日志'}</button>)}
        </div>}
        <div className="chat-scroll" ref={scrollRef}>
          {!messages.length && (
            <div className="chat-empty">
              <div className="prompt-glyph"><BrainCircuit size={28} /></div>
              <h3>让回答从数据开始</h3>
              <p>这里发送问题和会话摘要，不自动读取源码。需要模型看代码时，去「设备与固件」单独确认发送当前文件。</p>
              <div className="suggestion-list">
                {['为什么一直显示位置无效？请区分可能原因。', '查看当前规则，下一次应先验证什么？', '原始码 1 和没有手势有什么区别？'].map((suggestion) => <button key={suggestion} onClick={() => setInput(suggestion)}>{suggestion}</button>)}
              </div>
            </div>
          )}
          {messages.map((message) => (
            <div className={`chat-message ${message.role}`} key={message.id}>
              <div className="message-label">{message.role === 'assistant' ? <><Bot size={13} />证据助手</> : '实验员'}</div>
              <div className="message-bubble">{message.content}</div>
              {message.evidence && (
                <div className="message-evidence">
                  {message.evidence.tools_called?.length ? <span><Wrench size={11} />调用工具：{message.evidence.tools_called.join(' · ')}</span> : <span><ShieldCheck size={11} />未额外调用工具</span>}
                  {message.evidence.rule_ids?.length ? <span>规则：{message.evidence.rule_ids.join(' · ')}</span> : null}
                </div>
              )}
            </div>
          ))}
          {sending && <div className="chat-thinking"><span /><span /><span /><p>正在读取证据并组织回答…</p></div>}
        </div>

        <form className="chat-composer" onSubmit={(event) => void sendMessage(event)}>
          <div className="consent-line">
            <label><input type="checkbox" checked={consent} onChange={(event) => setConsent(event.target.checked)} /><span>我同意将选定会话的分析上下文发送至 <code>{baseUrl || '所配置的服务'}</code></span></label>
          </div>
          <div className="composer-row">
            <textarea value={input} onChange={(event) => setInput(event.target.value)} placeholder={config?.model ? '询问坐标、有效性、事件或下一次实验…' : '先在设置中填写服务地址与模型名称'} rows={2} onKeyDown={(event) => { if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); void sendMessage(event as unknown as FormEvent) } }} />
            {sending ? <button type="button" className="send-btn stop" onClick={() => abortRef.current?.abort()}><CircleStop size={18} /></button> : <button type="submit" className="send-btn" disabled={!input.trim() || !sessionId}><Send size={18} /></button>}
          </div>
          <div className="composer-foot"><span><LockKeyhole size={12} />对话仅存本机，可随时清除</span><span>模型无 Shell、写串口或烧录权限</span></div>
        </form>
      </section>
    </div>
  )
}

