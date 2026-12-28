import { useState, useRef, useEffect } from 'react'

type Report = {
  control: boolean; pairing: boolean; authorized: boolean; enabled: boolean | null
  version?: string; hint: string; temperature?: number; uptime?: string
  memory?: { MemTotal?: number; MemAvailable?: number }
}
type Props = {
  host: string; mode: string; setMode: (m:string)=>void; active: string
  connect: (host:string)=>unknown; send: (key:string)=>unknown; adb: boolean
}

export default function TvTools({ host, mode, setMode, active, connect, send, adb }:Props) {
  const [timer,setTimer]=useState('')
  function updateTimer(data:{timer?:[string,number]}){
    setTimer(data.timer?.[0]===host?new Date(data.timer[1]*1000).toLocaleTimeString():'')
  }
  useEffect(()=>{
    if(!adb)return
    fetch('/api/v1/androidtv/adb/timer').then(r=>r.json()).then(updateTimer).catch(()=>{})
  },[host,adb])
  const [results, setResults] = useState<Report>()
  const [url,setUrl]=useState('')
  const [label, setLabel] = useState('')
  const [message,setMessage] = useState('')
  const [saved,setSaved] = useState<Record<string,string>>(()=>JSON.parse(localStorage.tvProfiles || '{}'))
  const [pad,setPad] = useState(false)
  const start = useRef([0,0])
  function save(remove=false) {
    const next = {...saved}
    if(remove) delete next[host]
    else next[host]=label.trim() || host
    localStorage.tvProfiles=JSON.stringify(next)
    setSaved(next)
  }
  async function check(action?:string) {
    setMessage('Checking…')
    try {
      const r=await fetch('/api/v1/androidtv/'+(action?'adb/service':'diagnostics?target='+encodeURIComponent(host)),action?{
        method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({target:host,action})
      }:{})
      const data=await r.json()
      if(!r.ok) throw Error(data.detail)
      if(!action) setResults(data)
      setMessage(action?'Sent to '+host:'')
    } catch(e) {setMessage(String(e))}
  }
  return <section className="toolbox">
    <div className="flex items-center gap-2">
      <strong className="flex-1 truncate">{saved[host] || host || 'Android TV'}</strong>
      <span className={active==='Offline'?'text-denon-muted':'text-denon-green'}>{active}</span>
      <select aria-label="Control transport" value={mode} onChange={e=>setMode(e.target.value)}>
        <option value="auto">Auto</option><option value="remote">Remote only</option><option value="adb">ADB only</option>
      </select>
    </div>
    <details>
      <summary>TV profiles &amp; diagnostics</summary>
      <div className="flex flex-wrap gap-2">
        {Object.entries(saved).map(([ip,name])=><button key={ip} disabled={ip===host} onClick={()=>confirm('Switch dashboard TV to '+ip+'?')&&connect(ip)}>{name} · {ip}</button>)}
      </div>
      {host && <>
        <div className="flex flex-wrap gap-2"><input maxLength={42} value={label} onChange={e=>setLabel(e.target.value)} placeholder="Room or TV name"/>
          <button onClick={()=>save()}>Save TV</button>{saved[host]&&<button onClick={()=>save(true)}>Forget label</button>}</div>
        <div className="flex flex-wrap gap-2">
          <button onClick={()=>check()}>Run diagnostics</button><button onClick={()=>connect(host)}>Reconnect</button>
          {adb&&<><button onClick={()=>check('wake')}>Wake TV</button><button onClick={()=>check('store')}>Open Google Play</button></>}
          {results?.enabled===false&&adb&&<button onClick={()=>confirm('Enable Remote Service on '+host+'?')&&check('enable')}>Enable Remote Service</button>}
        </div>
        {results && <div className="space-y-1">
          <strong className="text-denon-gold">{results.hint}</strong>
          <p>Remote Service {results.version || 'unknown'} · {results.enabled==null?'unverified':results.enabled?'enabled':'disabled'}</p>
          <p>6466 {results.control?'open':'closed'} · 6467 {results.pairing?'open':'closed'} · ADB {results.authorized?'authorized':'unavailable'}</p>
          {results.memory?.MemTotal && <p>Free {results.memory.MemAvailable} / {results.memory.MemTotal} MiB · {Math.floor(Number(results.uptime)/3600)} h uptime {results.temperature!=null&&'· '+results.temperature+' °C'}</p>}
          <a download="tv-diagnostics.json" href={'data:application/json,'+encodeURIComponent(JSON.stringify(results,null,2))}>Export report</a>
        </div>}
        {adb&&<div className="flex flex-wrap gap-2 items-center">
          Sleep {timer&&'at '+timer}
          {[15,30,60,90,0].map(minutes=><button key={minutes} onClick={async()=>{
            const r=await fetch('/api/v1/androidtv/adb/timer',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({target:host,minutes})})
            const data=await r.json()
            if(r.ok)updateTimer(data)
            else setMessage(data.detail)
          }}>{minutes?minutes+'m':'Cancel'}</button>)}
        </div>}
        {adb&&<form className="flex flex-wrap gap-2" onSubmit={async e=>{
          e.preventDefault()
          try{
            const r=await fetch('/api/v1/androidtv/adb/open-link',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({target:host,url})})
            setMessage(r.ok?'Link sent':(await r.json()).detail)
          }catch{setMessage('TV unavailable')}
        }}><input type="url" required placeholder="https://" value={url} onChange={e=>setUrl(e.target.value)}/><button>Open link on TV</button></form>}
        <p role="status">{message}</p>
        <button disabled={active==='Offline'} onClick={()=>setPad(!pad)}>Touchpad</button>
        {pad&&<div className="touch-none select-none rounded-xl bg-denon-surface p-12 text-center" onPointerDown={e=>{start.current=[e.clientX,e.clientY]; e.currentTarget.setPointerCapture(e.pointerId)}} onPointerUp={e=>{
          const x=e.clientX-start.current[0], y=e.clientY-start.current[1]
          send('DPAD_'+(Math.hypot(x,y)<16?'CENTER':Math.abs(x)>Math.abs(y)?x>0?'RIGHT':'LEFT':y>0?'DOWN':'UP'))
        }}>Swipe to move · tap to select</div>}
      </>}
    </details>
  </section>
}
