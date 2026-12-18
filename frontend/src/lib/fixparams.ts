import { useCallback, useEffect, useState } from 'react'
import type { FixOption } from './types'
import { useSearchParams } from 'react-router-dom'
import { useSim } from './sim'

/** Building + measures kept in the address (?building=B-12&m=cool_roof,exhaust_fans) so HeatFix,
 *  HeatROI and the Budget Optimiser can hand a package to each other and links can be shared. */
export function useFixParams() {
  const [params, setParams] = useSearchParams()
  const { buildings, selectedId, setSelectedId } = useSim()
  const fromUrl = params.get('building')
  const building = fromUrl && buildings.some((b) => b.id === fromUrl) ? fromUrl : selectedId
  const measures = (params.get('m') ?? '').split(',').filter(Boolean)
  useEffect(() => { if (fromUrl && fromUrl !== selectedId && buildings.some((b) => b.id === fromUrl)) setSelectedId(fromUrl) }, [fromUrl, selectedId, buildings, setSelectedId])
  const set = useCallback((b: string, m: string[]) => {
    const n = new URLSearchParams(params)
    n.set('building', b)
    if (m.length) n.set('m', m.join(',')); else n.delete('m')
    setParams(n, { replace: true })
    if (b !== selectedId) setSelectedId(b)
  }, [params, setParams, selectedId, setSelectedId])
  return { building, measures, setBuilding: (b: string) => set(b, []), setMeasures: (m: string[]) => set(building, m) }
}

export const fixLink = (page: 'heatfix' | 'heatroi', building: string, measures: string[]) =>
  `/${page}?building=${building}${measures.length ? `&m=${measures.join(',')}` : ''}`

/** Drop measures from a link that cannot apply to this building (for example already installed
 *  through HeatAction) and say why, instead of letting the simulation fail. */
export function useApplicableMeasures(opts: FixOption[] | null, measures: string[], setMeasures: (m: string[]) => void) {
  const [note, setNote] = useState<string | null>(null)
  useEffect(() => {
    if (!opts) return
    const bad = opts.filter((o) => measures.includes(o.id) && !o.applicable)
    if (!bad.length) return
    setNote(bad.map((o) => `${o.label} was removed from the package: ${o.reason ?? 'not applicable here'}.`).join(' '))
    setMeasures(measures.filter((m) => !bad.some((o) => o.id === m)))
  }, [opts, measures.join(',')]) // eslint-disable-line react-hooks/exhaustive-deps
  const ready = !!opts && !opts.some((o) => measures.includes(o.id) && !o.applicable)
  return { ready, note, clearNote: () => setNote(null) }
}
