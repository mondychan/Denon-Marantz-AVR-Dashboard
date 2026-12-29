import {useEffect, useState} from 'react'
import {useTvFetch} from './TvProfiles'
import {useTvRequests} from '../hooks/useTvRequests'
import {t} from '../locale'

type Favorite = {package: string; name: string}

export default function FavoriteApps({host}: {host: string}) {
  const tvFetch = useTvFetch()
  const {request, busy, error} = useTvRequests()
  const [apps, setApps] = useState<Favorite[]>([])
  useEffect(() => {
    const controller = new AbortController()
    tvFetch('/api/v1/androidtv/adb/apps/favorites', {signal: controller.signal})
      .then(r => r.ok ? r.json() : null)
      .then(data => {
        if (data?.host === host && Array.isArray(data.apps)) setApps(data.apps)
      }).catch(() => {}) // Optional shortcuts, independent of navigation.
    return () => controller.abort()
  }, [tvFetch, host])

  if (!apps.length) return null
  return <section aria-label={t('Favorite apps')}>
    <div className="flex gap-2 overflow-x-auto">
      {apps.map(app => <button key={app.package} type="button" disabled={!!busy}
        className="btn-ghost flex shrink-0 items-center gap-2 min-h-12"
        aria-label={t('Launch')+' '+app.name} title={app.package}
        onClick={() => request('/adb/apps/launch', {target:host, package:app.package})}>
        <span aria-hidden className="rounded-lg bg-denon-surface text-denon-gold p-2 font-bold">{app.name.slice(0,2).toUpperCase()}</span>
        <span className="truncate max-w-36">{app.name}</span>
      </button>)}
    </div>
    {error && <p role="alert">{error}</p>}
  </section>
}
