import {t} from '../locale'
import {useEffect,useState} from 'react'

import {allowed,applyBackup,parseBackup} from '../localPreferences'
import SystemControls from './SystemControls'
import Performance from './Performance'
export default function DashboardSettings({tvOnly=false}:{tvOnly?:boolean}){
  const [metrics,setMetrics]=useState<Record<string,string|number|boolean>>({})
  const [error,setError]=useState('')
  const [session,setSession]=useState({role:'',protected:false})
  useEffect(()=>{
    const alert=(e:Event)=>setError((e as CustomEvent).detail)
    window.addEventListener('dashboard-error',alert)
    return ()=>window.removeEventListener('dashboard-error',alert)
  },[])
  async function refresh(){
    try {
      for(const [path,set] of [['metrics',setMetrics],['session',setSession]] as const){
        const r=await fetch('/api/v1/'+path)
        if(r.ok) set(await r.json())
      }
    }catch{setError(t('Dashboard offline'))}
  }
  function backup(){
    const data=Object.fromEntries(Object.keys(localStorage).filter(k=>allowed.test(k)).map(k=>[k,localStorage.getItem(k)]))
    const a=document.createElement('a')
    a.download='dashboard-preferences.json'
    a.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}))
    a.click()
    setTimeout(()=>URL.revokeObjectURL(a.href),1000)
  }
  async function restore(file:File){
    try{
      if(file.size>500000) throw Error()
      const entries=parseBackup(await file.text())
      if(confirm(t('Overwrite these local settings and reload?'))){
        applyBackup(localStorage,entries)
        location.reload()
      }
    }catch{setError(t('Invalid settings file'))}
  }
  return <>
    {error&&<button className="btn-danger mb-2" onClick={()=>setError('')}>{error} ×</button>}
    <details className="toolbox mb-3" onToggle={e=>{if(e.currentTarget.open)refresh()}}>
      <summary>{t('Settings & system health')}</summary>
      <label>Language / Jazyk <select value={localStorage.language||'en'} onChange={e=>{localStorage.language=e.target.value;location.reload()}}>
        <option value="en">English</option><option value="cs">Čeština · navigace a hlavní volby</option>
      </select></label>
      <div className="flex gap-2 items-center flex-wrap">
        <label>{t('Start page')} <select defaultValue={localStorage.startTab||'main'} onChange={e=>localStorage.startTab=e.target.value}>
          <option value="main">{t('Main Zone')}</option><option value="zone2">{t('Zone 2')}</option><option value="androidtv">Android TV</option>
        </select></label>
        <label>{t('Key repeat')} <select defaultValue={localStorage.repeatSpeed||'1'} onChange={e=>localStorage.repeatSpeed=e.target.value}>
          <option value="1.5">{t('Slow')}</option><option value="1">{t('Normal')}</option><option value="0.75">{t('Fast')}</option></select></label>
        <label><input type="checkbox" defaultChecked={localStorage.haptics!=='off'} onChange={e=>localStorage.haptics=e.target.checked?'on':'off'}/> {t('Haptics')}</label>
      </div>
      {!tvOnly&&session.role==="admin"&&<SystemControls protectedMode={session.protected}/>}
      <Performance/>
      <div className="grid grid-cols-2 gap-2">{Object.entries(metrics).map(([key,v])=><div key={key}><span className="text-denon-muted">{key.replace(/_/g,' ')}</span> <b>{key==='revision'?String(v).slice(0,8):String(v)}</b></div>)}</div>
      <div className="flex flex-wrap gap-2">
        <button onClick={refresh}>{t('Refresh')}</button><button onClick={backup}>{t('Export local settings')}</button>
        <label>{t('Restore')} <input type="file" accept=".json" onChange={e=>{if(e.target.files?.[0]) restore(e.target.files[0])}}/></label>
        {session.protected&&<button onClick={async()=>{await fetch('/api/v1/session',{method:'DELETE'});location.reload()}}>{t('Sign out')}</button>}
        {session.protected&&session.role==='admin'&&<button onClick={async()=>{if(confirm(t('Sign out all devices?'))){await fetch('/api/v1/session/revoke',{method:'POST'});location.reload()}}}>{t('Revoke sessions')}</button>}
      </div>
    </details>
  </>
}
