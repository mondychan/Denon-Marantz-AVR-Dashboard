import {ButtonLayout} from './ButtonLayout'
import {t} from '../locale'
import { useState } from 'react'
import type {ReceiverState,PostFn} from '../types'

type Fields=Record<string,string>
interface Details {
  host:string
  unavailable:string[]
  signal?:Record<string,Fields>
  names?:string[]
  distances?:Fields
  sizes?:Fields
  crossovers?:Fields
  delay?:Fields
  preset?:string
  audyssey?:Fields
}
type AudioProfile = Pick<ReceiverState,'dynamic_eq'|'dynamic_volume'|'multeq'|'subwoofer_level'>
export default function ReceiverTools({state,post}:{state:ReceiverState;post:PostFn}) {
  const storage='audio:'+state.receiver_ip
  const [profiles,setProfiles]=useState<Record<string,AudioProfile>>(()=>JSON.parse(localStorage.getItem(storage)||'{}'))
  const [name,setName]=useState('')
  const [status,setStatus]=useState('')
  const [previous,setPrevious]=useState<AudioProfile>()
  const [busy,setBusy]=useState(false)
  const {dynamic_eq,dynamic_volume,multeq,subwoofer_level}=state
  const current={dynamic_eq,dynamic_volume,multeq,subwoofer_level}
  function save(key:string,remove=false) {
    const next={...profiles}
    if(remove) delete next[key]
    else next[key]=current
    localStorage.setItem(storage,JSON.stringify(next))
    setProfiles(next)
    setName('')
  }
  async function apply(data:AudioProfile) {
    setPrevious(current)
    setBusy(true)
    const actions:[string,Record<string,unknown>][]=[]
    if(data.multeq) actions.push(['/multeq',{mode:data.multeq}])
    if(data.dynamic_eq!=null) actions.push(['/dynamic-eq',{enabled:data.dynamic_eq}])
    if(data.dynamic_volume) actions.push(['/dynamic-volume',{mode:data.dynamic_volume}])
    if(data.subwoofer_level!=null) actions.push(['/subwoofer-level',{level:data.subwoofer_level}])
    try {
      for(const [path,body] of actions){
        setStatus(path.slice(1))
        if(!(await post(path,body)).ok){setStatus('Stopped at '+path.slice(1));return}
      }
      setStatus(actions.length?t("Audio settings sent"):t("No settings available"))
    } finally {setBusy(false)}
  }
  async function command(command:string) {
    const result=await post('/command',{command})
    setStatus(result.ok?'Sent · '+command:t("Command failed"))
  }
  const [info,setInfo]=useState<Details>()
  async function load(toggle=false) {
    setBusy(true)
    setStatus('Reading receiver…')
    try {
      if(toggle&&!(await post('/receiver/lip-sync',{enabled:info?.delay?.AutoLipSync==='2'})).ok)throw Error('Lip Sync not confirmed')
      const response=await fetch('/api/v1/receiver/info?refresh=true')
      if(!response.ok)throw Error('Information unavailable')
      const data:Details=await response.json()
      if(data.host!==state.receiver_ip)throw Error('Receiver changed')
      setInfo(data)
      setStatus(data.unavailable.length?'Unavailable · '+data.unavailable.join(', '):'')
    } catch(error){setStatus(String(error))}finally{setBusy(false)}
  }
  const extended=state.extended||{}
  return <section className="card toolbox lg:col-span-2">
    <strong>Receiver · {state.receiver_ip}</strong>
    <p>{[state.source_name,state.sound_decoder,state.surround_mode,state.stream_quality].filter(Boolean).join(' · ')}</p>
    <details open>
      <summary>{t('Audio profiles')}</summary>
      <div className="flex flex-wrap gap-2">
        <input placeholder={t("Profile name")} maxLength={36} value={name} onChange={e=>setName(e.target.value)}/>
        <button disabled={!name.trim()||!state.power} onClick={()=>save(name.trim())}>{t('Save current')}</button>
        <button disabled={busy||!state.power||!dynamic_volume} onClick={()=>apply({dynamic_volume:'LIT',subwoofer_level:subwoofer_level==null?undefined:Math.max(38,subwoofer_level-3)})}>{t("Night · −3 dB sub")}</button>
        {previous&&<button disabled={busy||!state.power} onClick={()=>apply(previous)}>{t('Restore previous')}</button>}
      </div>
      {Object.entries(profiles).map(([key,data])=><div key={key} className="flex justify-between gap-2"><button disabled={busy||!state.power} onClick={()=>apply(data)}>{key}</button><button onClick={()=>confirm('Forget '+key+'?')&&save(key,true)}>{t("Forget")}</button></div>)}
      <p className="text-denon-muted">{t("MultEQ, Dynamic EQ, Dynamic Volume and sub level only. Master volume stays unchanged.")}</p>
    </details>
    <details><summary>{t('Signal, HDMI & speaker configuration')}</summary>
      <button disabled={busy} onClick={()=>load()}>{t('Read receiver')}</button>
      {info&&<>
        {info.preset&&<p>{t("Speaker preset")} {info.preset}</p>}
        {Object.entries({...info.signal,Distances:info.distances,Speakers:info.sizes,Crossovers:info.crossovers,Delay:info.delay,Audyssey:info.audyssey}).map(([group,items])=>
          items&&Object.keys(items).length>0&&<div key={group}><strong>{group}</strong>
          {Object.entries(items).map(([field,text])=><p className="break-words" key={field}>{field} · {text}</p>)}</div>)}
        {['1','2'].includes(info.delay?.AutoLipSync||'')&&<button disabled={busy||!state.power} onClick={()=>load(true)}>
          {info.delay?.AutoLipSync==='1'?t("Disable"):t("Enable")} Auto Lip Sync</button>}
      </>}
    </details>
    <details><summary>{t('Receiver options')}</summary>
      <p>{t("Quick Select can recall the receiver’s stored volume and source.")}</p>
      <ButtonLayout storage={'buttons:quick:'+state.receiver_ip} title="Quick Select buttons" keys={['qs1','qs2','qs3','qs4']} labels={[1,2,3,4].map(n=>info?.names?.[n-1]||'QS '+n)} original="flex flex-wrap gap-2">{[1,2,3,4].map(n=><button key={n} disabled={!state.power} onClick={()=>confirm('Recall Quick Select '+n+' on '+state.receiver_ip+' including volume?')&&command('MSQUICK'+n)}>{info?.names?.[n-1]||'QS '+n}</button>)}</ButtonLayout>
      {state.ref_level_offset!=null&&<label>{t("Reference offset")} <select value={state.ref_level_offset} onChange={e=>command('PSREFLEV '+e.target.value.padStart(2,'0'))}>{[0,5,10,15].map(n=><option key={n} value={n}>{n} dB</option>)}</select></label>}
      {Object.entries(extended).filter(([key])=>!key.startsWith('Zone 3')).map(([key,value])=><div key={key}>
        <strong>{key} · {value}</strong>
        {['PSCINEMA EQ','PSLFC','PSDEH','SPPR'].includes(key) && (key==='SPPR'||(key!=='PSDEH'&&['ON','OFF'].includes(value))||(key==='PSDEH'&&value==='ON'))&&
          (key==='SPPR'?['1','2']:['ON','OFF']).map(v=><button key={v} onClick={()=>command(key+' '+v)}>{v}</button>)}
        {key==='PSDEH'&&['LOW','MID','HIGH','OFF'].includes(value)&&['OFF','LOW','MID','HIGH'].map(level=>
          <button key={level} disabled={!state.power||level===value} onClick={()=>command('PSDEH '+level)}>{level}</button>)}
        {key==='PSLFCAMT'&&<select aria-label={t("Containment amount")} value={Number(value)} onChange={e=>command('PSLFCAMT '+e.target.value.padStart(2,'0'))}>
          {Array.from({length:7},(_,i)=><option key={i} value={i+1}>{i+1}</option>)}</select>}
        {key==='PSDELAY'&&<input type="number" aria-label={t("Audio delay in ms")} defaultValue={Number(value)} min="0" max="500" onBlur={e=>{if(e.target.value&&e.target.checkValidity()&&Number(value)!==Number(e.target.value)) command('PSDELAY '+e.target.value.padStart(3,'0'))}}/>}
      </div>)}
      <button onClick={()=>post('/refresh')}>{t("Refresh supported settings")}</button>
    </details>
    <p role="status">{status}</p>
  </section>
}
