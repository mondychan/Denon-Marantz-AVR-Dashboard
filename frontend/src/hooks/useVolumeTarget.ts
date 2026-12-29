import {useEffect,useRef,useState} from 'react'
import type {PostFn} from '../types'

/** One outstanding absolute value and at most one newer target per slider. */
export function useVolumeTarget(volume:number|null|undefined,post:PostFn,path:string){
  const [target,setTarget]=useState<number|null>(null)
  const [error,setError]=useState('')
  const reported=useRef(volume)
  const next=useRef<number|null>(null)
  const sending=useRef(false)
  const due=useRef<ReturnType<typeof setTimeout>|undefined>(undefined)
  const expiry=useRef<ReturnType<typeof setTimeout>|undefined>(undefined)
  const generation=useRef(0)

  function clear(){
    generation.current++
    clearTimeout(due.current)
    clearTimeout(expiry.current)
    next.current=null
    sending.current=false
    setTarget(null)
  }
  useEffect(()=>{
    function hide(){if(document.hidden)clear()}
    window.addEventListener('offline',clear)
    document.addEventListener('visibilitychange',hide)
    return ()=>{
      clear()
      window.removeEventListener('offline',clear)
      document.removeEventListener('visibilitychange',hide)
    }
  },[post,path])

  useEffect(()=>{
    reported.current=volume
    if(target===volume&&next.current===null&&!sending.current){
      clearTimeout(expiry.current)
      setTarget(null)
    }
  },[volume,target])

  async function flush(){
    if(sending.current||next.current===null)return
    if(document.hidden||!navigator.onLine){clear();return}
    const level=next.current
    next.current=null
    const id=generation.current
    sending.current=true
    const response=await post(path,{level})
    if(id!==generation.current)return
    sending.current=false
    if(!response.ok){
      clear()
      setError('Volume not confirmed')
      return
    }
    if(next.current!==null){void flush();return}
    if(reported.current===level)clear()
  }

  function change(e:React.ChangeEvent<HTMLInputElement>){
    const value=e.target.valueAsNumber
    next.current=value
    setTarget(value)
    setError('')
    clearTimeout(due.current)
    clearTimeout(expiry.current)
    due.current=setTimeout(flush,150)
    expiry.current=setTimeout(()=>{clear();setError('Volume not confirmed')},3500)
  }
  return {value:target??volume,change,flush,notice:error||(target!==null?'Waiting for receiver…':'')}
}
