import SketchEditor from './SketchEditor'
import { useEffect, useRef, useState } from 'react'
import {
  AlertTriangle,
  ArrowRight,
  Binary,
  Cable,
  Check,
  CheckCircle2,
  CircleDot,
  CircleStop,
  ClipboardCheck,
  Code2,
  Cpu,
  FileCode2,
  FolderOpen,
  Hammer,
  Info,
  LoaderCircle,
  RefreshCw,
  Rocket,
  ShieldAlert,
  TerminalSquare,
  Usb,
} from 'lucide-react'
import { api } from '../lib/api'
import { fmtDate, shortHex, sourceLabel } from '../lib/format'
import type { BuildState, FirmwareStatus, ScopeState } from '../types'

interface Props {
  state: ScopeState
  build: BuildState | null
  onNotify: (message: string, kind?: 'error' | 'info') => void
}

interface PortInfo { port: string; description: string }

const PHASE_LABELS: Record<string, string> = {
  idle: '尚未构建',
  queued: '已排队',
  compiling: '正在编译',
  compile_failed: '编译失败',
  compiled: '编译成功',
  uploading: '正在上传',
  upload_failed: '上传失败',
  cancelled: '已取消',
  upload_reported_waiting_device: 'CLI 报告成功 · 等待运行证据',
  verified: '新固件已验证运行',
  build_mismatch: '启动构建不符',
  error: '调用失败',
}

const SOURCE_LABELS: Record<string, string> = {
  generated_current: '生成头与磁盘快照一致',
  generated_stale: '磁盘已变化，生成头过期',
  missing_generated_header: '尚未生成构建头',
  invalid_path: '草图路径无效',
}

const GENERATED_STEPS = ['queued', 'compiling', 'compiled', 'uploading', 'upload_reported_waiting_device', 'verified']

