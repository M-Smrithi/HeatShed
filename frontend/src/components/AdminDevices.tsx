import { useEffect, useState, type FormEvent } from 'react'
import { Copy, KeyRound, Plus, Power, Radio } from 'lucide-react'
import { api } from '../lib/api'
import { useSim } from '../lib/sim'
import type { Device } from '../lib/types'
import { Loading, Note, Panel } from './ui'
import { Modal, useToast } from './overlay'
import { fmtWall } from '../lib/format'

export const HEALTH: Record<string, { label: string; color: string }> = {
  online: { label: 'Online', color: '#3DBE7A' }, stale: { label: 'Late', color: '#F2C94C' }, offline: { label: 'Offline', color: '#FF4D4D' },
  never: { label: 'Never reported', color: '#70757E' }, disabled: { label: 'Disabled', color: '#70757E' },
}

export function HealthBadge({ d }: { d: Device }) {
  const h = HEALTH[d.health.state]
  return <span className="inline-flex items-center gap-1.5 text-xs" style={{ color: h.color }}><span className="h-2 w-2 rounded-full" style={{ background: h.color }} />{h.label}</span>
}

const ago = (s: number | null) => (s == null ? '' : s < 120 ? `${s} s ago` : s < 7200 ? `${Math.round(s / 60)} min ago` : `${Math.round(s / 3600)} h ago`)

export function AdminDevices() {
  const toast = useToast()
  const [list, setList] = useState<Device[] | null>(null)
  const [adding, setAdding] = useState(false)
  const [key, setKey] = useState<{ id: string; key: string; note: string } | null>(null)
  const [rejects, setRejects] = useState<Awaited<ReturnType<typeof api.sensorRejects>>>([])
  const load = () => { api.devices().then(setList).catch((e: Error) => toast('error', e.message)); api.sensorRejects().then(setRejects).catch(() => setRejects([])) }
  useEffect(load, []) // eslint-disable-line react-hooks/exhaustive-deps
  async function rotate(d: Device) {
    try { const r = await api.rotateDeviceKey(d.id); setKey({ id: d.id, key: r.key, note: r.key_note }); load() } catch (e) { toast('error', (e as Error).message) }
  }
  async function toggle(d: Device) {
    try { await api.setDevice(d.id, d.is_active ? 'disable' : 'enable'); load() } catch (e) { toast('error', (e as Error).message) }
  }
  return (
    <div className="space-y-4">
      <Panel title={`Sensor devices (${list?.length ?? '…'})`} icon={<Radio size={16} />} bodyClass="p-0"
        actions={<button className="btn btn-primary" onClick={() => setAdding(true)}><Plus size={15} />Add device</button>}>
        {!list ? <Loading /> : (
          <div className="overflow-x-auto"><table className="w-full min-w-[860px] text-sm">
            <thead><tr className="border-b border-line text-left text-xs text-ink-3">{['Device', 'Where', 'Sensors', 'Health', 'Last 24 h', 'Issues', ''].map((h) => <th key={h} className="px-4 py-2.5 font-normal">{h}</th>)}</tr></thead>
            <tbody>{list.map((d) => (
              <tr key={d.id} className="border-b border-line last:border-0">
                <td className="px-4 py-2.5"><div className="font-medium">{d.id}{d.is_test && <span className="ml-2 rounded bg-lv-yellow/15 px-1.5 py-0.5 text-[10px] font-semibold text-lv-yellow">TEST DEVICE</span>}</div><div className="text-xs text-ink-2">{d.name} · key {d.key_prefix}…</div></td>
                <td className="px-4 py-2.5 text-ink-2">{d.site === 'demo' ? d.building_id : `KINFRA · ${d.location ?? 'location not set'}`}</td>
                <td className="px-4 py-2.5 text-xs text-ink-2">{d.sensors.join(', ')}</td>
                <td className="px-4 py-2.5"><HealthBadge d={d} /><div className="text-[11px] text-ink-3">{ago(d.health.age_seconds)}</div></td>
                <td className="num px-4 py-2.5 text-xs">{d.health.accepted_24h} ok · {d.health.rejected_24h} rejected</td>
                <td className="max-w-[220px] px-4 py-2.5 text-xs text-lv-orange">{[...d.health.issues, ...(d.health.last_error ? [`Last error: ${d.health.last_error}`] : [])].join(' · ') || <span className="text-ink-3">–</span>}</td>
                <td className="px-4 py-2.5"><div className="flex justify-end gap-1.5">
                  <button className="btn h-8 text-xs" onClick={() => void rotate(d)}><KeyRound size={13} />New key</button>
                  <button className="btn h-8 text-xs" onClick={() => void toggle(d)}><Power size={13} />{d.is_active ? 'Disable' : 'Enable'}</button></div></td>
              </tr>))}
              {list.length === 0 && <tr><td colSpan={7} className="px-4 py-8 text-center text-ink-3">No devices yet. Add one, flash scripts/iot/heatshed_esp32.ino, or run scripts/iot/simulate_device.py with a test device.</td></tr>}</tbody>
          </table></div>
        )}
        <div className="px-4 py-3"><Note>Devices post to POST /api/iot/readings with the header X-Device-Key. HeatShed stores only a hash of each key. Readings from test devices are always labelled TEST DEVICE and never "measured". WBGT from a sensor is calculated from air, humidity and globe temperature; it is not a certified WBGT instrument.</Note></div>
      </Panel>
      {rejects.length > 0 && (
        <Panel title="Recently rejected payloads" bodyClass="p-0">
          <ul className="divide-y divide-line text-xs">{rejects.slice(0, 12).map((r) => (
            <li key={r.id} className="flex justify-between gap-3 px-4 py-2"><span><b>{r.device_id ?? 'unknown device'}</b> · {r.reason}</span><span className="num text-ink-3">{fmtWall(r.received_at)}</span></li>))}</ul>
        </Panel>
      )}
      {adding && <AddDevice onClose={() => setAdding(false)} onCreated={(d) => { setAdding(false); setKey({ id: d.id, key: d.key, note: d.key_note }); load() }} />}
      {key && (
        <Modal title={`Device key for ${key.id}`} onClose={() => setKey(null)} width="max-w-lg">
          <p className="text-sm text-lv-orange">{key.note}</p>
          <div className="mt-3 flex gap-2"><code className="field flex flex-1 items-center overflow-x-auto font-mono text-xs break-all">{key.key}</code>
            <button className="btn" onClick={() => { navigator.clipboard?.writeText(key.key).then(() => toast('ok', 'Copied')).catch(() => toast('error', 'Copy failed; select the text instead')) }}><Copy size={14} />Copy</button></div>
          <p className="mt-3 text-xs text-ink-3">Put it in the ESP32 sketch (DEVICE_KEY) or in the HEATSHED_DEVICE_KEYS variable of the MQTT bridge. Never commit it to Git.</p>
        </Modal>
      )}
    </div>
  )
}

