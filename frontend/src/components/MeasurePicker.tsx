import { useState } from 'react'
import { ChevronDown, Lock } from 'lucide-react'
import type { FixOption } from '../lib/types'
import { inrShort } from '../lib/format'

/** Choose HeatFix measures for one building. Alternatives in the same group replace each other. */
export function MeasurePicker({ options, value, onChange, compact = false }: {
  options: FixOption[]; value: string[]; onChange: (v: string[]) => void; compact?: boolean
}) {
  const [open, setOpen] = useState<string | null>(null)
  function toggle(o: FixOption) {
    if (value.includes(o.id)) { onChange(value.filter((x) => x !== o.id)); return }
    const sameGroup = options.filter((x) => x.group === o.group).map((x) => x.id)
    onChange([...value.filter((x) => !sameGroup.includes(x)), o.id])
  }
  const sorted = [...options].sort((a, b) => Number(b.applicable && b.modelled) - Number(a.applicable && a.modelled))
  return (
    <ul className="space-y-1.5">
      {sorted.map((o) => {
        const usable = o.applicable && o.modelled
        const on = value.includes(o.id)
        const alt = options.filter((x) => x.group === o.group && x.id !== o.id)
        return (
          <li key={o.id} className={`rounded-xl border transition-colors ${on ? 'border-brand/60 bg-brand/[0.08]' : 'border-line'} ${usable ? '' : 'opacity-55'}`}>
            <div className="flex items-start gap-3 px-3 py-2.5">
              <input id={`m-${o.id}`} type="checkbox" className="mt-1 accent-[#E53935]" disabled={!usable} checked={on} onChange={() => toggle(o)} />
              <label htmlFor={`m-${o.id}`} className={`min-w-0 flex-1 ${usable ? 'cursor-pointer' : ''}`}>
                <span className="flex flex-wrap items-baseline justify-between gap-x-2">
                  <span className="text-sm font-medium">{o.label}</span>
                  {usable && <span className="num text-xs text-ink-2">{inrShort(o.capex.central)} <span className="text-ink-3">({inrShort(o.capex.low)}–{inrShort(o.capex.high)})</span></span>}
                </span>
                {!o.modelled && <span className="mt-0.5 flex items-center gap-1 text-[11px] text-lv-yellow"><Lock size={11} />Not modelled</span>}
                {o.modelled && !o.applicable && <span className="mt-0.5 block text-[11px] text-ink-3">{o.reason}</span>}
                {usable && !compact && <span className="mt-0.5 block text-xs text-ink-2">{o.quantity.toLocaleString('en-IN')} {o.unit} · {o.life_yr}-year life{alt.length ? ` · alternative to ${alt.map((a) => a.label.toLowerCase()).join(', ')}` : ''}</span>}
              </label>
              <button type="button" className="text-ink-3 hover:text-ink" onClick={() => setOpen(open === o.id ? null : o.id)} aria-label={`About ${o.label}`} aria-expanded={open === o.id}>
                <ChevronDown size={15} className={open === o.id ? 'rotate-180' : ''} />
              </button>
            </div>
            {open === o.id && (
              <div className="space-y-1 border-t border-line px-3 py-2 text-xs text-ink-2">
                <p>{o.what}</p>
                <p><span className="text-ink-3">In the model: </span>{o.changes}</p>
                <p><span className="text-ink-3">Watch out: </span>{o.caveat}</p>
              </div>
            )}
          </li>
        )
      })}
    </ul>
  )
}
