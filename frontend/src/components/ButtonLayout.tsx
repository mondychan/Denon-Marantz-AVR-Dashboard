import {Children,Fragment,useState,type ReactNode} from 'react'
import {t} from '../locale'

type Slot={id:string;hidden:boolean;name:string;wide?:boolean}
type Config={cols:number;slots:Slot[]}
export function validLayout(value:unknown):value is Config{
  if(!value||typeof value!=='object'||!('slots' in value)||!('cols' in value))return false
  const {slots,cols}=value
  return [2,3,4,5].includes(Number(cols))&&typeof cols==='number'&&Array.isArray(slots)&&slots.length<=64&&
    slots.every(s=>s&&typeof s.id==='string'&&/^[a-zA-Z0-9_]+$/.test(s.id)&&typeof s.hidden==='boolean'&&typeof s.name==='string'&&s.name.length<=24&&(s.wide===undefined||typeof s.wide==='boolean'))&&
    new Set(slots.map(s=>s.id)).size===slots.length
}

export function ButtonLayout({storage,keys,labels,defaults=keys,children,render,original,readonly=false,title='Edit buttons'}:{
  storage:string;keys:string[];labels:string[];defaults?:string[];children:ReactNode;readonly?:boolean;title?:string;original?:string
  render?:(id:string,name:string,label:string)=>ReactNode
}){
  const [custom,set]=useState<Config|undefined>(()=>{
    try{
      const data=JSON.parse(localStorage.getItem(storage)||'null')
      if(validLayout(data))return data
    }catch{ /* start with the built-in layout */ }
  })
  const slots=custom?.slots.filter(s=>keys.includes(s.id))??[]
  for(const id of keys)if(!slots.some(s=>s.id===id))slots.push({id,hidden:!defaults.includes(id),name:''})
  const cols=custom?.cols??(render?4:Math.min(4,keys.length))
  const [error,fail]=useState(false)
  const [edit,open]=useState(false)
  function save(next:Config|undefined){
    try{
      if(next)localStorage.setItem(storage,JSON.stringify(next))
      else localStorage.removeItem(storage)
      set(next)
      fail(false)
    }catch{fail(true)}
  }
  function change(index:number,delta:number,patch:Partial<Slot>={}){
    const copy=slots.slice()
    const [item]=copy.splice(index,1)
    copy.splice(index+delta,0,{...item,...patch})
    save({slots:copy,cols})
  }
  const visible=slots.filter(s=>!s.hidden)
  const items=Children.toArray(children)
  return <>
    {!readonly&&<details className="button-editor toolbox" onToggle={e=>open(e.currentTarget.open)}>
      <summary>{t(title)}</summary>
      {edit&&<>
        <div className="flex items-center justify-between flex-wrap gap-2">
          {keys.length>1&&<label>{t('Columns')} <select value={cols} onChange={e=>save({slots,cols:Number(e.target.value)})}>
            {[2,3,4,5].map(n=><option key={n}>{n}</option>)}
          </select></label>}
          <button type="button" onClick={()=>save(undefined)}>{t('Reset to default')}</button>
        </div>
        <div className="max-h-80 overflow-y-auto">
          {slots.map((slot,i)=>{
            const label=t(labels[keys.indexOf(slot.id)])
            return <div key={slot.id} className="flex gap-1 items-center py-1 border-b border-denon-border">
              <input type="checkbox" className="shrink-0" aria-label={t('Show')+' '+label} checked={!slot.hidden}
                disabled={!!render&&!slot.hidden&&visible.length===1} onChange={()=>change(i,0,{hidden:!slot.hidden})}/>
              <div className="min-w-0 flex-1">
                <small className="block truncate">{label}</small>
                <input className="w-full min-w-0" maxLength={24} aria-label={t('Rename')+' '+label} placeholder={label} value={slot.name}
                  onChange={e=>change(i,0,{name:e.target.value})}/>
              </div>
              {keys.length>1&&<button type="button" title={t('Double width')} aria-label={t('Double width')+' '+label} aria-pressed={!!slot.wide} onClick={()=>change(i,0,{wide:!slot.wide})}>↔</button>}
              <button type="button" aria-label={t('Move up')+' '+label} disabled={!i} onClick={()=>change(i,-1)}>↑</button>
              <button type="button" aria-label={t('Move down')+' '+label} disabled={i===slots.length-1} onClick={()=>change(i,1)}>↓</button>
            </div>
          })}
        </div>
        {error&&<p role="alert">{t('Could not save settings')}</p>}
      </>}
    </details>}
    {!visible.length?null:!custom?(original?<div className={original}>{children}</div>:children):<div className="layout-buttons" style={{gridTemplateColumns:'repeat('+Math.min(cols,visible.length)+',minmax(0,1fr))'}}>
      {visible.map(({id,name,wide})=>{
        const i=keys.indexOf(id)
        return <Fragment key={id}>{render?<div className="min-w-0 flex" style={{gridColumn:wide&&visible.length>1?'span 2':undefined}}>{render(id,name.trim(),t(labels[i]))}</div>:<div className="flex flex-col items-center min-w-0" style={{gridColumn:wide&&visible.length>1?'span 2':undefined}}>
          {items[i]}{name.trim()&&<small className="max-w-full break-words">{name}</small>}
        </div>}</Fragment>
      })}
    </div>}
  </>
}
