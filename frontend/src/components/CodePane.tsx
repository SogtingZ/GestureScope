import {useEffect,useRef} from 'react'
import {basicSetup} from 'codemirror'
import {EditorView,keymap} from '@codemirror/view'
import {EditorState,Compartment} from '@codemirror/state'
import {indentWithTab} from '@codemirror/commands'
import {cpp} from '@codemirror/lang-cpp'
import {oneDark} from '@codemirror/theme-one-dark'
import {openSearchPanel} from '@codemirror/search'

export default function CodePane({value,locked,onChange,save}:{value:string;locked:boolean;onChange:(s:string)=>void;save:()=>void}){
  const host=useRef<HTMLDivElement>(null)
  const view=useRef<EditorView|null>(null)
  const guard=useRef(new Compartment())
  const handlers=useRef({save,onChange})
  handlers.current={save,onChange}
  useEffect(()=>{
    const editor=new EditorView({parent:host.current!,doc:value,extensions:[
      basicSetup,cpp(),oneDark,guard.current.of(EditorState.readOnly.of(locked)),
      EditorView.contentAttributes.of({'aria-label':'草图源码'}),
      keymap.of([indentWithTab,{key:'Mod-s',run:()=>{handlers.current.save();return true}}]),
      EditorView.updateListener.of(u=>{if(u.docChanged)handlers.current.onChange(u.state.doc.toString())})
    ]})
    view.current=editor
    return ()=>{editor.destroy();view.current=null}
  },[])
  useEffect(()=>{
    const e=view.current
    if(e && e.state.doc.toString()!==value)e.dispatch({changes:{from:0,to:e.state.doc.length,insert:value}})
  },[value])
  useEffect(()=>{view.current?.dispatch({effects:guard.current.reconfigure(EditorState.readOnly.of(locked))})},[locked])
  return <div className="code-pane">
    <div className="code-tools"><span>C++　·　Tab 缩进　·　Ctrl / ⌘ S 保存　·　Ctrl / ⌘ Z 撤销</span><button className="text-btn" onClick={()=>view.current&&openSearchPanel(view.current)}>查找与替换</button></div>
    <div ref={host}/>
  </div>
}