function AddDevice({ onClose, onCreated }: { onClose: () => void; onCreated: (d: Device & { key: string; key_note: string }) => void }) {
  const { buildings } = useSim()
  const toast = useToast()
  const [v, setV] = useState({ id: '', name: '', site: 'demo', building_id: buildings[0]?.id ?? '', location: '', interval: '60', is_test: false })
  const [sensors, setSensors] = useState(['t_in', 'rh_in', 't_globe'])
  async function submit(e: FormEvent) {
    e.preventDefault()
    try {
      onCreated(await api.createDevice({ id: v.id, name: v.name, site: v.site, building_id: v.site === 'demo' ? v.building_id : undefined, location: v.location || undefined,
        sensors, is_test: v.is_test, expected_interval_s: Number(v.interval) }))
    } catch (er) { toast('error', (er as Error).message) }
  }
  return (
    <Modal title="Add a sensor device" onClose={onClose} width="max-w-lg">
      <form className="space-y-3 text-sm" onSubmit={submit}>
        <div className="grid grid-cols-2 gap-3">
          <label className="block"><span className="mb-1 block text-ink-2">Device ID</span><input id="dev-id" className="field w-full" required pattern="[A-Za-z0-9][A-Za-z0-9_\-]{2,31}" placeholder="ESP32-B12-01" value={v.id} onChange={(e) => setV({ ...v, id: e.target.value })} /></label>
          <label className="block"><span className="mb-1 block text-ink-2">Name</span><input id="dev-name" className="field w-full" required minLength={2} value={v.name} onChange={(e) => setV({ ...v, name: e.target.value })} placeholder="Line 2 sensor" /></label>
        </div>
        <label className="block"><span className="mb-1 block text-ink-2">Site</span>
          <select className="field w-full" value={v.site} onChange={(e) => setV({ ...v, site: e.target.value })}><option value="demo">Demo estate building</option><option value="kinfra">KINFRA Thumba (real site)</option></select></label>
        {v.site === 'demo' ? (
          <label className="block"><span className="mb-1 block text-ink-2">Building</span><select className="field w-full" value={v.building_id} onChange={(e) => setV({ ...v, building_id: e.target.value })}>{buildings.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</select></label>
        ) : <label className="block"><span className="mb-1 block text-ink-2">Location description</span><input className="field w-full" maxLength={120} value={v.location} onChange={(e) => setV({ ...v, location: e.target.value })} placeholder="Unit name and spot inside the shed" /></label>}
        <fieldset><legend className="mb-1 text-ink-2">Sensors fitted</legend><div className="flex flex-wrap gap-2">
          {[['t_in', 'Air temperature'], ['rh_in', 'Humidity'], ['t_globe', 'Black globe'], ['t_roof', 'Roof underside']].map(([k, l]) => (
            <label key={k} className="flex items-center gap-1.5 rounded-lg border border-line-2 px-2 py-1"><input type="checkbox" checked={sensors.includes(k)} onChange={(e) => setSensors(e.target.checked ? [...sensors, k] : sensors.filter((x) => x !== k))} />{l}</label>))}
        </div></fieldset>
        <div className="grid grid-cols-2 gap-3">
          <label className="block"><span className="mb-1 block text-ink-2">Sends every (s)</span><input type="number" min={10} max={3600} className="field w-full" value={v.interval} onChange={(e) => setV({ ...v, interval: e.target.value })} /></label>
          <label className="flex items-end gap-2 pb-2"><input id="dev-test" type="checkbox" checked={v.is_test} onChange={(e) => setV({ ...v, is_test: e.target.checked })} />Test device (simulator)</label>
        </div>
        <div className="flex justify-end gap-2"><button type="button" className="btn" onClick={onClose}>Cancel</button><button className="btn btn-primary" disabled={!sensors.length}>Create and show key</button></div>
      </form>
    </Modal>
  )
}
