import {t} from '../locale'
import {createContext, useCallback, useContext, useState, type ReactNode} from 'react'
import type {ReceiverState} from '../types'

const Profile = createContext('default')

export function useTvFetch() {
  const id = useContext(Profile)
  return useCallback((path:string,init:RequestInit={})=>{
    const headers=new Headers(init.headers)
    headers.set('X-TV-Profile',id)
    return fetch(path,{...init,headers})
  },[id])
}

export default function TvProfiles({state,children}:{state:ReceiverState;children:(s:ReceiverState)=>ReactNode}){
  const [id,select]=useState(()=>sessionStorage.tvProfile||'default')
  const [message,setMessage]=useState('')
  const profiles=state.tv_profiles||{default:{name:'Primary TV',android_tv:state.android_tv,android_adb:state.android_adb}}
  const device=profiles[id]
  function change(key:string){
    sessionStorage.tvProfile=key
    select(key)
    setMessage('')
  }
  async function manage(action:'new'|'rename'|'forget'){
    const name=action==='forget'?'':prompt(t('TV profile name'),action==='new'?'':device?.name)?.trim()
    if(action==='forget'){
      if(!confirm(t('Remove this profile from all browsers and stop its connections?')))return
    }else if(!name)return
    try{
      const response=await fetch('/api/v1/androidtv/profiles'+(action==='forget'?'/'+id:''),action==='forget'?{method:'DELETE'}:{
        method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name,profile:action==='rename'?id:null})
      })
      const data=await response.json()
      if(!response.ok)throw Error(data.detail)
      change(data.id||'default')
    }catch(error){setMessage(String(error))}
  }
  return <>
    <div className="flex flex-wrap gap-2 mb-2 items-center">
      <select aria-label={t("TV profile")} className="flex-1 min-w-0 bg-denon-surface rounded-xl p-3" value={id} onChange={e=>change(e.target.value)}>
        {!device&&<option value={id}>{t('Select TV')}</option>}
        {Object.entries(profiles).map(([key,item])=><option key={key} value={key}>{item.name}</option>)}
      </select>
      <button className="btn-ghost" onClick={()=>manage('new')}>+ TV</button>
      {device&&<button className="btn-ghost" onClick={()=>manage('rename')}>{t('Rename')}</button>}
      {device&&id!=='default'&&<button className="btn-danger" onClick={()=>manage('forget')}>{t('Remove')}</button>}
    </div>
    {message&&<p role="alert">{message}</p>}
    {device&&<Profile.Provider key={id} value={id}>
      {children({...state,android_tv:device.android_tv,android_adb:device.android_adb})}
    </Profile.Provider>}
  </>
}
