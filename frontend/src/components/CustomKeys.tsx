import {t} from '../locale'
import {useState} from 'react'

import type {components} from '../api.generated'
export type Key=components['schemas']['AndroidTvKeyRequest']['key']
export const choices='SEARCH GUIDE INFO SETTINGS APP_SWITCH CAPTIONS MEDIA_FAST_FORWARD MEDIA_REWIND MEDIA_STOP MEDIA_PLAY MEDIA_PAUSE DEL ENTER CHANNEL_UP CHANNEL_DOWN MENU HOME BACK 0 1 2 3 4 5 6 7 8 9'.split(' ')
export function parseKeys(raw:string|null):Key[]{
  try {
    const keys:unknown=JSON.parse(raw||'[]')
    return Array.isArray(keys)?Array.from(new Set<Key>(keys.filter(key=>choices.includes(key)))):[]
  } catch{return []}
}
export default function CustomKeys({host,disabled,send}:{host:string;disabled:boolean;send:(key:string,label:string)=>unknown}){
  const storage='tvKeys:'+host
  const [keys,setKeys]=useState<string[]>(()=>parseKeys(localStorage.getItem(storage)))
  function update(next:string[]){
    setKeys(next)
    localStorage.setItem(storage,JSON.stringify(next))
  }
  return <section className="toolbox">
    <div className="flex flex-wrap gap-2">
      {keys.map(k=><button key={k} disabled={disabled} onClick={()=>send(k,k)}>{k.replace(/_/g,' ')}</button>)}
    </div>
    <details><summary>{t('Edit quick keys')}</summary>
      <select aria-label={t("Add key")} value="" onChange={e=>update([...keys,e.target.value])}>
        <option value="" disabled>{t('Add a key')}</option>
        {choices.filter(k=>!keys.includes(k)).map(k=><option key={k} value={k}>{k}</option>)}
      </select>
      {keys.map((k,i)=><div className="flex gap-2 items-center" key={k}>
        <span className="flex-1">{k}</span>
        <button disabled={!i} aria-label={'Move up '+k} onClick={()=>{const copy=[...keys];copy.splice(i,1);copy.splice(i-1,0,k);update(copy)}}>↑</button>
        <button onClick={()=>update(keys.filter(key=>key!==k))}>{t('Hide')}</button>
      </div>)}
    </details>
  </section>
}
