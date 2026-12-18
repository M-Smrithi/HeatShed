import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { Bot, Check, Mic, MicOff, Send, Sparkles, Trash2, User as UserIcon, Volume2, VolumeX, Wrench, X } from 'lucide-react'
import { api } from '../lib/api'
import type { CopilotContext, CopilotProposal, CopilotReply } from '../lib/types'
import { Note, PageHeader } from '../components/ui'
import { CopilotCards } from '../components/CopilotCards'
import { useToast } from '../components/overlay'

type Msg = { role: 'user' | 'assistant'; content: string; reply?: CopilotReply; created?: Record<number, string> }
const KEY = 'heatshed_copilot_thread'
const CTX_KEY = 'heatshed_copilot_context'
const JUDGE = 'A heatwave is approaching. I have ₹10 lakh. Find the buildings most likely to be exposed to heat, explain the causes, protect workers and give me the best investment plan.'
const EXAMPLES = ['Which building is hottest?', 'Why?', 'What would be the best solution?', 'How much would that cost?', 'Can I do it within ₹5 lakh?',
  'Show the temperature history for the last 24 hours', 'Show open alerts', 'Weather at KINFRA']

type SRErr = { error?: string }
type SR = { start: () => void; stop: () => void; abort?: () => void; lang: string; interimResults: boolean; continuous?: boolean
  onresult: ((e: { resultIndex?: number; results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal?: boolean }> }) => void) | null
  onend: (() => void) | null; onerror: ((e: SRErr) => void) | null; onstart?: (() => void) | null }
const MIC_ERRORS: Record<string, string> = {
  'not-allowed': 'Microphone permission was denied. Allow it in the browser’s site settings, or type your question.',
  'service-not-allowed': 'This browser does not allow speech recognition here. Type your question instead.',
  'no-speech': 'No speech was heard. Try again, closer to the microphone, or type your question.',
  'audio-capture': 'No microphone was found. Type your question instead.',
  network: 'Speech recognition needs the browser’s online speech service, which could not be reached. Type your question instead.',
}
const SpeechRec: (new () => SR) | undefined = typeof window !== 'undefined'
  ? ((window as unknown as Record<string, unknown>).SpeechRecognition ?? (window as unknown as Record<string, unknown>).webkitSpeechRecognition) as (new () => SR) | undefined : undefined

function load(): Msg[] { try { return JSON.parse(sessionStorage.getItem(KEY) ?? '[]') } catch { return [] } }
function loadCtx(): CopilotContext { try { return JSON.parse(sessionStorage.getItem(CTX_KEY) ?? '{}') } catch { return {} } }

/** Tiny formatter: paragraphs and "- " bullets only (answers are plain text). */
function Text({ text }: { text: string }) {
  const blocks: { list: boolean; lines: string[] }[] = []
  for (const line of text.split('\n')) {
    const isLi = /^\s*[-•]\s+/.test(line)
    const last = blocks[blocks.length - 1]
    if (last && last.list === isLi) last.lines.push(line.replace(/^\s*[-•]\s+/, ''))
    else blocks.push({ list: isLi, lines: [line.replace(/^\s*[-•]\s+/, '')] })
  }
  return <div className="space-y-2">{blocks.map((b, i) => b.list
    ? <ul key={i} className="list-disc space-y-0.5 pl-5">{b.lines.map((l, j) => <li key={j}>{l}</li>)}</ul>
    : <p key={i} className="whitespace-pre-wrap">{b.lines.join('\n').trim()}</p>)}</div>
}

