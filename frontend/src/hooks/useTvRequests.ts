import {useState} from 'react'
import {useTvFetch} from '../components/TvProfiles'

export function useTvRequests(){
  const tvFetch=useTvFetch()
  const [devices, setDevices] = useState<{ name: string; ip: string }[] | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const request = async (path: string, body?: Record<string,unknown>, method = 'POST', options: { trackBusy?: boolean } = {}) => {
    const trackBusy = options.trackBusy !== false
    if (trackBusy) setBusy(path)
    setError(null)
    try {
      const res = await tvFetch(`/api/v1/androidtv${path}`, {
        method,
        signal: AbortSignal.timeout(path==="/key"?4500:20000),
        headers: method === 'POST' ? { 'Content-Type': 'application/json' } : undefined,
        body: method === 'POST' ? JSON.stringify(body || {}) : undefined,
      })
      const data = await res.json().catch(() => ({}))
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`)
      return data
    } catch (err: any) {
      setError(err.name==='TimeoutError'?'No reply. Delivery unknown.':err.message)
      return null
    } finally {
      if (trackBusy) setBusy(null)
    }
  }

  const scan = async () => {
    setBusy('scan')
    setError(null)
    try {
      const res = await tvFetch('/api/v1/androidtv/discover')
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`)
      setDevices(data.devices || [])
      if ((data.devices || []).length === 0) setError('No Android TV devices found.')
    } catch (err: any) {
      setError(err.name==='TimeoutError'?'No reply. Delivery unknown.':err.message)
    } finally {
      setBusy(null)
    }
  }

  return {devices,setDevices,busy,error,request,scan}
}
