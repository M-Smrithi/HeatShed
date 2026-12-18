import { Area, CartesianGrid, ComposedChart, Legend, Line, ReferenceArea, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { Reading, Thresholds } from '../lib/types'
import { fmtDayTime, fmtTime } from '../lib/format'

const axis = { stroke: '#70757E', fontSize: 11, tickLine: false, axisLine: { stroke: '#2b2f36' } }
const tip = {
  contentStyle: { background: '#202329', border: '1px solid #3a3e46', borderRadius: 10, fontSize: 12, color: '#F5F5F5' },
  labelStyle: { color: '#A9ADB5' },
}
const tick = (ts: string) => (ts.endsWith('00:00') ? fmtDayTime(ts).replace(' 00:00', '') : fmtTime(ts))

export function TempChart({ data, height = 260 }: { data: Reading[]; height?: number }) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <ComposedChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: -12 }}>
        <defs>
          <linearGradient id="gIn" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#E53935" stopOpacity={0.35} /><stop offset="100%" stopColor="#E53935" stopOpacity={0} />
          </linearGradient>
        </defs>
        <CartesianGrid stroke="#262a31" vertical={false} />
        <XAxis dataKey="ts" tickFormatter={tick} minTickGap={28} {...axis} />
        <YAxis unit="°" domain={['dataMin - 1', 'dataMax + 1']} tickFormatter={(v: number) => v.toFixed(0)} {...axis} />
        <Tooltip {...tip} labelFormatter={(l) => fmtDayTime(String(l))} formatter={(v) => `${Number(v).toFixed(1)} °C`} />
        <Legend wrapperStyle={{ fontSize: 12, color: '#A9ADB5' }} iconType="plainline" />
        <Area isAnimationActive={false} type="monotone" dataKey="t_in" name="Indoor air" stroke="#FF5252" strokeWidth={2} fill="url(#gIn)" dot={false} />
        <Line isAnimationActive={false} type="monotone" dataKey="t_out" name="Outdoor air" stroke="#A9ADB5" strokeWidth={1.5} dot={false} strokeDasharray="4 3" />
        <Line isAnimationActive={false} type="monotone" dataKey="t_globe_est" name="Globe (est)" stroke="#FF8A3D" strokeWidth={1.3} dot={false} />
      </ComposedChart>
    </ResponsiveContainer>
  )
}

export function RoofChart({ data, height = 200 }: { data: Reading[]; height?: number }) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <ComposedChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: -12 }}>
        <CartesianGrid stroke="#262a31" vertical={false} />
        <XAxis dataKey="ts" tickFormatter={tick} minTickGap={28} {...axis} />
        <YAxis yAxisId="t" unit="°" tickFormatter={(v: number) => v.toFixed(0)} {...axis} />
        <YAxis yAxisId="h" orientation="right" unit="%" domain={[0, 100]} {...axis} />
        <Tooltip {...tip} labelFormatter={(l) => fmtDayTime(String(l))}
          formatter={(v, n) => (String(n).includes('humidity') ? `${Number(v).toFixed(0)} %` : `${Number(v).toFixed(1)} °C`)} />
        <Legend wrapperStyle={{ fontSize: 12, color: '#A9ADB5' }} iconType="plainline" />
        <Line isAnimationActive={false} yAxisId="t" type="monotone" dataKey="t_roof" name="Roof surface" stroke="#B71C1C" strokeWidth={2} dot={false} />
        <Line isAnimationActive={false} yAxisId="h" type="monotone" dataKey="rh_in" name="Indoor humidity" stroke="#64B5F6" strokeWidth={1.3} dot={false} />
      </ComposedChart>
    </ResponsiveContainer>
  )
}

export function WbgtChart({ data, th, height = 240 }: { data: Reading[]; th: Thresholds; height?: number }) {
  const lo = Math.min(th.yellow - 2, ...data.map((d) => d.wbgt_est)) - 0.5
  const hi = Math.max(th.red + 1.5, ...data.map((d) => d.wbgt_est)) + 0.5
  return (
    <ResponsiveContainer width="100%" height={height}>
      <ComposedChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: -12 }}>
        <ReferenceArea y1={th.yellow} y2={th.orange} fill="#F2C94C" fillOpacity={0.07} ifOverflow="hidden" />
        <ReferenceArea y1={th.orange} y2={th.red} fill="#FF8A3D" fillOpacity={0.09} ifOverflow="hidden" />
        <ReferenceArea y1={th.red} y2={hi} fill="#FF4D4D" fillOpacity={0.1} ifOverflow="hidden" />
        <CartesianGrid stroke="#262a31" vertical={false} />
        <XAxis dataKey="ts" tickFormatter={tick} minTickGap={28} {...axis} />
        <YAxis unit="°" domain={[Math.floor(lo), Math.ceil(hi)]} tickFormatter={(v: number) => v.toFixed(0)} {...axis} />
        <Tooltip {...tip} labelFormatter={(l) => fmtDayTime(String(l))} formatter={(v) => `${Number(v).toFixed(1)} °C`} />
        <Line isAnimationActive={false} type="monotone" dataKey="wbgt_est" name="WBGT (estimate)" stroke="#FF5252" strokeWidth={2.2} dot={false} />
      </ComposedChart>
    </ResponsiveContainer>
  )
}
