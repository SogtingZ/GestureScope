import { eventTitle, progress } from '../lib/signals'
import { useEffect, useMemo, useRef, useState } from 'react'
import type { RecordEnvelope } from '../types'
import { frameOf, EXPECTED_NAMES } from '../lib/format'

export function useElementSize<T extends HTMLElement>() {
  const ref = useRef<T | null>(null)
  const [size, setSize] = useState({ width: 0, height: 0 })
  useEffect(() => {
    const element = ref.current
    if (!element) return
    const update = () => setSize({ width: element.clientWidth, height: element.clientHeight })
    update()
    const observer = new ResizeObserver(update)
    observer.observe(element)
    return () => observer.disconnect()
  }, [])
  return [ref, size] as const
}

export function prepareCanvas(canvas: HTMLCanvasElement, width: number, height: number) {
  const dpr = Math.min(window.devicePixelRatio || 1, 2)
  if (canvas.width !== Math.floor(width * dpr) || canvas.height !== Math.floor(height * dpr)) {
    canvas.width = Math.floor(width * dpr)
    canvas.height = Math.floor(height * dpr)
  }
  const ctx = canvas.getContext('2d')
  if (!ctx) return null
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  ctx.clearRect(0, 0, width, height)
  return ctx
}

const COLORS = ['#5ce7fa', '#b49aff', '#ffc180']

