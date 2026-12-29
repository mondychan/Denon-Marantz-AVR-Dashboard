import {it,expect} from 'vitest'
import {applyBackup,parseBackup} from './localPreferences'

it('accepts settings for separate receivers, zones, and TV profiles',()=>{
  const data={
    'inputs:192.168.0.4:main':JSON.stringify({CD:{priority:true,order:1}}),
    'inputs:192.168.0.4:zone2':JSON.stringify({CD:{hidden:true}}),
    'tvKeys:192.168.0.2':JSON.stringify(['BACK','GUIDE']),
    'audio:192.168.0.4':JSON.stringify({Night:{dynamic_volume:'LIT',subwoofer_level:48}}),
    'recentApps:192.168.0.2':JSON.stringify([{package:'org.xbmc.kodi',activity:'.Main',name:'Kodi'}])
  }
  expect(Object.fromEntries(parseBackup(JSON.stringify(data)))).toEqual(data)
})

it.each([
  ['startTab','wrong'],['haptics','false'],['tvKeys:192.168.0.1','["BAD"]'],
  ['inputs:192.168.0.1:main','{"CD":{"name":{}}}'],
  ['recentApps:192.168.0.1','{}'],['token','abc'],
  ['audio:192.168.0.1','{"Night":{"subwoofer_level":70}}']
])('rejects invalid %s before writing', (key,value)=>{
  expect(()=>parseBackup(JSON.stringify({language:'cs',[key]:value}))).toThrow()
})

it('restores previous settings after a quota failure',()=>{
  const data=new Map([['language','en']])
  const storage={getItem:(k:string)=>data.get(k)??null,
    setItem:(k:string,v:string)=>{if(k==='repeatSpeed')throw Error('quota');data.set(k,v)},
    removeItem:(k:string)=>data.delete(k)}
  expect(()=>applyBackup(storage,[['language','cs'],['haptics','on'],['repeatSpeed','1']])).toThrow()
  expect([...data]).toEqual([['language','en']])
})
