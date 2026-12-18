import { useSim } from '../lib/sim'
import { levelInfo } from '../lib/format'

export function BuildingPicker() {
  const { buildings, selectedId, setSelectedId } = useSim()
  return (
    <label className="flex items-center gap-2 text-sm text-ink-2">
      <span className="hidden sm:inline">Building</span>
      <select className="field min-w-[14rem]" value={selectedId} onChange={(e) => setSelectedId(e.target.value)}>
        {buildings.map((b) => (
          <option key={b.id} value={b.id}>{b.name} · {levelInfo(b.current.level).label}</option>
        ))}
      </select>
    </label>
  )
}
