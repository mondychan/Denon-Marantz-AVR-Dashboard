import {t} from '../locale'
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
    let idle: ReturnType<typeof setTimeout> | undefined
    let drain: ReturnType<typeof setTimeout> | undefined
    let source:MediaSource|undefined
    // Android screenrecord may send just one frame until the next key.
    // End the buffered range so Chrome displays it. The next append reopens MSE.
    function onReady(_reset?:boolean, media?:MediaSource){
      source=media
    }
    function finishBurst(){
      if(abort.signal.aborted || source?.readyState!=='open')return
      const buffer=source.sourceBuffers[0]
      if(!buffer)return
      if(buffer.updating){
        drain=setTimeout(finishBurst,80)
        return
      }
      if(!buffer.buffered.length)return
      const end=buffer.buffered.end(buffer.buffered.length-1)
      source.endOfStream()
      if(node.paused || node.ended){
        node.currentTime=Math.max(0,end-0.04)
        void node.play().catch(()=>{})
      }
    }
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
        const stream=new JMuxer({node,mode:'video',flushingTime:100,maxDelay:600,readFpsFromTrack:true,fps:30,onReady})
        muxer=stream
        const r=await tvFetch('/api/v1/androidtv/adb/video?target='+encodeURIComponent(host)+'&height='+height,{signal:abort.signal,cache:'no-store'})
        if(!r.ok||!r.body)throw Error('Preview unavailable')
        const reader=r.body.getReader()
        while(!abort.signal.aborted){
          const chunk=await reader.read()
          if(chunk.done || abort.signal.aborted)break
          clearTimeout(idle)
          clearTimeout(drain)
          const resume=node.ended
          stream.feed({video:chunk.value})
          if(resume && source){
            const buffer=source.sourceBuffers[0]
            buffer?.addEventListener('updateend',()=>{
              if(abort.signal.aborted || !buffer.buffered.length)return
              node.currentTime=Math.max(0, buffer.buffered.end(buffer.buffered.length-1)-0.04)
              void node.play().catch(()=>{})
            },{once:true,signal:abort.signal})
          }
          idle=setTimeout(()=>{
            if(abort.signal.aborted)return
            // JMuxer 2.1 holds the trailing NAL until another start code.
            const tail={video:new Uint8Array(0),duration:40,isLastVideoFrameComplete:true}
            stream.feed(tail)
            drain=setTimeout(finishBurst,200)
          },350)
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
    return ()=>{clearTimeout(idle);clearTimeout(drain);clearTimeout(timeout);document.removeEventListener('visibilitychange',stop);abort.abort();muxer?.destroy()}
  },[host,playing,height,tvFetch,continuous,cycle])
  return <section className="toolbox">
    <select aria-label={t("Video resolution")} disabled={playing} value={height} onChange={e=>setHeight(e.target.value)}>
      {['360','540','720'].map(h=><option key={h} value={h}>{h}p</option>)}
    </select>
    <label><input disabled={playing} type="checkbox" checked={continuous} onChange={e=>repeat(e.target.checked)}/> {t("Renew while visible")}</label>
    <button onClick={()=>{setStatus('');setPlaying(!playing)}}>{playing?t("Stop video"):continuous?t("Start video"):t("H.264 preview · 2 min")}</button>
    <p className="text-denon-muted">{t(status||'Experimental · requires screenrecord on Android TV')}</p>
    {playing&&<video key={cycle} className="w-full aspect-video rounded-xl" ref={video} autoPlay muted playsInline controls/>}
  </section>
}
