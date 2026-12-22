import { useEffect, useRef, useState } from 'react'
import { Presentation, MousePointer2, Sun, Volume2, PenTool, Pause, Download, Trash2 } from 'lucide-react'
import type { ScopeState, RecordEnvelope } from '../types'
import { api } from '../lib/api'
import { live } from '../lib/signals'
import './demo.css'

const modes = [
  {id:'ppt', name:'幻灯片', icon:Presentation, hint:'左滑到首页，右滑到末页。上滑上一页，下滑下一页。顺时针向下滚动，逆时针向上滚动。'},
  {id:'mouse', name:'鼠标', icon:MousePointer2, hint:'移动手指控制系统指针，轻触单击或双击。移开手后可以重新定位。'},
  {id:'volume', name:'音量', icon:Volume2, hint:'顺时针增加，逆时针降低。每次识别发送一次音量键。'},
  {id:'brightness', name:'亮度', icon:Sun, hint:'顺时针调亮，逆时针调暗。需系统与显示器支持 USB 亮度键。'},
  {id:'draw', name:'隔空绘画', icon:PenTool, hint:'高于阈值时移动空心光标，低于阈值时实心落笔。抬手可重新选择起点。'},
  {id:'pause', name:'暂停输出', icon:Pause, hint:'仍可观测手势和坐标。选择任一模式恢复控制。'},
]
const actions:Record<string,string> = {
  next_page:'下一页',prev_page:'上一页',first_page:'首页',last_page:'末页',scroll_down:'向下滚动',scroll_up:'向上滚动',
  left_click:'单击',double_click:'双击',volume_up:'音量 +',volume_down:'音量 −',brightness_up:'亮度 +',brightness_down:'亮度 −',
}

function Drawing({samples}:{samples:RecordEnvelope[]}) {
  const canvas=useRef<HTMLCanvasElement>(null)
  const last=useRef<{x:number,y:number,t:number,down:boolean}|null>(null)
  const processed=useRef<RecordEnvelope | undefined>(undefined)
  const [cursor,setCursor]=useState(last.current)
  const [height,setHeight]=useState(22000)
  const [color,setColor]=useState('#08796f')
  const sample=samples.at(-1)?.frame
  useEffect(()=>{
    const ctx=canvas.current?.getContext('2d')
    if(!ctx || !samples.length)return
    // Consume every new frame, including lift frames batched by React.
    const index=processed.current ? samples.lastIndexOf(processed.current) : -1
    if(index<0)last.current=null
    const start=index<0?samples.length-1:index+1
    for(let i=start;i<samples.length;i++){
      const frame=samples[i].frame
      if(!frame?.xyz || frame.t_ms===undefined || frame.clipping || !frame.dsp_running || frame.demo_xy===null){
        last.current=null
        continue
      }
      const xyz=frame.filtered_xyz ?? frame.xyz
      const u=frame.demo_xy ? frame.demo_xy[0]/10000 : xyz[0]/65535
      const v=frame.demo_xy ? frame.demo_xy[1]/10000 : 1-xyz[1]/65535
      const x=5+1190*Math.max(0,Math.min(1,u))
      const y=5+590*Math.max(0,Math.min(1,v))
      const t=frame.t_ms
      const down=frame.xyz[2]<height
      const prev=last.current
      if(down){
        const connected=prev?.down && t>prev.t && t-prev.t<150 && Math.hypot(x-prev.x,y-prev.y)<260
        ctx.strokeStyle=color
        ctx.lineWidth=5
        ctx.lineCap='round'
        ctx.beginPath()
        if(connected)ctx.moveTo(prev.x,prev.y)
        else ctx.moveTo(x,y)
        ctx.lineTo(x,y)
        ctx.stroke()
      }
      last.current={x,y,t,down}
    }
    processed.current=samples.at(-1)
    setCursor(last.current)
    const timer=setTimeout(()=>{last.current=null;setCursor(null)},250)
    return ()=>clearTimeout(timer)
  },[samples,height,color])
  function clear(){
    canvas.current?.getContext('2d')?.clearRect(0,0,1200,600)
    last.current=null
  }
  function save(){
    const link=document.createElement('a')
    link.download='GestureScope.png'
    link.href=canvas.current!.toDataURL()
    link.click()
  }
  return <div className="air-art">
    <div><input aria-label="笔色" type="color" value={color} onChange={e=>setColor(e.target.value)}/>
      <label>落笔高度 <input type="range" min="1000" max="65535" value={height} onChange={e=>setHeight(+e.target.value)}/> {height}</label>
      <b>{cursor ? cursor.down ? "落笔" : "悬空移动" : "等待定位"}</b>
      <span>当前 Z {sample?.xyz?.[2] ?? '—'}</span>
      <button onClick={clear}><Trash2 size={15}/>清空</button><button onClick={save}><Download size={15}/>保存 PNG</button>
    </div>
    <div className="drawing-surface">
      <canvas ref={canvas} width={1200} height={600}/>
      {cursor && <i className="pen-tip" style={{
        left:cursor.x/12+'%',top:cursor.y/6+'%',borderColor:color,
        background:cursor.down?color:'transparent',
      }}/>}
    </div>
  </div>
}

