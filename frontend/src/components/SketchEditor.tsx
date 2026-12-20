import { useState, useEffect, useRef } from 'react'
import { api } from '../lib/api'
import type { FirmwareStatus } from '../types'

type Doc = {name:string; sha:string; content:string}
type Props = {status:FirmwareStatus; dirty:boolean; setDirty:(v:boolean)=>void; refresh:()=>void}
export default function SketchEditor({status,dirty,setDirty,refresh}:Props) {
  const directory = status.sketch_path
  const files=status.source.files ?? []
  const [name,setName]=useState(files.find(f=>f.path.endsWith('.ino'))?.path ?? '')
  const [doc,setDoc]=useState<Doc|null>(null)
  const [text,change]=useState('')
  const [note,setNote]=useState('')
  const [busy,setBusy]=useState(false)
  const [reload,readAgain]=useState(0)
  const version=useRef(0)
  function load(d:Doc) {setDoc(d);change(d.content);setDirty(false)}
  useEffect(()=>{
    let stop=false, pending=false
    let current=''
    const check=async()=>{
      if(pending || !name) return
      const generation=version.current
      pending=true
      try {
        const d=await api<Doc>('/api/firmware/file?'+new URLSearchParams({name,directory}))
        if(stop || generation!==version.current) return
        if(current!==d.sha){
          if(current && documentRef.current.dirty) {setNote('磁盘已更新，请复制当前草稿后重新载入并合并');return}
          if(current)refresh()
          current=d.sha;load(d);setNote('磁盘已同步')
        }
      } catch(e){if(!stop)setNote(String(e))}
      finally{pending=false}
    }
    void check()
    const t=setInterval(check,2000)
    return ()=>{stop=true;clearInterval(t)}
  },[directory,name,reload])
  const documentRef=useRef({dirty})
  documentRef.current={dirty}
  function switchTo(next:string) {
    if(dirty && !confirm('放弃当前未保存的网页草稿并从磁盘读取？'))return
    version.current++;setDoc(null);change('');setDirty(false);setName(next);readAgain(n=>n+1)
  }
  async function save(){
    if(!doc || !dirty || busy)return
    setBusy(true);version.current++
    try {
      const d=await api<Doc>('/api/firmware/file',{method:'PUT',body:JSON.stringify({directory,name,content:text,sha:doc.sha})})
      load(d);setNote('已保存并备份旧版');refresh()
    }catch(e){setNote(String(e))}
    finally{setBusy(false)}
  }
  useEffect(()=>{
    function warn(e:BeforeUnloadEvent){e.preventDefault();e.returnValue=true}
    if(dirty)window.addEventListener('beforeunload',warn)
    return ()=>window.removeEventListener('beforeunload',warn)
  },[dirty])
  return <section className="panel editor">
    <div className="panel-heading"><div><span className="eyebrow">ARDUINO · UTF-8</span><h2>草图编辑器</h2></div>
      <select aria-label="源码文件" value={name} disabled={busy} onChange={e=>switchTo(e.target.value)}>{files.map(f=><option key={f.path}>{f.path}</option>)}</select>
      <button className="btn" disabled={busy} onClick={()=>switchTo(name)}>重新载入</button>
      <button className="btn primary" disabled={busy || !dirty} onClick={save}>保存到磁盘</button>
    </div>
    <p>{dirty?'● 未保存 · ':''}{note}　·　{doc?.sha.slice(0,12)}　·　IDE 保存后自动读取，网页保存后请在 IDE 重新载入。独立编译前请重新生成构建头。</p>
    <textarea aria-label="草图源码" spellCheck={false} wrap="off" value={text} readOnly={!doc || busy}
      onChange={e=>{change(e.target.value);setDirty(e.target.value!==doc?.content)}}
      onKeyDown={e=>{if((e.ctrlKey||e.metaKey)&&e.key==='s'){e.preventDefault();void save()}}}/>
  </section>
}
