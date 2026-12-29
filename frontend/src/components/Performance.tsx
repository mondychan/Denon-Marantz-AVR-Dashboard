import {t} from '../locale'
import {useEffect,useState} from 'react'

type Sample={at:number;cpu:number;memory:number|null;tasks:number;source:string;anon_mib?:number;file_mib?:number;processes?:number;viewers?:number;websockets?:number}
type Report={
  history:Sample[]
  events:{at:number;name:string;count:number}[]
  latency:Record<string,{avg:number;p50:number;p95:number;max:number;samples:number}>
  counts:Record<string,number>
}

function Chart({data,field}:{data:Sample[];field:'cpu'|'memory'}){
  const values=data.map(x=>x[field]??0)
  const max=Math.max(1,...values)
  const points=values.map((v,i)=>[100*i/Math.max(1,values.length-1),30-29*v/max].join(',')).join(' ')
  return <figure className="min-w-0">
    <figcaption>{field==='cpu'?'CPU':'RAM'} · {values[values.length-1]} {field==='cpu'?'%':'MiB'}</figcaption>
    <svg viewBox="0 0 100 32" className="w-full bg-denon-surface rounded-lg" role="img" aria-label={field}>
      <polyline stroke="var(--accent)" strokeWidth="1" fill="none" points={points}/>
    </svg>
    <small>{t('Peak')} {Math.max(0,...values).toFixed(2)}</small>
  </figure>
}

export default function Performance(){
  const [open,setOpen]=useState(false)
  const [data,setData]=useState<Report>()
  const [error,setError]=useState('')
  useEffect(()=>{
    if(!open)return
    const controller=new AbortController()
    async function read(){
      if(document.hidden)return
      try{
        const r=await fetch('/api/v1/metrics/history',{signal:controller.signal})
        if(!r.ok)throw Error()
        setData(await r.json())
        setError('')
      }catch{if(!controller.signal.aborted)setError(t('Metrics unavailable'))}
    }
    void read()
    const timer=setInterval(read,30000)
    document.addEventListener('visibilitychange',read)
    return ()=>{clearInterval(timer);controller.abort();document.removeEventListener('visibilitychange',read)}
  },[open])
  const last=data?.history[data.history.length-1]
  return <details onToggle={e=>setOpen(e.currentTarget.open)}>
    <summary>{t('Performance & events')}</summary>
    {error}
    {data&&<>
      <p>{t('Samples')} · {data.history.length} · {t('Up to 24 h since restart')}</p>
      <div className="grid grid-cols-2 gap-3">
        <Chart data={data.history} field="cpu"/>
        {data.history.some(s=>s.memory!=null)&&<Chart data={data.history} field="memory"/>}
      </div>
      {last&&<p>{last.tasks} {t('async tasks')} · {last.websockets} {t('sockets')} · {last.viewers} {t('video viewers')}</p>}
      {last?.anon_mib!=null&&<p>{last.processes} {t('processes')} · {last.anon_mib} MiB {t('anonymous')} · {last.file_mib} MiB {t('file cache')}</p>}
      <div className="overflow-auto"><table className="w-full text-right text-xs">
        <thead><tr><th className="text-left">{t('Time (ms)')}</th><th>{t('Avg')}</th><th>P50</th><th>P95</th><th>Max</th></tr></thead>
        <tbody>{Object.entries(data.latency).map(([name,value])=><tr key={name}>
          <td className="text-left py-1">{name.replace(/_/g,' ')}</td>
          <td>{value.avg}</td><td>{value.p50}</td><td>{value.p95}</td><td>{value.max}</td></tr>)}</tbody>
      </table></div>
      <p>{t('Key times measure dispatch, not playback or screen response.')}</p>
      <div className="max-h-44 overflow-auto">{data.events.map((row,i)=><p key={i}>
        {new Date(row.at*1000).toLocaleTimeString()} · {row.name} ×{row.count}
      </p>)}</div>
      <button onClick={()=>{
        const link=document.createElement('a')
        link.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}))
        link.download='dashboard-metrics.json'
        link.click()
        setTimeout(()=>URL.revokeObjectURL(link.href),1000)
      }}>{t('Export measurements')}</button>
    </>}
  </details>
}
