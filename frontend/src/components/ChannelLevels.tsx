import {useSignal,type SignalProps} from './Signal'
import {t} from '../locale'
import { useEffect, useState, useRef, useCallback } from 'react'
import type { PostFn } from '../types'

interface Props extends SignalProps {
  channels: Record<string, number>
  channelNames: Record<string, string>
  sendCommand: (command: string) => void
  post: PostFn
  calibration?: Record<string, number>
}

const CHANNEL_ORDER = ['FL', 'FR', 'C', 'SW', 'SW2', 'SL', 'SR', 'SBL', 'SBR', 'SB',
  'FHL', 'FHR', 'FWL', 'FWR', 'TFL', 'TFR', 'TML', 'TMR', 'TRL', 'TRR']

export default function ChannelLevels({ channels, channelNames, post, calibration,host,power,source }: Props) {
  const {data}=useSignal({host,power,source})
  const outputs=data?.outputs
  const format=data?.audio.Format
  const counts=format?.match(/^([1-3])\s*\/\s*([0-4])\s*\/\s*\.?([01])$/)
  const inputSummary=format&&<div className="mb-4 text-sm">
    <p>{t('Input channels')} · {data?.audio.InputSignal} {format}</p>
    {counts&&<div className="flex flex-wrap gap-3 text-xs text-denon-muted mt-2">
      {['Front channels','Surround channels','LFE'].map((group,i)=><div key={group}>
        {t(group)} · {counts[i+1]}
        <div className="flex gap-1 mt-1" aria-hidden>{Array.from({length:Number(counts[i+1])},(_,n)=>
          <span key={n} className="h-2 w-5 rounded bg-sky-400"/>)}</div>
      </div>)}
    </div>}
  </div>
  const [localLevels, setLocalLevels] = useState<Record<string, number>>({})
  const debounceRefs = useRef<Record<string, ReturnType<typeof setTimeout>>>({})

  const [snapshot,capture]=useState<Record<string,number>>({})
  useEffect(()=>()=>{
    Object.values(debounceRefs.current).forEach(clearTimeout)
  },[])
  const entries = Object.entries(channels).sort((a, b) =>
    (CHANNEL_ORDER.indexOf(a[0]) === -1 ? 99 : CHANNEL_ORDER.indexOf(a[0])) -
    (CHANNEL_ORDER.indexOf(b[0]) === -1 ? 99 : CHANNEL_ORDER.indexOf(b[0]))
  )

  const handleChange = useCallback((ch: string, val: string) => {
    const v = parseInt(val)
    setLocalLevels(prev => ({ ...prev, [ch]: v }))

    if (debounceRefs.current[ch]) clearTimeout(debounceRefs.current[ch])
    debounceRefs.current[ch] = setTimeout(() => {
      post('/channel-volume', { channel: ch, level: v })
      setLocalLevels(prev => {
        const next = { ...prev }
        delete next[ch]
        return next
      })
    }, 200)
  }, [post])

  // Effective dB = Audyssey calibration offset + trim adjustment (50 = 0 dB)
  const effectiveDb = (ch: string, cvVal: number) => {
    const trim = cvVal - 50
    const cal = calibration?.[ch] ?? 0
    const total = cal + trim
    if (total > 0) return `+${total.toFixed(1)}`
    return total.toFixed(1)
  }

  const trimOnly = (cvVal: number) => {
    const t = cvVal - 50
    if (t === 0) return '±0'
    if (t > 0) return `+${t}`
    return `${t}`
  }

  const rows=['FHL CH FHR','TFL - TFR','FDL - FDR','FL C FR','FWL - FWR','SW - SW2','SL - SR','TML TS TMR','SDL - SDR','SHL - SHR','SBL SB SBR','TRL - TRR','BDL - BDR','RHL - RHR']
  const layout=rows.map(row=>row.split(' ')).filter(row=>row.some(ch=>channels[ch]!=null||outputs?.includes(ch))).flat()
  layout.push(...entries.map(([key])=>key).filter(key=>!layout.includes(key)))
  layout.push(...(outputs||[]).filter(key=>!layout.includes(key)))
  if (entries.length === 0&&!outputs?.length) {
    return (
      <div className="card">
        <h2 className="text-xs font-medium text-denon-muted uppercase tracking-wider mb-3">{t('Speaker Levels')}</h2>
        {inputSummary}
        <p className="text-xs text-denon-muted/60">{t(power?'Receiver has not reported active speakers':'Turn on the receiver to see speaker levels.')}</p>
      </div>
    )
  }

  return (
    <div className="card">
      <div className="flex items-center justify-between mb-4">
        <h2 className="text-xs font-medium text-denon-muted uppercase tracking-wider">{t('Speaker Levels')}</h2>
        <button
          onClick={() => post('/channel-volume/reset')}
          className="text-xs text-denon-muted hover:text-denon-red transition-colors"
        >
          {t("Reset All")}
        </button>
      </div>
      <button className="btn-ghost" onClick={()=>capture({...channels})}>{t("Compare with current trims")}</button>
      <p className="text-sm my-3" role="status">{outputs?.length
        ? <span className="text-denon-green">{t('Reported outputs')} · {outputs.join(' · ')}</span>
        : t(power?'Receiver has not reported active speakers':'Standby')}</p>
      {inputSummary}
      <div className="speaker-layout">
        <div className="col-span-3 uppercase text-xs tracking-widest text-denon-muted">{t('Screen')}</div>
        {layout.map((ch,index)=><div key={index}>{(channels[ch]!=null||outputs?.includes(ch)) &&
          <button disabled={channels[ch]==null} data-active={outputs?.includes(ch)||undefined} title={channelNames[ch]} onClick={()=>document.getElementById('speaker-'+ch)?.focus()}>
            {outputs?.includes(ch)&&"● "}{ch}<br/>{channels[ch]!=null&&<strong>{effectiveDb(ch,localLevels[ch]??channels[ch])} dB</strong>}
          </button>}</div>)}
      </div>
      <div className="space-y-3">
        {entries.map(([ch, serverVal]) => {
          const val = localLevels[ch] ?? serverVal
          const name = channelNames[ch] ?? ch
          const hasCal = calibration?.[ch] != null
          return (
            <div key={ch}>
              <div className="flex items-center justify-between mb-1">
                <span className="text-xs text-denon-muted">{name}
                  <button className="ml-2 underline" disabled={val===50} onClick={()=>handleChange(ch,'50')}>{t('Reset')}</button>
                  {snapshot[ch]!=null&&<small> Δ {val-snapshot[ch]} dB</small>}</span>
                <div className="flex items-center gap-2">
                  {hasCal && (
                    <span className="text-[10px] text-denon-muted/50" title={`Trim: ${trimOnly(val)} dB`}>
                      {t("cal")} {calibration?.[ch]} {t("· trim")} {trimOnly(val)}
                    </span>
                  )}
                  <span className="text-xs tabular-nums text-denon-text font-semibold w-16 text-right">
                    {effectiveDb(ch, val)} dB
                  </span>
                </div>
              </div>
              <input
                id={"speaker-"+ch} type="range"
                min={38} max={62} step={1}
                value={val}
                onChange={(e) => handleChange(ch, e.target.value)}
                className="w-full"
              />
            </div>
          )
        })}
      </div>
      {Object.keys(calibration ?? {}).length > 0 && (
        <p className="text-[10px] text-denon-muted/40 mt-3">
          {t("Levels include Audyssey calibration offsets. Trim adjusts relative to calibration.")}
        </p>
      )}
    </div>
  )
}
