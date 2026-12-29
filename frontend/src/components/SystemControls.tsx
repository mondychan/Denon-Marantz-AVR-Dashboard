import {t} from '../locale'
import {useEffect,useState} from 'react'
import type {components} from '../api.generated'
type Values=components['schemas']['Controls']
type Device={id:string;current:boolean;browser:string;role:string}

export default function SystemControls({protectedMode}:{protectedMode:boolean}){
  const [values,set]=useState<Values>()
  const [limits,setLimits]=useState<Record<string,number>>({})
  const [devices,list]=useState<Device[]>([])
  const [message,notify]=useState('')
  async function load(){
    const response=await fetch('/api/v1/preferences/controls')
    if(response.ok){
      const data=await response.json()
      set(data.values)
      setLimits(data.ceilings)
    }
    if(protectedMode){
      const sessions=await fetch('/api/v1/session/devices')
      if(sessions.ok)list(await sessions.json())
    }
  }
  useEffect(()=>{load().catch(()=>notify(t('Unable to load settings')))},[protectedMode])
  return <details>
    <summary>{t('Receiver limits & polling')}</summary>
    {values&&<form className="grid gap-3" onSubmit={async e=>{
      e.preventDefault()
      try{
        const r=await fetch('/api/v1/preferences/controls',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(values)})
        notify(r.ok?t('Saved on server'):t('Could not save settings'))
      }catch{notify(t('Server offline'))}
    }}>
      <p>{t('Maximum direct volume commands, absolute scale. Quick Select can recall other levels. Set safety limits on the receiver too.')}</p>
      {(['main_limit','zone2_limit','zone3_limit','active_seconds','idle_seconds'] as const).map(key=>
        <label key={key} className="flex items-center justify-between">{t(key.replace(/_/g,' '))}
          <input required className="w-24" type="number" step={key==='main_limit'?0.5:1}
            min={key==='active_seconds'?2:key==='idle_seconds'?15:0}
            max={limits[key]??(key==='active_seconds'?15:120)}
            value={Number.isNaN(values[key])?'':values[key]} onChange={e=>set({...values,[key]:e.target.valueAsNumber})}/>
        </label>)}
      <label><input type="checkbox" checked={values.preload_radio} onChange={e=>set({...values,preload_radio:e.target.checked})}/> {t('Preload stations on server startup')}</label>
      <button>{t('Save settings')}</button>
    </form>}
    <p role="status">{message}</p>
    {devices.map(d=><div key={d.id} className="break-words">{d.role} · {d.browser} {d.current?t('This device'):
      <button onClick={async()=>{if(confirm(t('Sign out this device?'))){await fetch('/api/v1/session/devices/'+d.id,{method:'DELETE'});await load()}}}>{t('Sign out')}</button>}</div>)}
  </details>
}
