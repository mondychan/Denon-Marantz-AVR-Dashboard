import {useTvFetch} from './TvProfiles'
import { useState, useRef, useEffect } from 'react'

export default function VideoPreview({host,fallback}:{host:string;fallback:()=>void}) {
  const tvFetch=useTvFetch()
  const [height,setHeight]=useState("540")
  const [continuous,repeat]=useState(false)
  const [cycle,restart]=useState(0)
  const [playing,setPlaying]=useState(false)
  const [status,setStatus]=useState('')
  const video=useRef<HTMLVideoElement>(null)
  useEffect(()=>{
    if(!playing||!video.current)return
    const node=video.current
    const start=performance.now()
    const abort=new AbortController()
    let muxer: {destroy:()=>void}|undefined
    const stop=()=>{if(document.hidden)setPlaying(false)}
    document.addEventListener('visibilitychange',stop)
    const timeout=setTimeout(()=>{
      if(node.readyState<2){setPlaying(false);setStatus('No H.264 frames. Loading screenshot.');fallback()}
    },12000)
    async function run(){
      try{
        const {default:JMuxer}=await import('jmuxer')
        if(abort.signal.aborted)return
        const stream=new JMuxer({node,mode:'video',flushingTime:100,maxDelay:600,readFpsFromTrack:true,fps:30})
        muxer=stream
        const r=await tvFetch('/api/v1/androidtv/adb/video?target='+encodeURIComponent(host)+'&height='+height,{signal:abort.signal,cache:'no-store'})
        if(!r.ok||!r.body)throw Error('Preview unavailable')
        const reader=r.body.getReader()
        while(!abort.signal.aborted){
          const chunk=await reader.read()
          if(chunk.done)break
          stream.feed({video:chunk.value})
        }
        if(abort.signal.aborted)return
        if(continuous&&performance.now()-start>100000&&node.readyState>=2&&!document.hidden){
          restart(n=>n+1)
          return
        }
        if(node.readyState<2||performance.now()-start<100000){
          fallback()
          setStatus('Video interrupted. Loading screenshot.')
        }else setStatus('Preview ended')
        setPlaying(false)
      }catch{if(!abort.signal.aborted){setPlaying(false);setStatus('Preview unavailable. Loading screenshot.');fallback()}}

    }
    void run()
    return ()=>{clearTimeout(timeout);document.removeEventListener('visibilitychange',stop);abort.abort();muxer?.destroy()}
  },[host,playing,height,tvFetch,continuous,cycle])
  return <section className="toolbox">
    <select aria-label="Video resolution" disabled={playing} value={height} onChange={e=>setHeight(e.target.value)}>
      {['360','540','720'].map(h=><option key={h} value={h}>{h}p</option>)}
    </select>
    <label><input disabled={playing} type="checkbox" checked={continuous} onChange={e=>repeat(e.target.checked)}/> Renew while visible</label>
    <button onClick={()=>{setStatus('');setPlaying(!playing)}}>{playing?'Stop video':continuous?'Start video':'H.264 preview · 2 min'}</button>
    <p className="text-denon-muted">{status||'Experimental · requires screenrecord on Android TV'}</p>
    {playing&&<video key={cycle} className="w-full aspect-video rounded-xl" ref={video} autoPlay muted playsInline controls/>}
  </section>
}
