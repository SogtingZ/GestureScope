import { useEffect, useRef, useState } from 'react'
import { Rotate3D } from 'lucide-react'
import { useElementSize, prepareCanvas } from './CanvasChart'
import type { RecordEnvelope } from '../types'

type Point = [number, number]
const angle = .56
// Orthographic projection in sensor coordinates. Every illuminated dot is an actual reading.
export function Field({rows,active}:{rows:RecordEnvelope[];active:boolean}) {
  const [container, size] = useElementSize<HTMLDivElement>()
  const canvas = useRef<HTMLCanvasElement>(null)
  const [yaw,setYaw] = useState(angle)
  const drag = useRef<number|null>(null)
  const {width:w,height:h}=size
  const current = rows.at(-1)
  useEffect(()=>{
    if(!canvas.current||w<10||h<10)return
    const c=prepareCanvas(canvas.current,w,h)
    if(!c)return
    const ca=Math.cos(yaw),sa=Math.sin(yaw),s=Math.min(w*.294,h*.80)
    const v=Math.min(h*.205,s*.286), z=h*.331
    function project(x:number,y:number,height=0):Point{
      return [w/2+s*(x*ca-y*sa),h*.653-v*(y*ca+x*sa)-z*height]
    }
    function stroke(a:Point,b:Point,color:string,width=1){
      c!.beginPath(); c!.moveTo(...a);c!.lineTo(...b);c!.strokeStyle=color;c!.lineWidth=width;c!.stroke()
    }
    function disc(p:Point,r:number,color:string|CanvasGradient){
      c!.beginPath();c!.arc(...p,r,0,Math.PI*2);c!.fillStyle=color;c!.fill()
    }
    function halo(p:Point,r:number,color:string){
      const g=c!.createRadialGradient(...p,0,...p,r)
      g.addColorStop(0,color);g.addColorStop(1,'transparent')
      disc(p,r,g)
    }
    // A quiet measuring grid and a faint dotted perimeter.
    for(let i=-16;i<=16;i++){
      const m=i/16
      const color=i===0?'#9aaff085':i%16===0?'#9abfff88':i%4===0?'#91b6fb45':'#89a9ff20'
      stroke(project(-1,m),project(1,m),color)
      stroke(project(m,-1),project(m,1),color)
      for(let j=-16;j<=16;j++){
        if((i%4===0&&j%4===0) || Math.max(Math.abs(i),Math.abs(j))===16)disc(project(m,j/16),1,'#b7d6ff96')
      }
    }
    c.setLineDash([3,5])
    for(const x of [-1,1])for(const y of [-1,1])stroke(project(x,y),project(x,y,1),'#9cc1ff4a')
    c.setLineDash([])
    c.font='600 12px system-ui'
    for(const [text,p,col] of [['X',project(1.07,-1),'#5ce7fa'],['Y',project(-1,1.07),'#bba2ff'],['Z',project(-1,1,1.04),'#ffc180']] as const){
      c.fillStyle=col;c.fillText(text,p[0]-3,p[1]-2)
    }
    const tail=rows.filter(r=>(current?.host_ms??0)-(r.host_ms??0)<4800)
    let prev:Point|null=null
    const points=tail.map((r,i)=>{
      const f=r.frame!,xyz=f.xyz,last=tail[i-1]
      if(!f.position_valid || !xyz){prev=null;return null}
      const x=xyz[0]/32767.5-1,y=xyz[1]/32767.5-1
      const p=project(x,y,xyz[2]/65535),floor=project(x,y)
      const t=i/Math.max(1,tail.length-1)
      const color='hsl('+(294-t*122)+' 100% 72%)'
      const from=prev&&last?.frame?.boot_id===f.boot_id && r.host_ms!-last.host_ms!<250?prev:null
      prev=p
      return {p,floor,t,color,from,event:r.kind==='event'}
    })
    c.lineCap='round'
    c.globalCompositeOperation='lighter'
    for(const n of points){
      if(!n)continue
      const {p,t,color,from,floor}=n
      c.globalAlpha=.11*t
      stroke(p,floor,color,.8)
      if(from){
        for(const [size,opacity] of [[24,.03],[13,.065],[7,.12],[2.8,.72]]){
          c.globalAlpha=(.18+.82*t)*opacity
          stroke(from,p,color,size)
        }
      }
      c.globalAlpha=.25+.75*t
      disc(p,n.event?3.8:1.4,n.event?'#ffb269':color)
      if(n.event)halo(p,14,'#ffad5359')
    }
    c.globalAlpha=1
    const head=points.at(-1)
    if(head&&active){
      const {p,floor}=head
      stroke(p,floor,'#82faffc0',1.3)
      halo(floor,36,'#39c9ed66')
      for(let i=1;i<=3;i++){
        c.beginPath();c.ellipse(...floor,12*i,3.8*i,0,0,2*Math.PI)
        c.strokeStyle='rgba(115,240,255,'+(.78-i*.17)+')';c.stroke()
      }
      disc(floor,2,'white')
      halo(p,64,'#00ccff6b');halo(p,24,'#00efffb0');disc(p,6.3,'#edffff')
      c.beginPath();c.arc(...p,11.5,0,Math.PI*2);c.strokeStyle='#a7fffebb';c.stroke()
    }
  },[rows,w,h,yaw,active,current])
  return <div ref={container} className="field-space">
    <canvas ref={canvas} aria-label="空间轨迹，水平拖动旋转，方向键微调" tabIndex={0}
      onPointerDown={e=>{e.currentTarget.setPointerCapture(e.pointerId);drag.current=e.clientX-yaw*150}}
      onPointerMove={e=>{if(drag.current!==null)setYaw((e.clientX-drag.current)/150)}}
      onLostPointerCapture={()=>drag.current=null}
      onKeyDown={e=>{if(['ArrowLeft','ArrowRight'].includes(e.key)){e.preventDefault();setYaw(yaw+(e.key==='ArrowLeft'?-.1:.1))}}}/>
    {(!active || !current?.frame?.position_valid) && <div className="field-empty">{active?'等待有效坐标':'等待手势信号'}</div>}
    <button onClick={()=>setYaw(angle)} className="reset-yaw" title="水平拖动旋转，点击复位"><Rotate3D size={15}/>{yaw===angle?'拖动旋转':'复位视角'}</button>
  </div>
}
