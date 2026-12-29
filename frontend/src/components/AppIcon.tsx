import {useEffect,useState} from 'react'
import {useTvFetch} from './TvProfiles'

export function useIcons(host:string|undefined,apps:{package:string}[]){
  const tvFetch=useTvFetch()
  const [images,set]=useState<Record<string,string>>({})
  useEffect(()=>{
    set({})
    if(!host||!apps.length)return
    const controller=new AbortController()
    async function read(){
      for(let i=0;i<apps.length&&!controller.signal.aborted;i+=32){
        const r=await tvFetch('/api/v1/androidtv/adb/apps/icons',{
          method:'POST',headers:{'Content-Type':'application/json','X-Device':host!},
          signal:controller.signal,body:JSON.stringify({target:host,packages:apps.slice(i,i+32).map(a=>a.package)})
        })
        if(!r.ok)return
        const data=await r.json()
        if(!controller.signal.aborted)set(prev=>({...prev,...data.icons}))
      }
    }
    void read().catch(()=>{})
    return ()=>controller.abort()
  },[host,apps,tvFetch])
  return images
}

export function AppIcon({src,name}:{src?:string;name:string}){
  const [bad,fail]=useState<string>()
  return src?.startsWith('data:image/png;base64,')&&bad!==src
    ? <img alt="" width="36" height="36" className="shrink-0 rounded-lg" src={src} onError={()=>fail(src)}/>
    : <span aria-hidden className="inline-grid place-items-center w-9 h-9 shrink-0 rounded-lg bg-denon-surface text-denon-gold font-bold">{name.slice(0,2).toUpperCase()}</span>
}