export default function Copilot() {
  const [status, setStatus] = useState<Awaited<ReturnType<typeof api.copilotStatus>> | null>(null)
  const [msgs, setMsgs] = useState<Msg[]>(load)
  const [sp, setSp] = useSearchParams()
  const [ctx, setCtx] = useState<CopilotContext>(() => {
    const c = loadCtx(), b = sp.get('building'), from = sp.get('from')
    return b ? { ...c, building_id: b.toUpperCase(), page: from ?? c.page, measures: undefined } : c
  })
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [listening, setListening] = useState(false)
  const [interim, setInterim] = useState('')
  const [micMsg, setMicMsg] = useState<string | null>(null)
  const [open, setOpen] = useState<Record<number, boolean>>({})
  const [speak, setSpeak] = useState(false)
  const rec = useRef<SR | null>(null)
  const end = useRef<HTMLDivElement>(null)
  const toast = useToast()
  const nav = useNavigate()
  useEffect(() => { api.copilotStatus().then(setStatus).catch(() => setStatus(null)) }, [])
  useEffect(() => { try { sessionStorage.setItem(KEY, JSON.stringify(msgs.slice(-30))) } catch { /* storage unavailable */ } end.current?.scrollIntoView({ behavior: 'smooth', block: 'end' }) }, [msgs])
  useEffect(() => { try { sessionStorage.setItem(CTX_KEY, JSON.stringify(ctx)) } catch { /* storage unavailable */ } }, [ctx])
  useEffect(() => { if (sp.get('building') || sp.get('from')) { sp.delete('building'); sp.delete('from'); setSp(sp, { replace: true }) } }, []) // eslint-disable-line react-hooks/exhaustive-deps

  async function ask(q: string) {
    if (!q.trim() || busy) return
    const next: Msg[] = [...msgs, { role: 'user', content: q.trim() }]
    setMsgs(next); setText(''); setBusy(true); setInterim('')
    try {
      const r = await api.copilotChat(next.slice(-12).map((m) => ({ role: m.role, content: m.content })), ctx)
      setMsgs([...next, { role: 'assistant', content: r.answer, reply: r }])
      setCtx({ ...r.context, page: 'copilot' })
      if (speak && 'speechSynthesis' in window) { const u = new SpeechSynthesisUtterance(r.answer.replace(/₹/g, 'rupees ')); u.lang = 'en-IN'; window.speechSynthesis.speak(u) }
    } catch (e) { setMsgs([...next, { role: 'assistant', content: `Sorry, that failed: ${(e as Error).message}` }]) }
    setBusy(false)
  }
  function mic() {
    setMicMsg(null)
    if (!SpeechRec) { setMicMsg('Voice input is not supported in this browser (it needs Chrome or Edge). Type your question instead.'); return }
    if (!window.isSecureContext) { setMicMsg('Voice input needs a secure page (https or localhost). Type your question instead.'); return }
    if (listening) { rec.current?.stop(); return }
    let r: SR
    try { r = new SpeechRec() } catch { setMicMsg('Speech recognition could not start in this browser. Type your question instead.'); return }
    let finalText = ''
    r.lang = 'en-IN'; r.interimResults = true; r.continuous = false
    r.onresult = (e) => {
      let live = ''
      for (let i = e.resultIndex ?? 0; i < e.results.length; i++) {
        const res = e.results[i]
        if (res.isFinal) finalText += res[0].transcript; else live += res[0].transcript
      }
      setInterim(live); setText((finalText + live).trim())
    }
    r.onerror = (e) => { setListening(false); setInterim(''); if (e.error && e.error !== 'aborted') setMicMsg(MIC_ERRORS[e.error] ?? `Voice input stopped (${e.error}). Type your question instead.`) }
    r.onend = () => { setListening(false); setInterim(''); if (finalText.trim()) void ask(finalText.trim()) }
    rec.current = r
    try { r.start(); setListening(true) } catch { setMicMsg('The microphone is busy. Try again in a moment, or type your question.') }
  }
  async function confirm(i: number, k: number, p: CopilotProposal) {
    try {
      let done: string
      if (p.kind === 'acknowledge_alert' && p.alert_id) {
        await api.ackAlert(p.alert_id)
        done = `Alert #${p.alert_id} acknowledged`
        toast('ok', `${done}.`)
      } else {
        const a = await api.createAction({ building_id: p.building_id, title: p.title, measures: p.measures ?? [], priority: p.priority ?? 'medium', due_date: p.due_date ?? undefined })
        done = `#${a.id}`
        toast('ok', `Work order #${a.id} created.`)
      }
      setMsgs((m) => m.map((x, j) => j === i ? { ...x, created: { ...(x.created ?? {}), [k]: done } } : x))
    } catch (e) { toast('error', (e as Error).message) }
  }
  const offline = status?.mode !== 'claude'
  return (
    <div className="flex h-[calc(100dvh-7.5rem)] min-h-[520px] flex-col">
      <PageHeader title="AI Copilot" subtitle="Ask in plain words. The Copilot answers by running HeatShed's own tools with your permissions, and shows each tool it used."
        actions={<div className="flex items-center gap-2">
          {status && (offline
            ? <span title={status.reason} className="rounded-md bg-[#F2C94C1a] px-2 py-1 text-[11px] font-semibold tracking-wide text-lv-yellow">OFFLINE MODE · fixed rules, not AI</span>
            : <span title={status.reason} className="flex items-center gap-1 rounded-md bg-brand/15 px-2 py-1 text-[11px] font-semibold tracking-wide text-hi"><Sparkles size={12} />CLAUDE · {status.model}</span>)}
          <button className="btn h-8 px-2" title={speak ? 'Stop reading answers aloud' : 'Read answers aloud'} onClick={() => setSpeak((s) => !s)} aria-pressed={speak}>{speak ? <Volume2 size={15} /> : <VolumeX size={15} />}</button>
          <button className="btn h-8 px-2" title="Clear conversation and context" onClick={() => { setMsgs([]); setCtx({}) }}><Trash2 size={15} /></button>
        </div>} />
      <div className="panel flex min-h-0 flex-1 flex-col">
        <div className="min-h-0 flex-1 space-y-4 overflow-auto p-4">
          {msgs.length === 0 && (
            <div className="mx-auto max-w-2xl py-6 text-center">
              <button className="mx-auto mb-4 block max-w-xl rounded-xl border border-brand/50 bg-brand/[0.08] px-4 py-3 text-left text-sm hover:border-brand" onClick={() => void ask(JUDGE)}>
                <span className="text-[11px] font-semibold uppercase tracking-wide text-hi">Try the full workflow</span><span className="mt-1 block">{JUDGE}</span></button>
              <Bot size={30} className="mx-auto text-hi" />
              <p className="mt-2 text-sm text-ink-2">{offline ? `${status?.reason ?? ''} It still runs the real tools, so the numbers are the app's own.` : 'Claude chooses which HeatShed tools to run, then explains the results.'}</p>
              <div className="mt-4 flex flex-wrap justify-center gap-2">{EXAMPLES.map((e) => <button key={e} className="rounded-full border border-line-2 px-3 py-1.5 text-sm text-ink-2 hover:border-brand/60 hover:text-ink" onClick={() => void ask(e)}>{e}</button>)}</div>
            </div>
          )}
          {msgs.map((m, i) => (
            <div key={i} className={`flex gap-3 ${m.role === 'user' ? 'justify-end' : ''}`}>
              {m.role === 'assistant' && <span className="mt-1 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-brand/15 text-hi"><Bot size={15} /></span>}
              <div className={`${m.reply?.cards?.length ? 'max-w-[68rem] flex-1' : 'max-w-[44rem]'} min-w-0 rounded-2xl px-4 py-3 text-sm ${m.role === 'user' ? 'bg-brand/90 text-white' : 'bg-white/[0.04]'}`}>
                <Text text={m.content} />
                {m.reply && m.reply.tool_calls.length > 0 && (
                  <div className="mt-3 flex flex-wrap gap-1.5 border-t border-line pt-2">
                    {(m.reply.tool_calls.length > 6 && !open[i] ? m.reply.tool_calls.slice(0, 5) : m.reply.tool_calls).map((t, k) => (
                      <button key={k} disabled={!t.link} onClick={() => t.link && nav(t.link)} title={JSON.stringify(t.input)}
                        className={`flex items-center gap-1 rounded-md px-2 py-1 text-[11px] ${t.ok ? 'bg-white/[0.05] text-ink-2 hover:text-ink' : 'bg-lv-red/10 text-red-200'}`}>
                        <Wrench size={11} /><span className="font-mono">{t.name}</span><span className="text-ink-3">· {t.summary}</span></button>))}
                    {m.reply.tool_calls.length > 6 && <button className="rounded-md px-2 py-1 text-[11px] text-hi hover:underline" onClick={() => setOpen((o) => ({ ...o, [i]: !o[i] }))}>
                      {open[i] ? 'Show fewer' : `+${m.reply.tool_calls.length - 5} more tools`}</button>}
                  </div>
                )}
                {m.reply?.cards && m.reply.cards.length > 0 && <CopilotCards cards={m.reply.cards} />}
                {m.reply && m.reply.proposals.length > 0 && (
                  <div className="mt-3 rounded-xl border border-brand/40 bg-brand/[0.06] p-3">
                    <div className="text-xs text-ink-3">{m.reply.proposals.length === 1 ? 'Proposal' : `${m.reply.proposals.length} proposals`}: nothing happens until you press Confirm</div>
                    <ul className="mt-1.5 divide-y divide-line">{m.reply.proposals.map((p, k) => (
                      <li key={k} className="flex flex-wrap items-center justify-between gap-2 py-1.5">
                        <span className="min-w-0 text-[13px]"><span className="font-medium">{p.title}</span> <span className="text-ink-3">· {p.building_id}{p.priority ? ` · ${p.priority}` : ''}{p.severity ? ` · now ${p.severity}` : ''}</span></span>
                        {m.created?.[k] ? (p.kind === 'acknowledge_alert'
                          ? <Link className="inline-flex items-center gap-1 text-xs text-lv-green hover:underline" to={`/heatalert?alert=${p.alert_id}`}><Check size={13} />{m.created[k]}</Link>
                          : <Link className="inline-flex items-center gap-1 text-xs text-lv-green hover:underline" to={`/heataction?action=${m.created[k].replace('#', '')}`}><Check size={13} />Created {m.created[k]}</Link>)
                          : <button className="btn btn-primary h-7 text-xs" onClick={() => void confirm(i, k, p)}><Check size={13} />{p.kind === 'acknowledge_alert' ? 'Confirm and acknowledge' : 'Confirm and create'}</button>}
                      </li>))}</ul>
                  </div>
                )}
                {m.reply && m.reply.errors?.length > 0 && <div className="mt-2 text-[11.5px] text-lv-yellow">Not available: {m.reply.errors.map((e) => `${e.tool}: ${e.error}`).join(' · ')}</div>}
                {m.reply && (
                  <div className="mt-2 text-[11px] text-ink-3">{m.reply.mode === 'claude' ? `Claude · ${m.reply.model}` : 'Offline rules (not AI)'}{m.reply.notice ? ` · ${m.reply.notice}` : ''}
                    {m.reply.evidence && <> · {m.reply.evidence.tools.length} tool{m.reply.evidence.tools.length === 1 ? '' : 's'} run{m.reply.evidence.buildings.length ? ` · analysed ${m.reply.evidence.buildings.join(', ')}` : ''} · {m.reply.evidence.data_note}</>}</div>
                )}
              </div>
              {m.role === 'user' && <span className="mt-1 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-white/10"><UserIcon size={14} /></span>}
            </div>
          ))}
          {busy && <div className="flex items-center gap-2 text-sm text-ink-3"><Bot size={15} className="animate-pulse" />Running HeatShed tools…</div>}
          <div ref={end} />
        </div>
        {(ctx.building_id || micMsg || listening) && (
          <div className="flex flex-wrap items-center gap-2 border-t border-line px-3 pt-2 text-[11.5px]">
            {ctx.building_id && <span className="flex items-center gap-1 rounded-md bg-white/[0.05] px-2 py-0.5 text-ink-2" title="Follow-up questions refer to this building. It is a hint only; access is checked on the server.">
              Talking about <b className="text-ink">{ctx.building_id}</b>{ctx.measures?.length ? ` · ${ctx.measures.join(', ').replace(/_/g, ' ')}` : ''}{ctx.budget_inr ? ` · ₹${(ctx.budget_inr / 1e5).toLocaleString('en-IN')} lakh` : ''}
              <button className="ml-1 text-ink-3 hover:text-ink" title="Clear context" onClick={() => setCtx({})}><X size={12} /></button></span>}
            {listening && <span className="flex items-center gap-1.5 text-hi"><span className="h-2 w-2 animate-pulse rounded-full bg-brand" />Listening{interim ? `: “${interim}”` : '… speak now'}</span>}
            {micMsg && <span className="text-lv-yellow">{micMsg} <button className="ml-1 text-ink-3 hover:text-ink" onClick={() => setMicMsg(null)}>Dismiss</button></span>}
          </div>
        )}
        <form className="flex items-center gap-2 border-t border-line p-3" onSubmit={(e: FormEvent) => { e.preventDefault(); void ask(text) }}>
          <button type="button" className={`btn h-10 w-10 justify-center px-0 ${listening ? 'border-brand text-hi' : ''} ${SpeechRec ? '' : 'opacity-50'}`} onClick={mic}
            title={!SpeechRec ? 'Voice input is not supported in this browser' : listening ? 'Stop listening' : 'Speak (browser speech recognition)'} aria-pressed={listening} aria-label="Voice input">{listening ? <MicOff size={16} /> : <Mic size={16} />}</button>
          <input id="copilot-input" className="field h-10 min-w-0 flex-1" maxLength={4000} placeholder={listening ? 'Listening…' : 'Ask about heat, alerts, fixes, costs or work orders'} value={text} onChange={(e) => setText(e.target.value)} disabled={busy} />
          <button className="btn btn-primary h-10 shrink-0 px-3 sm:px-4" disabled={busy || !text.trim()} aria-label="Ask"><Send size={15} /><span className="hidden sm:inline">Ask</span></button>
        </form>
      </div>
      <div className="mt-2"><Note>The Copilot never changes data on its own: work orders and alert acknowledgements it suggests happen only when you press Confirm. Its numbers come from the same simulated estimates as the rest of the app. Voice input uses your browser's speech recognition (Chrome and Edge), which may send audio to the browser maker.</Note></div>
    </div>
  )
}