export default function FirmwareView({ state, build, onNotify }: Props) {
  const [status, setStatus] = useState<FirmwareStatus | null>(null)
  const [ports, setPorts] = useState<PortInfo[]>([])
  const [dirty,setDirty] = useState(false)
  const [sketchPath, setSketchPath] = useState('')
  const [cliPath, setCliPath] = useState('arduino-cli')
  const [fqbn, setFqbn] = useState('')
  const [boardOptions, setBoardOptions] = useState('')
  const [port, setPort] = useState('')
  const [busy, setBusy] = useState(false)
  const logRef = useRef<HTMLDivElement | null>(null)

  async function refreshSource() {
    try {setStatus(await api<FirmwareStatus>('/api/firmware/status'))}
    catch {onNotify('刷新源码状态失败','error')}
  }

  async function loadStatus(showError = false) {
    try {
      const [firmware, portResult] = await Promise.all([
        api<FirmwareStatus>('/api/firmware/status'),
        api<{ ports: PortInfo[] }>('/api/ports'),
      ])
      setStatus(firmware)
      setSketchPath(firmware.sketch_path)
      setCliPath(firmware.cli_config.cli_path || 'arduino-cli')
      setFqbn(firmware.cli_config.fqbn || '')
      setBoardOptions(firmware.cli_config.board_options || '')
      setPort(state.source==='serial'&&state.windows_port.port || firmware.cli_config.port || (portResult.ports.length===1?portResult.ports[0].port:''))
      setPorts(portResult.ports)
    } catch (error) {
      if (showError) onNotify(error instanceof Error ? error.message : '读取固件状态失败', 'error')
    }
  }

  useEffect(() => { void loadStatus(true) }, [])
  useEffect(() => { void refreshSource() }, [state.firmware.build_id, state.firmware.boot_id])
  useEffect(() => { if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight }, [build?.logs?.length])

  async function selectSketch() {
    setBusy(true)
    try {
      await api('/api/firmware/sketch', { method: 'POST', body: JSON.stringify({ path: sketchPath }) })
      await loadStatus(true)
      onNotify('已链接草图目录；当前哈希只代表磁盘文件，不能证明 IDE 已烧录它', 'info')
    } catch (error) {
      onNotify(error instanceof Error ? error.message : '链接草图失败', 'error')
    } finally { setBusy(false) }
  }

  async function prepareHeader() {
    setBusy(true)
    try {
      await api('/api/firmware/prepare', { method: 'POST' })
      await loadStatus(true)
      onNotify('已按下当前磁盘快照生成 build_info.h；使用独立 Arduino IDE 时请重新编译上传', 'info')
    } catch (error) {
      onNotify(error instanceof Error ? error.message : '生成构建头失败', 'error')
    } finally { setBusy(false) }
  }

  async function preset(id:string){
    setBusy(true)
    try{
      const result=await api<{board:string}>('/api/firmware/preset/'+id,{method:'POST'})
      await loadStatus(true)
      setFqbn(result.board);setBoardOptions('')
      onNotify(id==='project'?'已链接项目原稿':'已创建独立草图，可直接编译。原文件未改动。','info')
    }catch(e){onNotify(String(e),'error')}finally{setBusy(false)}
  }

  async function startBuild(action: 'compile' | 'upload') {
    if (action === 'upload') {
      const confirmed = window.confirm('将上传 '+sketchPath+' 到 '+port+'。若当前正采集该串口，将先结束并保存会话。上传会重启 Nano ESP32 并替换板上的程序。请确认目标串口、FQBN 和键鼠开关。启用 HID 后可能触发翻页、滚动与点击。继续上传？')
      if (!confirmed) return
    }
    setBusy(true)
    try {
      if(action==='upload' && state.source==='serial' && state.windows_port.port===port)await api('/api/disconnect',{method:'POST'})
      await api('/api/firmware/build', {
        method: 'POST',
        body: JSON.stringify({ action, cli_path: cliPath, fqbn, board_options: boardOptions, port, sketch_path: sketchPath }),
      })
      onNotify(action === 'compile' ? '编译任务已提交，日志将实时显示' : '上传任务已提交；CLI 返回成功不等于运行已验证', 'info')
      await loadStatus()
    } catch (error) {
      onNotify(error instanceof Error ? error.message : '无法提交固件任务', 'error')
    } finally { setBusy(false) }
  }

  async function cancelBuild() {
    try {
      await api('/api/firmware/cancel', { method: 'POST' })
      onNotify('已请求取消固件任务', 'info')
    } catch (error) {
      onNotify(error instanceof Error ? error.message : '取消失败', 'error')
    }
  }

  const currentBuild = build ?? status?.build
  const activeBuild = currentBuild && ['queued', 'compiling', 'uploading'].includes(currentBuild.phase)
  const source = status?.source
  const match = state.source === 'simulator' ? 'unknown' : status?.source_vs_device ?? 'unknown'
  const matchText = state.source === 'simulator' ? '模拟通道，无需比对板卡版本' : match === 'match' ? '磁盘快照与自报构建一致' : match === 'mismatch' ? '快照与运行构建不一致' : '尚无可比较的运行构建'
  const matchTone = match === 'match' ? 'good' : match === 'mismatch' ? 'bad' : 'neutral'
  const buildStep = currentBuild?.phase ?? 'idle'
  const firstError = (buildStep.endsWith('failed') || buildStep === 'error') &&
    (currentBuild?.logs?.find(line => /error:|failed|fatal error|not installed|not found|permission denied|access is denied|no dfu|无法|错误|失败/i.test(line)) || currentBuild?.message)
  const phaseIndex = buildStep === 'verified' ? 4 : buildStep === 'upload_reported_waiting_device' ? 3 : buildStep === 'uploading' ? 2 : ['queued', 'compiling', 'compiled'].includes(buildStep) ? 1 : -1

  return (
    <div className="firmware-layout">
      <section className="panel launch">
        <h2>快速烧录 · Nano ESP32</h2>
        <p>① 纯观测同时采集 XYZ 和手势。仅位置与持续定位用于对照。校准联合和 PPT 在启动时临时匹配 AFE，烧录前移开手和金属物，保持空场。选择模式创建新副本，原草图和旧副本都保留。已修改当前草图时，直接从第 ② 步开始。</p>
        <div>{[['calibrate','校准联合 · 推荐'],['observe','纯观测 · 原配置'],['position','仅位置 · 对照'],['continuous','持续定位 · 对照'],['ppt','PPT · 校准后四向翻页'],['mouse','鼠标 · 跟随与点击'],['project','回到项目原稿']].map(([id,label])=><button key={id} disabled={busy||dirty||!!activeBuild} className="btn" onClick={()=>void preset(id)}>{label}</button>)}</div>
        <p>当前目录　<code>{status?.sketch_path || '读取中'}</code></p>
        <p>② 确认端口，手离开感应区，关闭 IDE 串口监视器。PPT 和鼠标副本烧录后会实际操作电脑。</p>
        <div><select aria-label="快速烧录端口" value={ports.some(p=>p.port===port)?port:''} onChange={e=>setPort(e.target.value)}>
          <option value="">请选择端口</option>{ports.map(p=><option key={p.port} value={p.port}>{p.port} · {p.description}</option>)}</select>
          <button className="btn" onClick={()=>api<{ports:PortInfo[]}>('/api/ports').then(r=>setPorts(r.ports)).catch(e=>onNotify(String(e),'error'))}>刷新端口</button>
          <button className="btn" disabled={!status||dirty||busy||!!activeBuild||sketchPath!==status.sketch_path} onClick={()=>void startBuild('compile')}>检查编译</button>
          <button className="btn primary" disabled={!status||dirty||busy||!!activeBuild||sketchPath!==status.sketch_path||!ports.some(p=>p.port===port)} onClick={()=>void startBuild('upload')}>编译并烧录…</button>
        </div>
        <p>③ {currentBuild?.message || '等待操作'}　上传后返回「实时观测」刷新串口并重新连接。找不到 CLI 时可在下方填写路径。</p>
        {firstError && <div role="alert"><strong>日志中首条错误线索</strong><pre>{firstError}</pre>
          <p>{/platform|not installed|fqbn/i.test(firstError) ? '打开 Arduino IDE 开发板管理器，安装 Arduino ESP32 Boards，再检查编译。' : buildStep === 'upload_failed' ? '请关闭串口监视器，检查数据线并刷新端口，再试一次。' : '请下载日志，保留这一行和前后的详细信息。'}</p></div>}
        {currentBuild?.logs?.length ? <details open={buildStep.endsWith('failed')}><summary>编译与上传日志 · 点击查看</summary><pre>{currentBuild.logs.join('\n')}</pre><button className="btn" onClick={()=>{
          const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([currentBuild.logs.join('\n')],{type:'text/plain'}));a.download='GestureScope-build.txt';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)
        }}>下载日志</button></details>:null}
      </section>
      <section className="panel identity-panel">
        <div className="panel-heading">
          <div><span className="eyebrow">THREE RECORDS · DO NOT MERGE</span><h2>源码、构建与板卡自报</h2></div>
          <button className="btn icon-btn" onClick={() => void loadStatus(true)} title="刷新源码与端口"><RefreshCw size={15} /></button>
        </div>
        <div className="identity-ledger">
          <div className="identity-card linked">
            <div className="identity-top"><span className="identity-icon"><FolderOpen size={17} /></span><span>01 · 链接的磁盘快照</span></div>
            <strong>{shortHex(source?.build_id, 16)}</strong>
            <code>{shortHex(source?.manifest_sha256, 22)}</code>
            <small>{source?.file_count ?? source?.files?.length ?? 0} 个构建文件 · 重算 SHA-256</small>
            <p>只代表本工具此刻读到的文件。IDE 未保存的编辑缓冲区不可见。</p>
          </div>
          <ArrowRight size={18} className="ledger-arrow" />
          <div className={`identity-card generated ${source?.generated_status ?? ''}`}>
            <div className="identity-top"><span className="identity-icon"><FileCode2 size={17} /></span><span>02 · 生成头中的构建</span></div>
            <strong>{shortHex(source?.generated_build_id, 16)}</strong>
            <code>build_info.h</code>
            <small>{SOURCE_LABELS[source?.generated_status ?? ''] ?? source?.generated_status ?? '读取中'}</small>
            <p>独立 IDE 编译前由脚本生成；本工具上传时在临时快照中自动生成。</p>
          </div>
          <ArrowRight size={18} className="ledger-arrow" />
          <div className={`identity-card reported ${match}`}>
            <div className="identity-top"><span className="identity-icon"><Cpu size={17} /></span><span>03 · 板卡实际自报</span></div>
            <strong>{shortHex(status?.device_reported_build_id, 16)}</strong>
            <code>{state.firmware.boot_id ? `boot ${shortHex(state.firmware.boot_id, 14)}` : '尚无 hello / heartbeat'}</code>
            <small>{sourceLabel(state.source, state.source === 'simulator')} · {state.firmware.phase}</small>
            <p>来自正在发送遥测的设备。模拟源的构建不会验证真实上传。</p>
          </div>
        </div>
        <div className={`identity-verdict ${matchTone}`}>
          {match === 'match' ? <CheckCircle2 size={17} /> : <AlertTriangle size={17} />}
          <div><strong>{matchText}</strong><span>{match === 'mismatch' ? '板卡可能仍在运行旧固件，或链接的不是提交编译的源码；当前不能称为已同步。' : match === 'match' ? '仅说明规范化源码清单与设备自报一致，不代表独立 IDE 的当前选择或写入进度。' : '连接真实观测固件并收到握手后，才有板卡侧构建可比较。'}</span></div>
        </div>
        <div className="link-sketch-row">
          <label><span>链接草图目录 <small>选择 IDE 已保存的草图文件夹</small></span><input value={sketchPath} onChange={(event) => setSketchPath(event.target.value)} /></label>
          <button className="btn" onClick={() => void selectSketch()} disabled={busy || dirty}><FolderOpen size={15} />链接并重算</button>
          <button className="btn accent-outline" onClick={() => void prepareHeader()} disabled={busy || dirty || !!source?.error}><Binary size={15} />生成 build_info.h</button>
        </div>
        {source?.error && <div className="inline-error"><AlertTriangle size={14} />{source.error}</div>}
      </section>

      {status && !!source?.files?.length && <SketchEditor key={status.sketch_path} status={status} dirty={dirty} setDirty={setDirty} refresh={refreshSource}/>}
      <div className="firmware-columns">
        <section className="panel observed-panel">
          <div className="panel-heading">
            <div><span className="eyebrow">OBSERVED TELEMETRY</span><h2>设备当前自报</h2></div>
            <span className={`mono-tag ${state.link.status==='streaming' ? 'ok' : ''}`}>{state.link.status==='streaming' ? 'MGC1 STREAM' : 'NO STREAM'}</span>
          </div>
          <dl className="observed-dl">
            <div><dt>当前会话</dt><dd><code>{state.session_id ?? '—'}</code></dd></div>
            <div><dt>来源</dt><dd>{sourceLabel(state.source, state.source === 'simulator')} {state.scenario ? `· ${state.scenario}` : ''}</dd></div>
            <div><dt>端口</dt><dd>{state.windows_port.port ?? '—'} <small>{state.windows_port.detail}</small></dd></div>
            <div><dt>协议</dt><dd><code>{state.link.protocol ?? '—'}</code></dd></div>
            <div><dt>板卡字样</dt><dd>{state.firmware.board ?? '—'}</dd></div>
            <div><dt>固件版本</dt><dd>{state.firmware.firmware_version ?? '—'}</dd></div>
            <div><dt>驱动副本</dt><dd>{state.firmware.driver ?? '—'}</dd></div>
            <div><dt>启动标识</dt><dd><code>{shortHex(state.firmware.boot_id, 22)}</code></dd></div>
          </dl>
          <div className="init-steps">
            <span className="micro-label">INITIALIZATION EVIDENCE</span>
            {!Object.keys(state.firmware.init_steps).length ? <span className="muted-small">尚无初始化步骤</span> : Object.values(state.firmware.init_steps).map((step) => (
              <div className={`init-step ${step.status}`} key={step.step}><i /><span>{step.step}</span><code>{step.status} {step.attempt ? `· try ${step.attempt}` : ''}</code></div>
            ))}
          </div>
          <div className="observed-limits"><Info size={14} /><span>{status?.limits ?? '读取外部 IDE 接口限制…'}</span></div>
        </section>

        <section className="panel build-panel">
          <div className="panel-heading">
            <div><span className="eyebrow">ARDUINO CLI · EXPLICIT ACTION</span><h2>由本工具编译／上传</h2></div>
          </div>
          <div className="cli-form">
            <label><span>arduino-cli 可执行文件</span><input value={cliPath} onChange={(event) => setCliPath(event.target.value)} placeholder="arduino-cli 或完整 .exe 路径" /></label>
            <label><span>FQBN <b>*</b> <small>必须由你的板卡包确认</small></span><input value={fqbn} onChange={(event) => setFqbn(event.target.value)} placeholder="例如 arduino:esp32:nano_nora（请核实）" /></label>
            <label><span>板卡选项 <small>原样传给 --board-options，可留空</small></span><input value={boardOptions} onChange={(event) => setBoardOptions(event.target.value)} placeholder="按已安装核心的要求填写" /></label>
            <label><span>上传端口</span><div className="input-with-select"><input value={port} onChange={(event) => setPort(event.target.value)} placeholder="COMx" /><select value={ports.some((p) => p.port === port) ? port : ''} onChange={(event) => setPort(event.target.value)}><option value="">从系统端口填入</option>{ports.map((item) => <option key={item.port} value={item.port}>{item.port} · {item.description}</option>)}</select></div></label>
          </div>
          <div className="build-actions">
            <button className="btn" onClick={() => void startBuild('compile')} disabled={busy || dirty || sketchPath !== status?.sketch_path || !!activeBuild || !fqbn}><Hammer size={15} />仅编译</button>
            <button className="btn primary" onClick={() => void startBuild('upload')} disabled={busy || dirty || sketchPath !== status?.sketch_path || !!activeBuild || !fqbn || !port}><Rocket size={15} />编译并上传…</button>
            {activeBuild && <button className="btn danger" onClick={() => void cancelBuild()}><CircleStop size={15} />取消任务</button>}
            <span className="build-note">不会自动安装工具链；点击上传前会再次确认。</span>
          </div>
          <div className="build-status-card">
            <div className={`build-status-icon ${buildStep}`}>{activeBuild ? <LoaderCircle size={20} className="spin" /> : buildStep === 'verified' ? <Check size={20} /> : <CircleDot size={20} />}</div>
            <div><span className="micro-label">CURRENT BUILD STATE</span><strong>{PHASE_LABELS[buildStep] ?? buildStep}</strong><p>{currentBuild?.message ?? '尚未由本工具发起构建或上传。'}</p></div>
            {currentBuild?.build_id && <div className="build-id-box"><small>BUILD ID</small><code>{currentBuild.build_id}</code>{currentBuild.finished_at && <small>{fmtDate(currentBuild.finished_at)}</small>}</div>}
          </div>
          <div className="phase-track">
            {['queued', 'compiling', 'uploading', 'upload_reported_waiting_device', 'verified'].map((phase, index) => {
              const reached = phaseIndex >= index
              return <div key={phase} className={`phase-node ${reached ? 'reached' : ''}`}><i>{reached ? <Check size={10} /> : index + 1}</i><span>{phase === 'upload_reported_waiting_device' ? 'CLI 成功' : phase === 'verified' ? '新启动握手' : phase === 'queued' ? '已提交' : phase === 'compiling' ? '编译阶段' : PHASE_LABELS[phase]}</span></div>
            })}
          </div>
          <div className="log-head"><TerminalSquare size={14} /><span>CLI 原始输出</span><small>{currentBuild?.logs?.length ?? 0} 行{currentBuild?.log_truncated ? ' · 仅保留最近 500 行' : ''}</small></div>
          <div className="cli-log" ref={logRef}>
            {!currentBuild?.logs?.length ? <span className="log-placeholder">等待本工具发起任务。独立 Arduino IDE 的日志不在可读取范围内。</span> : currentBuild.logs.map((line, index) => <div key={index}>{line}</div>)}
          </div>
        </section>
      </div>

      <section className="panel boundary-panel">
        <div className="boundary-title"><ShieldAlert size={18} /><div><strong>能同步到什么程度</strong><span>这是外部 Arduino IDE 模式与本工具模式的真实边界。</span></div></div>
        <div className="boundary-grid">
          <div className="boundary-col external"><h3><ClipboardCheck size={15} />独立 Arduino IDE 模式</h3><ul><li><Check size={13} />Windows 实际存在的 COM 口与驱动说明</li><li><Check size={13} />设备自报正在运行的构建与启动标识</li><li><Check size={13} />链接草图磁盘快照的 SHA-256 与变化</li><li><span>—</span>无法读取 IDE 当前下拉板卡与未保存缓冲区</li><li><span>—</span>无法知道外部点击上传的时刻、进度或退出码</li></ul></div>
          <div className="boundary-col managed"><h3><Rocket size={15} />由本工具通过 Arduino CLI 模式</h3><ul><li><Check size={13} />提交编译的精确源码快照、FQBN 与选项</li><li><Check size={13} />编译／上传阶段、流式日志、退出码和取消</li><li><Check size={13} />仅退出码 0：显示“CLI 报告成功，尚未验证”</li><li><Check size={13} />新 boot_id + 相同构建握手：才显示“已验证运行”</li><li><span>—</span>不自动修复硬件、不代替目标软件焦点与 HID 验证</li></ul></div>
        </div>
      </section>
    </div>
  )
}