export function XYPlot({ samples, compact = false }: { samples: RecordEnvelope[]; compact?: boolean }) {
  const [ref, size] = useElementSize<HTMLDivElement>()
  const canvasRef = useRef<HTMLCanvasElement | null>(null)
  const points = useMemo(() => {
    const output: Array<{ valid: boolean; x: number; y: number; z: number; t: number; seq: number; boot?: string; event:boolean; active:boolean }> = []
    for (const record of samples) {
      const frame = frameOf(record)
      if (!frame || !['sample','event'].includes(frame.type)) continue
      const valid =
        frame.position_valid === true &&
        Array.isArray(frame.xyz) &&
        frame.xyz.length === 3 &&
        frame.xyz.every((value) => typeof value === 'number')
      output.push({
        valid,
        x: valid ? frame.xyz![0] : 0,
        y: valid ? frame.xyz![1] : 0,
        z: valid ? frame.xyz![2] : 0,
        t: Number(record.host_ms ?? 0),
        seq: Number(frame.seq ?? 0), boot:frame.boot_id, event:record.kind==="event", active:progress(record),
      })
    }
    return output
  }, [samples])

  const last = points[points.length - 1]
  const validPoints = points.filter((p) => p.valid)

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas || size.width < 10 || size.height < 10) return
    const ctx = prepareCanvas(canvas, size.width, size.height)
    if (!ctx) return
    const pad = { left: compact ? 34 : 52, right: compact ? 14 : 24, top: 18, bottom: compact ? 26 : 36 }
    const plotW = size.width - pad.left - pad.right
    const plotH = size.height - pad.top - pad.bottom

    let minX = 0
    let maxX = 65535
    let minY = 0
    let maxY = 65535
    if (validPoints.length > 1) {
      const xs = validPoints.map((p) => p.x)
      const ys = validPoints.map((p) => p.y)
      const xSpan = Math.max(...xs) - Math.min(...xs)
      const ySpan = Math.max(...ys) - Math.min(...ys)
      const halfX = Math.max(xSpan * 0.62, 3200)
      const halfY = Math.max(ySpan * 0.62, 3200)
      const centerX = (Math.max(...xs) + Math.min(...xs)) / 2
      const centerY = (Math.max(...ys) + Math.min(...ys)) / 2
      minX = Math.max(0, centerX - halfX)
      maxX = Math.min(65535, centerX + halfX)
      minY = Math.max(0, centerY - halfY)
      maxY = Math.min(65535, centerY + halfY)
      if (maxX - minX < 6400) {
        const c = (maxX + minX) / 2
        minX = Math.max(0, c - 3200)
        maxX = Math.min(65535, c + 3200)
      }
      if (maxY - minY < 6400) {
        const c = (maxY + minY) / 2
        minY = Math.max(0, c - 3200)
        maxY = Math.min(65535, c + 3200)
      }
    }
    const mapX = (x: number) => pad.left + ((x - minX) / (maxX - minX)) * plotW
    const mapY = (y: number) => pad.top + plotH - ((y - minY) / (maxY - minY)) * plotH

    // Plot field and restrained grid.
    ctx.fillStyle = '#0a1119'
    ctx.fillRect(pad.left, pad.top, plotW, plotH)
    ctx.strokeStyle = 'rgba(126, 151, 173, 0.13)'
    ctx.lineWidth = 1
    ctx.font = `${compact ? 9 : 10}px "IBM Plex Mono", "SFMono-Regular", Consolas, monospace`
    ctx.fillStyle = '#64778a'
    for (let i = 0; i <= 4; i += 1) {
      const x = pad.left + (plotW * i) / 4
      const y = pad.top + (plotH * i) / 4
      ctx.beginPath()
      ctx.moveTo(x, pad.top)
      ctx.lineTo(x, pad.top + plotH)
      ctx.stroke()
      ctx.beginPath()
      ctx.moveTo(pad.left, y)
      ctx.lineTo(pad.left + plotW, y)
      ctx.stroke()
      if (!compact) {
        ctx.textAlign = 'center'
        ctx.fillText(Math.round(minX + ((maxX - minX) * i) / 4).toString(), x, pad.top + plotH + 18)
        ctx.textAlign = 'right'
        ctx.fillText(Math.round(maxY - ((maxY - minY) * i) / 4).toString(), pad.left - 8, y + 3)
      }
    }
    ctx.strokeStyle = 'rgba(126, 151, 173, 0.28)'
    ctx.strokeRect(pad.left, pad.top, plotW, plotH)
    if (!compact) {
      ctx.fillStyle = '#8295a8'
      ctx.textAlign = 'center'
      ctx.fillText('X 原始计数', pad.left + plotW / 2, size.height - 5)
      ctx.save()
      ctx.translate(12, pad.top + plotH / 2)
      ctx.rotate(-Math.PI / 2)
      ctx.fillText('Y 原始计数', 0, 0)
      ctx.restore()
    }

    const visible = compact ? points.slice(-1) : points.slice(-900)
    if (validPoints.length) {
      let drawing = false
      const drawTrail = () => {
        ctx.lineWidth = compact ? 1.6 : 2
        ctx.lineCap = 'round'
        ctx.lineJoin = 'round'
        ctx.strokeStyle = COLORS[0]
        ctx.shadowColor = 'rgba(85, 214, 194, 0.35)'
        ctx.shadowBlur = compact ? 0 : 7
        ctx.beginPath()
        let count = 0
        let lastX = 0
        let lastY = 0
        for (const [index,p] of visible.entries()) {
          const prev = visible[index-1]
          if (prev && (prev.boot !== p.boot || p.t - prev.t > 250)) {ctx.stroke();ctx.beginPath();drawing=false}
          if (!p.valid) {
            if (drawing) {
              ctx.stroke()
              ctx.beginPath()
            }
            drawing = false
            continue
          }
          const px = mapX(p.x)
          const py = mapY(p.y)
          if (!drawing) {
            ctx.moveTo(px, py)
            drawing = true
          } else {
            ctx.lineTo(px, py)
          }
          lastX = px
          lastY = py
          count += 1
        }
        if (drawing) ctx.stroke()
        ctx.shadowBlur = 0
        for (const p of visible) {
          if (!p.valid) continue
          ctx.fillStyle = p.event ? '#ffbb6d' : p.active ? '#eafffb' : '#55d6c2'
          ctx.beginPath()
          ctx.arc(mapX(p.x), mapY(p.y), p.event ? 4.5 : 2, 0, Math.PI*2)
          ctx.fill()
        }
        if (count > 0 && last?.valid) {
          const grad = ctx.createRadialGradient(lastX, lastY, 0, lastX, lastY, compact ? 10 : 17)
          grad.addColorStop(0, 'rgba(85,214,194,0.45)')
          grad.addColorStop(1, 'rgba(85,214,194,0)')
          ctx.fillStyle = grad
          ctx.beginPath()
          ctx.arc(lastX, lastY, compact ? 10 : 17, 0, Math.PI * 2)
          ctx.fill()
          ctx.fillStyle = '#eafffb'
          ctx.beginPath()
          ctx.arc(lastX, lastY, compact ? 3 : 4.2, 0, Math.PI * 2)
          ctx.fill()
        }
      }
      drawTrail()
    }
  }, [points, size, compact, validPoints])

  const invalidNow = last ? !last.valid : false
  return (
    <div className={`xy-chart ${compact ? 'compact' : ''}`} ref={ref}>
      <canvas ref={canvasRef} aria-label="XY 手势轨迹原始计数图" />
      {!validPoints.length && (
        <div className="chart-empty">
          <span className="empty-crosshair">＋</span>
          <strong>{points.length ? '位置无效，不绘制原点' : '等待位置样本'}</strong>
          <small>{points.length ? '库返回的全零位于“库坐标”栏，未进入坐标图。' : '连接真实串口或启动模拟源后显示原始计数轨迹。'}</small>
        </div>
      )}
      {last && invalidNow && validPoints.length > 0 && (
        <div className="chart-inline-flag">当前帧位置无效 · 轨迹断开</div>
      )}
      {last?.valid && (
        <div className="chart-readout">
          <span><i style={{ background: COLORS[0] }} />X {last?.x}</span>
          <span><i style={{ background: COLORS[1] }} />Y {last?.y}</span>
          <span><i style={{ background: COLORS[2] }} />Z {last?.z}</span>
        </div>
      )}
    </div>
  )
}

