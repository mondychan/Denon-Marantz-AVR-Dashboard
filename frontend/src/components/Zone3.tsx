import {ButtonLayout} from './ButtonLayout'
import {t} from '../locale'
import type {ReceiverState, SendCommandFn, SourceEntry} from '../types'

export default function Zone3({state,send,sources}:{state:ReceiverState;send:SendCommandFn;sources:SourceEntry[]}) {
  const values=state.extended||{}
  const active=values['Zone 3 power']==='ON'
  const volume=values['Zone 3 volume']
  const mute=values['Zone 3 mute']
  if(!values['Zone 3 power'])return <p>{t("Zone 3 unavailable")}</p>
  return <section className="card toolbox">
    <h2>{t("Zone 3 ·")} {state.receiver_ip}</h2>
    <ButtonLayout key={state.receiver_ip} storage={'buttons:power_zone3:'+state.receiver_ip} title="Power" keys={['power']} labels={['Power']}>
    <button onClick={()=>send(active?'Z3OFF':'Z3ON')}>{active?t("Turn off"):t("Turn on")}</button>
    </ButtonLayout>
    <fieldset className="space-y-4">
      <strong>{volume==null?'—':Number(volume)-80+' dB'}</strong>
      <ButtonLayout key={state.receiver_ip} storage={'buttons:zone3:'+state.receiver_ip} title="Volume buttons" keys={['down','up','mute']} labels={['Volume down','Volume up','Mute']} original="flex items-center gap-3">
        <button disabled={!active} onClick={()=>send('Z3DOWN')}>−</button>

        <button disabled={!active} onClick={()=>send('Z3UP')}>+</button>
        <button disabled={!active} onClick={()=>send(mute==='ON'?'Z3MUOFF':'Z3MUON')}>{mute==='ON'?t("Unmute"):t("Mute")}</button>
      </ButtonLayout>
      <label>{t("Source ·")} {values['Zone 3 source']}
        <select disabled={!active} value="" onChange={e=>send('Z3'+e.target.value)}>
          <option value="" disabled>{t("Change source")}</option>
          {sources.filter(s=>/^[A-Z][A-Z0-9 ]+$/.test(s.id)).map(s=><option key={s.id} value={s.id}>{s.name}</option>)}
        </select>
      </label>
      <div>{t("Sleep ·")} {values['Zone 3 sleep']??'—'}
        <ButtonLayout key={state.receiver_ip} storage={'buttons:timer:'+state.receiver_ip} title="Sleep buttons" keys={['30','60','90','0']} labels={['30 min','60 min','90 min','Cancel']}>
        {[30,60,90,0].map(n=><button disabled={!active} key={n} onClick={()=>send('Z3SLP'+(n?String(n).padStart(3,'0'):'OFF'))}>{n?n+' min':t("Cancel")}</button>)}
        </ButtonLayout>
      </div>
    </fieldset>
  </section>
}
