import {useState} from 'react'
import type {AIConfig} from '../types'
import {api} from '../lib/api'

type Props={name:string;directory:string;sha:string;text:string;busy:boolean;apply:(s:string)=>void}
type Result={content:string;explanation:string;diff:string;original:string}
export default function CodeAgent({name,directory,sha,text,busy,apply}:Props){
  const [prompt,ask]=useState(''),[key,setKey]=useState(''),[error,fail]=useState('')
  const [answer,show]=useState<Result|null>(null),[waiting,wait]=useState(false)
  async function request(){
    fail('');wait(true)
    try{
      const cfg=await api<AIConfig>('/api/ai/config')
      if(!cfg.model)throw Error('请先到「诊断与助手 → 模型设置」保存服务地址和模型名称。')
      if(!window.confirm('将问题和 '+name+' 当前全文（含未保存内容，共 '+text.length+' 字符）发送到 '+cfg.base_url+' 的 '+cfg.model+'。请确认不含密码或私密信息。继续？'))return
      show(null)
      const data=await api<Result>('/api/firmware/propose',{method:'POST',body:JSON.stringify({
        name,directory,sha,content:text,prompt,api_key:key||undefined,consent:true,base_url:cfg.base_url,model:cfg.model
      })})
      show({...data,original:text})
    }catch(e){fail(String(e))}finally{wait(false);setKey('')}
  }
  return <aside className="code-agent">
    <h3>代码助手</h3>
    <p>只分享当前文件和问题。可以粘贴首条错误，或要求解释、调参和修改。请先在「诊断与助手」设置模型。</p>
    <textarea aria-label="代码任务" value={prompt} disabled={waiting} onChange={e=>ask(e.target.value)} placeholder="例如：分析划动判定，给出减少重复翻页的最小改动和复测办法。"/>
    <input type="password" autoComplete="off" aria-label="本次代码助手密钥" value={key} onChange={e=>setKey(e.target.value)} placeholder="临时密钥 · 已设环境变量可留空"/>
    <button className="btn accent-outline" disabled={waiting||busy||!prompt.trim()||!sha} onClick={()=>void request()}>{waiting?'分析中…':'分析并预览修改'}</button>
    {error&&<p role="alert">{error}</p>}
    {answer&&<><div className="agent-answer">{answer.explanation}</div>
    {answer.diff&&<><pre>{answer.diff.split('\n').map((line,i)=><div key={i} style={{color:line.startsWith('+')?'#77eece':line.startsWith('-')?'#ff999d':''}}>{line}</div>)}</pre>
      {answer.original!==text?<p>草稿已变化，需重新分析。</p>:<button className="btn" disabled={busy} onClick={()=>{apply(answer.content);show(null)}}>应用到草稿</button>}</>}
    <button className="text-btn" onClick={()=>show(null)}>关闭建议</button></>}
  </aside>
}
