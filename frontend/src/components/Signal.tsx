import {useEffect,useState} from 'react'
import {t} from '../locale'

type Signal = {
  host:string; source?:string; at:number; outputs:string[]|null
  paths:Record<string,[string|null,string|null]>
  audio:Record<string,string>;video:Record<string,string>
  monitor:Record<string,string>;monitor2:Record<string,string>
}
export type SignalProps={host?:string;source?:string;power?:boolean}

export function useSignal({host,source,power}:SignalProps){
  const [data,set]=useState<Signal>()
  const [failed,fail]=useState(false)
  const [cycle,reload]=useState(0)
  useEffect(()=>{
    set(undefined)
    fail(false)
    if(!host||!power)return
    let timer:number
    let controller:AbortController|undefined
    async function read(){
      clearTimeout(timer)
      controller?.abort()
      if(document.hidden){set(undefined);return}
      const request=new AbortController()
      controller=request
      let delay=5000
      try{
        const r=await fetch('/api/v1/receiver/signal',{headers:{'X-Device':host!},signal:AbortSignal.any([request.signal,AbortSignal.timeout(9000)])})
        if(!r.ok)throw Error()
        const value=await r.json()
        if(value.host!==host||value.source!==source||!value.audio||!value.paths)throw Error()
        if(!request.signal.aborted){set(value);fail(false)}
      }catch{delay=15000;if(!request.signal.aborted){set(undefined);fail(true)}}
      finally{if(!request.signal.aborted)timer=window.setTimeout(read,delay)}
    }
    void read()
    document.addEventListener('visibilitychange',read)
    return ()=>{clearTimeout(timer);controller?.abort();document.removeEventListener('visibilitychange',read)}
  },[host,source,power,cycle])
  return {data:data?.host===host&&data?.source===source&&power?data:undefined,failed,refresh:()=>reload(n=>n+1)}
}

export function SignalPanel(props:SignalProps){
  const {data,failed,refresh}=useSignal(props)
  const audio=data?.audio
  return <section className="card lg:col-span-2 space-y-3">
    <div className="flex items-center justify-between gap-2">
      <h2 className="font-semibold">{t('Live signal')} · {props.source}</h2>
      <button className="btn-ghost" onClick={refresh} disabled={!props.power}>{t('Refresh')}</button>
    </div>
    {!data?<p>{t(!props.power?'Standby':failed?'Information unavailable':'Reading receiver…')}</p>:<>
      <div className="flex flex-wrap gap-2 text-sm">
        {[audio?.InputSignal,audio?.Format,audio?.SampleRate,audio?.SoundMode].filter(v=>v&&v!=='Unknown').map((v,i)=>
          <span key={i} className="rounded-lg px-3 py-2 bg-denon-surface text-denon-gold">{v}</span>)}
      </div>
      {Object.keys(data.paths).length>0?<table className="w-full text-sm table-fixed break-words text-left">
        <thead className="text-denon-muted"><tr><th>HDMI</th><th>{t('Input')}</th><th>{t('Output')}</th></tr></thead>
        <tbody>{Object.entries(data.paths).map(([field,[input,output]])=><tr key={field} className="border-t border-denon-border">
          <td className="py-2">{t(field)}</td><td>{input||'—'}</td><td className="text-denon-gold">{output||'—'}</td>
        </tr>)}</tbody>
      </table>:<p className="text-denon-muted">{t('No active HDMI data reported')}</p>}
      <div className="flex flex-wrap gap-3 text-xs">{Object.entries(data.video).filter(([k])=>!data.paths[k]).map(([k,v])=>
        <span key={k}>{k} · {['ALLM','QMS','QFT'].includes(k)?({'0':'—','1':t('On')} as Record<string,string>)[v]||v:v}</span>)}</div>
      {[data.monitor,data.monitor2].map((m,i)=>Object.keys(m).length>0&&<details key={i}>
        <summary>{t('Monitor capabilities')} · {i+1}</summary>
        {Object.entries(m).map(([k,v])=><p className="break-words text-sm" key={k}>{k} · {v}</p>)}
      </details>)}
      <small className="text-denon-muted">{new Date(data.at*1000).toLocaleTimeString()} · {t('Refreshes while visible')}</small>
    </>}
  </section>
}