export default function DemoView({state,samples,events}:{state:ScopeState,samples:RecordEnvelope[],events:RecordEnvelope[]}) {
  const active=state.source==='serial' && live(state) ? modes.find(m=>m.id===state.firmware.config.demo) : undefined
  const [waiting,setWaiting]=useState('')
  const [error,setError]=useState('')
  const [start,setStart]=useState(0)
  const [angle,setAngle]=useState(0)
  const event=events.at(-1)?.frame
  const action=String(event?.policy?.action_id)
  useEffect(()=>{
    setStart(Date.now())
    setAngle(0)
  },[active?.id,state.session_id])
  useEffect(()=>{
    if(!waiting)return
    if(active?.id===waiting){setWaiting('');return}
    const timer=setTimeout(()=>{setWaiting('');setError('未收到板卡确认，请检查连接并重试')},4500)
    return ()=>clearTimeout(timer)
  },[waiting,active?.id])
  const recent=Date.parse(events.at(-1)?.received_at ?? '')>=start
  useEffect(()=>{
    if(recent && /^(brightness|volume)_/.test(action))setAngle(a=>a+(action.endsWith('up')?24:-24))
  },[event,action,recent])
  async function choose(id:string){
    setError('')
    setWaiting(id)
    try{await api('/api/demo/'+id,{method:'POST'})}
    catch(e){setWaiting('');setError(String(e))}
  }
  useEffect(()=>{
    function escape(e:KeyboardEvent){
      if(e.key==='Escape' && active && !waiting)void choose('pause')
    }
    window.addEventListener('keydown',escape)
    return ()=>window.removeEventListener('keydown',escape)
  },[active,waiting])
  return <section className="demo-room">
    <h2>互动演示</h2>
    <p>{active?'切换后立即作用于电脑，离开页面后继续生效。在本页按 Esc 暂停，重启板卡恢复幻灯片模式。':'请在「设备与固件」连接串口，使用 PPT · 多模式演示固件。'}</p>
    <div className="demo-switch">{modes.map(({id,name,icon:Icon})=>
      <button key={id} aria-pressed={active?.id===id} disabled={!active || !!waiting} onClick={()=>choose(id)}>
        <Icon size={19}/>{waiting===id?'等待确认':name}
      </button>)}</div>
    {error && <p role="alert">{error}</p>}
    {active && <article>
      <h3>{active.name}</h3><p>{active.hint}</p>
      {active.id==='draw'?<Drawing samples={samples}/>:<div className="demo-stage">
        <div className="demo-dial"><i style={{transform:'rotate('+angle+'deg)'}}/><active.icon size={60} strokeWidth={1.4}/></div>
        <strong>{recent && actions[action] || (active.id==='pause'?'已暂停':'等待动作')}</strong>
        <small>{['brightness','volume'].includes(active.id)?'旋钮显示按键方向，实际数值以系统为准':'最近一次键鼠指令'}</small>
      </div>}
    </article>}
  </section>
}
