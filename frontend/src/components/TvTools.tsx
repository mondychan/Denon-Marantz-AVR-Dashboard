import {t} from '../locale'
import {useTvFetch} from './TvProfiles'
import { useState, useRef, useEffect } from 'react'

type Report = {
  fast_keys?:boolean; fast_ready?:boolean
  control: boolean; pairing: boolean; authorized: boolean; enabled: boolean | null
  version?: string; hint: string; temperature?: number; uptime?: string
  installed?:boolean; remote_connected?:boolean; adb_state?:string; reason?:string
  pairing_saved?:boolean; paired?:boolean; network?:Record<string,number>; load?:string[]
  memory?: { MemTotal?: number; MemAvailable?: number }
}
type Props = {
  host: string; mode: string; setMode: (m:string)=>void; active: string
  pair:(host:string)=>unknown; connect: (host:string)=>unknown; send: (key:string)=>unknown; adb: boolean
}

export default function TvTools({ host, mode, setMode, active, pair, connect, send, adb }:Props) {
  const tvFetch=useTvFetch()
  const [timer,setTimer]=useState('')
  function updateTimer(data:{timer?:[string,number]}){
    setTimer(data.timer?.[0]===host?new Date(data.timer[1]*1000).toLocaleTimeString():'')
  }
  useEffect(()=>{
    if(!adb)return
    tvFetch('/api/v1/androidtv/adb/timer').then(r=>r.json()).then(updateTimer).catch(()=>{})
  },[host,adb])
  const [results, setResults] = useState<Report>()
  const [url,setUrl]=useState('')
  const [message,setMessage] = useState('')
  const [pad,setPad] = useState(false)
  const start = useRef([0,0])
  async function check(action?:string) {
    setMessage(t('Checking…'))
    try {
      const r=await tvFetch('/api/v1/androidtv/'+(action?'adb/service':'diagnostics?target='+encodeURIComponent(host)),action?{
        method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({target:host,action})
      }:{})
      const data=await r.json()
      if(!r.ok) throw Error(data.detail)
      if(!action) setResults(data)
      else if(action==='enable')await check()
      setMessage(action?'Sent to '+host:'')
    } catch(e) {setMessage(String(e))}
  }
  async function toggleFast(enabled:boolean){
    setMessage(t('Checking…'))
    try{
      const response=await tvFetch('/api/v1/androidtv/adb/fast-keys',{
        method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({target:host,enabled})
      })
      const data=await response.json()
      if(!response.ok)throw Error(data.detail)
      setResults(prev=>prev&&({...prev,fast_keys:data.fast_keys,fast_ready:data.ready}))
      setMessage('')
    }catch(error){setMessage(String(error))}
  }
  return <section className="toolbox">
    <div className="flex items-center gap-2">
      <strong className="flex-1 truncate">{host || 'Android TV'}</strong>
      <span className={active==='Offline'?'text-denon-muted':'text-denon-green'}>{active}</span>
      <select aria-label={t("Control transport")} value={mode} onChange={e=>setMode(e.target.value)}>
        <option value="auto">Auto</option><option value="remote">{t('Remote only')}</option><option value="adb">{t('ADB only')}</option>
      </select>
    </div>
    <details>
      <summary>{t('TV profiles & diagnostics')}</summary>
      {host && <>
        <div className="flex flex-wrap gap-2">
          <button onClick={()=>check()}>{t('Run diagnostics')}</button><button onClick={()=>connect(host)}>{t('Reconnect')}</button>
          {adb&&<><button onClick={()=>check('wake')}>{t('Wake TV')}</button><button onClick={()=>check('store')}>{t('Open Google Play')}</button></>}
          {results?.pairing&&!results.remote_connected&&<button onClick={()=>pair(host)}>{t('Start pairing')}</button>}
          {adb&&mode!=='adb'&&<button onClick={()=>setMode('adb')}>{t('Use ADB only')}</button>}
          {results?.enabled===false&&adb&&<button onClick={()=>confirm('Enable Remote Service on '+host+'?')&&check('enable')}>{t('Enable Remote Service')}</button>}
        </div>
        {results && <div className="space-y-1">
          <strong className="text-denon-gold">{t(results.hint)}</strong>
          {adb&&<div className="flex flex-wrap gap-2 items-center">
            <button disabled={message===t('Checking…')} onClick={()=>toggleFast(!results.fast_keys)}>
              {t(results.fast_keys?t("Disable fast ADB"):t("Enable fast ADB"))}
            </button>
            {results.fast_keys&&<span>{t(results.fast_ready?t("Ready"):t("Starts on first key"))}</span>}
            <p className="text-denon-muted">{t('Temporary key process on this TV. Stops after two idle minutes.')}</p>
          </div>}
          <p>{t("Remote Service")} {results.version || 'unknown'} · {results.installed===false?'not installed':results.enabled==null?'unverified':results.enabled?'enabled':'disabled'}</p>
          <p>6466 {results.control?'open':'closed'} · 6467 {results.pairing?'open':'closed'} · ADB {results.authorized?'authorized':results.adb_state||'unavailable'}</p>
          <p>Remote v2 · {results.remote_connected?t("Connected"):results.paired?t("Paired"):results.pairing_saved?t("Pairing files saved · waiting for verification"):t("Pairing not confirmed")}</p>
          {results.load&&<p>{t("CPU load · 1 / 5 / 15 min ·")} {results.load.join(' / ')}</p>}
          {results.network&&<p>{Object.entries(results.network).map(([k,v])=>v+' '+k).join(' · ')}</p>}
          {results.memory?.MemTotal && <p>{t("Free")} {results.memory.MemAvailable} / {results.memory.MemTotal} MiB · {Math.floor(Number(results.uptime)/3600)} {t("h uptime")} {results.temperature!=null&&'· '+results.temperature+' °C'}</p>}
          <a download="tv-diagnostics.json" href={'data:application/json,'+encodeURIComponent(JSON.stringify(results,null,2))}>{t('Export report')}</a>
        </div>}
        {adb&&<div className="flex flex-wrap gap-2 items-center">
          {t("Sleep")} {timer&&'at '+timer}
          {[15,30,60,90,0].map(minutes=><button key={minutes} onClick={async()=>{
            const r=await tvFetch('/api/v1/androidtv/adb/timer',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({target:host,minutes})})
            const data=await r.json()
            if(r.ok)updateTimer(data)
            else setMessage(data.detail)
          }}>{minutes?minutes+'m':t("Cancel")}</button>)}
        </div>}
        {adb&&<form className="flex flex-wrap gap-2" onSubmit={async e=>{
          e.preventDefault()
          try{
            const r=await tvFetch('/api/v1/androidtv/adb/open-link',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({target:host,url})})
            setMessage(r.ok?t('Link sent'):(await r.json()).detail)
          }catch{setMessage(t('TV unavailable'))}
        }}><input type="url" required placeholder="https://" value={url} onChange={e=>setUrl(e.target.value)}/><button>{t('Open link on TV')}</button></form>}
        <p role="status">{message}</p>
        <button disabled={active==='Offline'} onClick={()=>setPad(!pad)}>Touchpad</button>
        {pad&&<div className="touch-none select-none rounded-xl bg-denon-surface p-12 text-center" onPointerDown={e=>{start.current=[e.clientX,e.clientY]; e.currentTarget.setPointerCapture(e.pointerId)}} onPointerUp={e=>{
          const x=e.clientX-start.current[0], y=e.clientY-start.current[1]
          send('DPAD_'+(Math.hypot(x,y)<16?'CENTER':Math.abs(x)>Math.abs(y)?x>0?'RIGHT':'LEFT':y>0?'DOWN':'UP'))
        }}>{t('Swipe to move · tap to select')}</div>}
      </>}
    </details>
  </section>
}
