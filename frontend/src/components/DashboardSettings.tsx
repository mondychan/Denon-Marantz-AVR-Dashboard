import {t} from '../locale'
import {useEffect,useState} from 'react'

const allowed=/^(language|tvKeys:[\da-f.:]+|startTab|haptics|repeatSpeed|audio:[\da-f.:]+|controlMode:[\da-f.:]+|inputs:[\da-f.:]+:(main|zone2)|radioStars:[\da-f.:]+|recentApps:[\da-f.:]+)$/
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
    }catch{setError('Dashboard offline')}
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
      const entries=Object.entries(JSON.parse(await file.text()))
      for(const [k,v] of entries){
        if(!allowed.test(k)||typeof v!=='string') throw Error()
        if(k==="language"&&!["cs","en"].includes(v))throw Error()
        if(k.startsWith("controlMode:")&&!["auto","remote","adb"].includes(v))throw Error()
        if(k==="repeatSpeed"&&!["1.5","1","0.75"].includes(v))throw Error()
        if(k.startsWith("tvKeys:")&&!Array.isArray(JSON.parse(v)))throw Error()
        if(/^(inputs:|audio:|tvProfiles|recentApps:|radioStars)/.test(k)){
          const data=JSON.parse(v)
          if(!data||typeof data!=='object'||Object.values(data).some(x=>!x||typeof x!==(k==='tvProfiles'?'string':'object')))throw Error()
        }
      }
      if(confirm('Overwrite these local settings and reload?')){
        for(const [key,value] of entries) localStorage.setItem(key,String(value))
        location.reload()
      }
    }catch{setError('Invalid settings file')}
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
          <option value="main">Main zone</option><option value="zone2">{t('Zone 2')}</option><option value="androidtv">Android TV</option>
        </select></label>
        <label>{t('Key repeat')} <select defaultValue={localStorage.repeatSpeed||'1'} onChange={e=>localStorage.repeatSpeed=e.target.value}>
          <option value="1.5">Slow</option><option value="1">Normal</option><option value="0.75">Fast</option></select></label>
        <label><input type="checkbox" defaultChecked={localStorage.haptics!=='off'} onChange={e=>localStorage.haptics=e.target.checked?'on':'off'}/> Haptics</label>
      </div>
      {!tvOnly&&session.role==="admin"&&<SystemControls protectedMode={session.protected}/>}
      <Performance/>
      <div className="grid grid-cols-2 gap-2">{Object.entries(metrics).map(([key,v])=><div key={key}><span className="text-denon-muted">{key.replace(/_/g,' ')}</span> <b>{key==='revision'?String(v).slice(0,8):String(v)}</b></div>)}</div>
      <div className="flex flex-wrap gap-2">
        <button onClick={refresh}>{t('Refresh')}</button><button onClick={backup}>{t('Export local settings')}</button>
        <label>{t('Restore')} <input type="file" accept=".json" onChange={e=>{if(e.target.files?.[0]) restore(e.target.files[0])}}/></label>
        {session.protected&&<button onClick={async()=>{await fetch('/api/v1/session',{method:'DELETE'});location.reload()}}>Sign out</button>}
        {session.protected&&session.role==='admin'&&<button onClick={async()=>{if(confirm('Sign out all devices?')){await fetch('/api/v1/session/revoke',{method:'POST'});location.reload()}}}>Revoke sessions</button>}
      </div>
    </details>
  </>
}
