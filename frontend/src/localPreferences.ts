import {validLayout} from './components/ButtonLayout'
import {parseKeys} from './components/CustomKeys'

export const allowed=/^(buttons:(tv|main|zone2|zone3|media_main|media_zone2|power_main|power_zone2|power_zone3|multeq|dynVol|eq|eco|cycle|overlay|quick|timer):[\da-f.:]+|language|tvKeys:[\da-f.:]+|startTab|haptics|repeatSpeed|audio:[\da-f.:]+|controlMode:[\da-f.:]+|inputs:[\da-f.:]+:(main|zone2)|radioStars:[\da-f.:]+|recentApps:[\da-f.:]+)$/
const options:Record<string,string[]>={
  language:['cs','en'],startTab:['main','zone2','androidtv'],haptics:['on','off'],
  repeatSpeed:['1.5','1','0.75'],controlMode:['auto','remote','adb']
}
function record(v:unknown):v is Record<string,unknown>{
  return !!v && typeof v==='object' && !Array.isArray(v)
}
function valid(key:string,raw:string){
  const kind=key.split(':')[0]
  if(options[kind])return options[kind].includes(raw)
  const data:unknown=JSON.parse(raw)
  if(kind==='buttons')return validLayout(data)
  if(kind==='tvKeys')return Array.isArray(data)&&parseKeys(raw).length===data.length
  if(kind==='recentApps')return Array.isArray(data)&&data.length<=6&&data.every(app=>
    record(app)&&typeof app.name==='string'&&typeof app.package==='string'&&
    /^[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)+$/.test(app.package)&&
    (app.activity==null||typeof app.activity==='string'&&/^[\w.$]+$/.test(app.activity)))
  return record(data)&&Object.entries(data).every(([id,item])=>{
    if(!record(item)||!id)return false
    if(kind==='inputs')return Object.entries(item).every(([field,value])=>{
      if(field==='hidden'||field==='priority')return typeof value==='boolean'
      if(field==='order')return typeof value==='number'&&Number.isSafeInteger(value)&&value>=0
      return field==='name'&&typeof value==='string'&&value.length<=32
    })
    if(kind==='audio')return Object.entries(item).every(([field,value])=>{
      if(value===null)return true
      if(field==='dynamic_eq')return typeof value==='boolean'
      if(field==='dynamic_volume')return typeof value==='string'&&['OFF','LIT','MED','HEV'].includes(value)
      if(field==='multeq')return typeof value==='string'&&['AUDYSSEY','BYP.LR','FLAT','MANUAL','OFF'].includes(value)
      return field==='subwoofer_level'&&typeof value==='number'&&Number.isInteger(value)&&value>=38&&value<=62
    })
    return kind==='radioStars'&&typeof item.name==='string'&&item.mid===id&&
      (item.cid==null||typeof item.cid==='string')&&item.playable==='yes'
  })
}

export function parseBackup(raw:string):[string,string][]{
  const data:unknown=JSON.parse(raw)
  if(!record(data))throw Error()
  return Object.entries(data).map(([key,v])=>{
    if(!allowed.test(key)||typeof v!=='string'||!valid(key,v))throw Error()
    return [key,v]
  })
}

export function applyBackup(storage:Pick<Storage,'getItem'|'setItem'|'removeItem'>, entries:[string,string][]){
  const previous=new Map<string,string|null>()
  try{
    for(const [key,value] of entries){
      const old=storage.getItem(key)
      storage.setItem(key,value)
      previous.set(key,old)
    }
  }catch(error){
    for(const [key,value] of [...previous].reverse()){
      if(value===null)storage.removeItem(key)
      else storage.setItem(key,value)
    }
    throw error
  }
}
