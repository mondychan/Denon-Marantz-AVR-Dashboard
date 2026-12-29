import { useEffect, useRef, useState, useCallback } from 'react'
import { DEMO_MODE, DEMO_STATE, applyDemoCommand } from '../demoData'
import type { ReceiverState, SendCommandFn } from '../types'

const RECONNECT_DELAY = 800

export function useWebSocket(): {
  state: ReceiverState | null
  wsConnected: boolean
  sendCommand: SendCommandFn
  patchState: (patch: Partial<ReceiverState>) => void
} {
  const [state, setState] = useState<ReceiverState | null>(DEMO_MODE ? DEMO_STATE : null)
  const [wsConnected, setWsConnected] = useState(DEMO_MODE)
  const wsRef = useRef<WebSocket | null>(null)
  const reconnectTimer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const lastJsonRef = useRef<string | null>(null)

  const sequence=useRef(0)
  const pending=useRef(new Map<number,ReturnType<typeof setTimeout>>())
  const retries = useRef(0)
  const target = useRef<string | undefined>(undefined)
  const connect = useCallback(() => {
    if (reconnectTimer.current) clearTimeout(reconnectTimer.current)
    if (wsRef.current) return
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    const host = window.location.host
    const url = `${proto}//${host}/api/v1/ws`

    const ws = new WebSocket(url)
    wsRef.current = ws

    ws.onopen = () => {
      if(wsRef.current!==ws) return
      retries.current=0
      lastJsonRef.current=null
      setWsConnected(true)
      if (reconnectTimer.current) {
        clearTimeout(reconnectTimer.current)
        reconnectTimer.current = null
      }
    }

    ws.onmessage = (e: MessageEvent<string>) => {
      try {
        if (wsRef.current===ws && e.data !== lastJsonRef.current) {
          const value = JSON.parse(e.data)
          if (value.event) {
            if(value.event==='command'){
              clearTimeout(pending.current.get(value.id))
              pending.current.delete(value.id)
            }
            if(value.error) window.dispatchEvent(new CustomEvent('dashboard-error',{detail:value.error}))
            return
          }
          if(value.schema_version!=null&&value.schema_version!==1){
            window.dispatchEvent(new CustomEvent('dashboard-error',{detail:'Update the dashboard by reloading this tab.'}))
            ws.close(4002)
            return
          }
          target.current = value.receiver_ip
          lastJsonRef.current = e.data
          setState(value as ReceiverState)
        }
      } catch { /* ignore malformed frames */ }
    }

    ws.onclose = () => {
      if(wsRef.current!==ws) return
      setWsConnected(false)
      wsRef.current = null
      reconnectTimer.current = setTimeout(connect, Math.min(30000, RECONNECT_DELAY * 2 ** Math.min(retries.current++,6)) + Math.random()*300)
    }

    ws.onerror = () => { ws.close() }
  }, [])

  useEffect(() => {
    if (DEMO_MODE) return
    const resume=()=>{
      if(document.hidden) {
        wsRef.current?.close()
        wsRef.current=null
        setWsConnected(false)
        if(reconnectTimer.current) clearTimeout(reconnectTimer.current)
        return
      }
      const old=wsRef.current
      wsRef.current=null
      old?.close()
      connect()
    }
    window.addEventListener('pageshow',resume)
    window.addEventListener('online',resume)
    document.addEventListener('visibilitychange',resume)
    connect()
    return () => {
      window.removeEventListener('pageshow',resume)
      pending.current.forEach(clearTimeout)
      pending.current.clear()
      window.removeEventListener('online',resume)
      document.removeEventListener('visibilitychange',resume)
      wsRef.current?.close()
      wsRef.current=null
      if (reconnectTimer.current) clearTimeout(reconnectTimer.current)
    }
  }, [connect])

  const sendCommand = useCallback<SendCommandFn>((command) => {
    if (DEMO_MODE) {
      setState(prev => prev ? applyDemoCommand(prev, command) : prev)
      return
    }
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      const id=++sequence.current
      pending.current.set(id,setTimeout(()=>{
        pending.current.delete(id)
        window.dispatchEvent(new CustomEvent('dashboard-error',{detail:'Delivery unknown. Check receiver status.'}))
      },5000))
      wsRef.current.send(JSON.stringify({ command, target:target.current, id }))
    } else window.dispatchEvent(new CustomEvent('dashboard-error',{detail:'Disconnected. Command not sent.'}))
  }, [])

  const patchState = useCallback((patch: Partial<ReceiverState>) => {
    if (!DEMO_MODE) return
    setState(prev => prev ? { ...prev, ...patch } : prev)
  }, [])

  return { state, wsConnected, sendCommand, patchState }
}