export function TimeSeries({samples,height=220,compact=false}:{samples:RecordEnvelope[];height?:number;compact?:boolean}) {
  const [ref,size] = useElementSize<HTMLDivElement>()
  const canvas = useRef<HTMLCanvasElement>(null)
  const [cursor,setCursor] = useState<number|null>(null)
  const [frozen,freeze] = useState<RecordEnvelope[]|null>(null)
  const rows = frozen ?? samples
  const start = rows[0]?.host_ms ?? 0
  const end = Math.max(rows.at(-1)?.host_ms ?? 0, start+500)
  const left = 44, width = Math.max(1,size.width-left-14)
  const x = (t:number)=>left+width*(t-start)/(end-start)
  const selected = cursor===null ? null : rows.reduce<RecordEnvelope|null>((best,r)=>!best || Math.abs(x(r.host_ms!)-cursor)<Math.abs(x(best.host_ms!)-cursor)?r:best,null)
  useEffect(()=>{
    if (!canvas.current || size.width<60) return
    const c = prepareCanvas(canvas.current,size.width,size.height)
    if (!c) return
    const top=38,h=size.height-top-24
    c.fillStyle='#0d12235e';c.fillRect(left,top,width,h)
    c.font='11px system-ui'
    const values = rows.flatMap(r=>r.frame?.position_valid ? r.frame.xyz ?? [] : [])
    const min=values.length ? Math.min(...values)-250 : 0, max=values.length ? Math.max(...values)+250 : 65535
    const y=(v:number)=>top+h*(max-v)/(max-min)
    c.fillStyle='#a3b1cc'
    for(let i=0;i<=3;i++){
      const yy=top+h*i/3
      c.fillText(String(Math.round(max-(max-min)*i/3)),2,yy+3)
      c.fillStyle='#acbcff24';c.fillRect(left,yy,width,1);c.fillStyle='#a3b1cc'
      c.fillText(((start+(end-start)*i/3)/1000).toFixed(2)+'s',left+width*i/3-22,top+h+16)
    }
    let labelEnd=-1
    for(const [i,r] of rows.entries()){
      const px=x(r.host_ms!),next=rows[i+1]
      const dx=Math.min(120, (next?.host_ms ?? r.host_ms!+50)-r.host_ms!)
      const band=Math.max(1,x(r.host_ms!+dx)-px)
      if(!r.frame?.position_valid){c.fillStyle='#ff746c28';c.fillRect(px,top,band,h)}
      if(progress(r)){c.fillStyle='#49d6c434';c.fillRect(px,top,band,h)}
      if(r.trajectory){
        const x0=Math.max(left,x(r.trajectory.start_ms))
        c.fillStyle='#be9aff';c.fillRect(x0,top+h-2,px-x0,3)
        c.fillText('候选·'+EXPECTED_NAMES[r.trajectory.class],Math.max(left,px-90),top+h-6)
      }
      if(r.kind==='event'){
        const prior = rows.slice(0,i).reverse()
        if(!progress(r) && !prior.some(p=>p.frame?.boot_id===r.frame?.boot_id && r.host_ms!-p.host_ms!<=200 && progress(p))){
          const first=Math.max(start, r.host_ms!-600,prior.find(p=>p.frame?.boot_id!==r.frame?.boot_id || p.kind==='event')?.host_ms ?? start)
          c.fillStyle='#ffb86b1c';c.fillRect(x(first),top,px-x(first),h)
        }
        c.fillStyle='#ffbf79';c.fillRect(px-1,top-7,2,h+7)
        const text=eventTitle(r),w=c.measureText(text).width
        const tx=Math.min(px+4,left+width-w)
        if(tx>labelEnd){c.fillText(text,tx,top-9);labelEnd=tx+w+3}
      }
    }
    if(!values.length){c.fillStyle='#9baec0';c.fillText(rows.length?'当前窗口无有效坐标':'等待采样',left+10,top+h/2)}
    for(let ch=0;ch<3;ch++){
      c.strokeStyle=COLORS[ch];c.lineWidth=1.8;c.beginPath()
      for(const [i,r] of rows.entries()){
        const f=r.frame!,p=rows[i-1]
        if(!f.position_valid || !f.xyz)continue
        const px=x(r.host_ms!),py=y(f.xyz[ch])
        if(!p?.frame?.position_valid || p.frame.boot_id!==f.boot_id || r.host_ms!-p.host_ms!>250)c.moveTo(px,py)
        else c.lineTo(px,py)
      }
      c.stroke()
      for(const r of rows){
        const f=r.frame!
        if(!f.position_valid || !f.xyz)continue
        c.fillStyle=r===selected?'white':COLORS[ch];c.beginPath()
        c.arc(x(r.host_ms!),y(f.xyz[ch]),r===selected?4:r.kind==='event'?3.6:1.65,0,Math.PI*2);c.fill()
      }
    }
    if(selected){c.fillStyle='#ffffff80';c.fillRect(x(selected.host_ms!),top,1,h)}
  },[rows,size,selected])
  return <><div className="time-chart" ref={ref} style={{height}}
    onMouseMove={e=>setCursor(e.clientX-e.currentTarget.getBoundingClientRect().left)} onMouseLeave={()=>setCursor(null)}>
    <canvas ref={canvas} aria-label="XYZ 采样点与识别片段"/>
    <div className="series-legend">{['X','Y','Z'].map((k,i)=><span key={k}><i style={{background:COLORS[i]}}/>{k}</span>)}</div>
    {!compact && <button className="text-btn freeze" onClick={()=>freeze(frozen?null:rows)}>{frozen?'恢复滚动':'冻结曲线'}</button>}
    {selected && <div className="probe">#{selected.frame?.seq} · {selected.host_ms?.toFixed(1)} ms · {selected.frame?.position_valid ? selected.frame.xyz?.join(' / ') : '定位无效'} · {selected.kind==='event'?eventTitle(selected):progress(selected)?'识别中':'采样'}</div>}
  </div>{!compact && <div className="signal-key"><span>青色区 · 芯片识别中</span><span>橙线 · 事件</span><span>浅橙区 · 缺少标志时参考前 600 ms</span><span>紫线 · 软件候选</span><span>红区 · 位置无效</span></div>}</>
}
