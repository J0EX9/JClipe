import { useEffect, useRef, useState } from 'react'
import { Check, ChevronDown, ChevronUp, Copy, Loader2, Terminal, XCircle } from 'lucide-react'
import { fetchJobLogs, type Job, type JobLogEntry } from '../api/client'

interface LiveJobTrackerProps {
  job: Job
}

const STAGES = [
  { key: 'downloading', label: 'Download' },
  { key: 'extracting_audio', label: 'Audio' },
  { key: 'transcribing', label: 'Transcribe' },
  { key: 'finding_moments', label: 'AI Moments' },
  { key: 'completed', label: 'Done' },
] as const

function stageOrder(stage?: string): number {
  switch (stage) {
    case 'queued':
      return -1
    case 'downloading':
      return 0
    case 'extracting_audio':
      return 1
    case 'transcribing':
      return 2
    case 'finding_moments':
    case 'saving_clips':
      return 3
    case 'completed':
      return 4
    default:
      return -1
  }
}

export function LiveJobTracker({ job }: LiveJobTrackerProps) {
  const [status, setStatus] = useState(job.status)
  const [stage, setStage] = useState(job.current_stage || job.status)
  const [detail, setDetail] = useState<string | null>(job.stage_detail ?? null)
  const [progress, setProgress] = useState(job.progress)
  const [logs, setLogs] = useState<JobLogEntry[]>([])
  const [showLogs, setShowLogs] = useState(true)
  const [copied, setCopied] = useState(false)
  const [elapsed, setElapsed] = useState(0)
  const logEndRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    setStatus(job.status)
    setStage(job.current_stage || job.status)
    setDetail(job.stage_detail ?? null)
    setProgress(job.progress)
    setLogs([])
  }, [job.id])

  // Elapsed timer while running
  useEffect(() => {
    if (status === 'completed' || status === 'failed' || status === 'cancelled') {
      if (job.processing_seconds > 0) setElapsed(Math.round(job.processing_seconds))
      return
    }
    const startMs = new Date(job.created_at).getTime() || Date.now()
    const tick = () => setElapsed(Math.max(0, Math.round((Date.now() - startMs) / 1000)))
    tick()
    const t = setInterval(tick, 1000)
    return () => clearInterval(t)
  }, [status, job.created_at, job.processing_seconds])

  // Connect to SSE /api/jobs/{id}/events with fetchJobLogs fallback
  useEffect(() => {
    let es: EventSource | null = null
    let closed = false

    const fallbackLoad = () => {
      fetchJobLogs(job.id)
        .then((snap) => {
          if (closed) return
          setStatus(snap.status)
          setStage(snap.current_stage)
          setDetail(snap.stage_detail)
          setProgress(snap.progress)
          setLogs(snap.logs)
        })
        .catch(() => {})
    }

    try {
      es = new EventSource(`/api/jobs/${job.id}/events`)
      es.onmessage = (ev) => {
        if (closed) return
        try {
          const data = JSON.parse(ev.data)
          if (data.type === 'update') {
            setStatus(data.status)
            setStage(data.current_stage)
            setDetail(data.stage_detail)
            setProgress(data.progress)
            if (Array.isArray(data.new_logs) && data.new_logs.length > 0) {
              setLogs((prev) => {
                const seen = new Set(prev.map((l) => l.seq))
                const added = (data.new_logs as JobLogEntry[]).filter((l) => !seen.has(l.seq))
                return [...prev, ...added].slice(-300)
              })
            }
          } else if (data.type === 'done') {
            setStatus(data.status)
            es?.close()
          }
        } catch {
          // ignore
        }
      }
      es.onerror = () => {
        es?.close()
        fallbackLoad()
      }
    } catch {
      fallbackLoad()
    }

    return () => {
      closed = true
      es?.close()
    }
  }, [job.id])

  useEffect(() => {
    if (showLogs) {
      logEndRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
    }
  }, [logs.length, showLogs])

  const activeIdx = stageOrder(stage)
  const isTerminal = status === 'completed' || status === 'failed' || status === 'cancelled'

  function handleCopyLogs() {
    const text = logs.map((l) => `[${l.ts}] [${l.stage}] ${l.message}`).join('\n')
    navigator.clipboard.writeText(text)
    setCopied(true)
    setTimeout(() => setCopied(false), 1800)
  }

  return (
    <div className="p-4 rounded-2xl bg-zinc-900/80 border border-zinc-800 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-xs">
          <span className="font-mono text-zinc-400">Job #{job.id}</span>
          <span className="font-semibold text-zinc-100">
            {detail || (status === 'queued' ? 'Queued...' : stage)}
          </span>
        </div>
        <div className="flex items-center gap-3 text-xs text-zinc-400">
          <span>{progress.toFixed(0)}%</span>
          <span className="font-mono">{elapsed}s</span>
          <button
            type="button"
            onClick={() => setShowLogs((v) => !v)}
            className="px-2 py-1 rounded bg-zinc-800 hover:bg-zinc-700 text-zinc-200 inline-flex items-center gap-1"
          >
            <Terminal className="h-3 w-3 text-amber-400" />
            Live Logs ({logs.length})
            {showLogs ? <ChevronUp className="h-3 w-3" /> : <ChevronDown className="h-3 w-3" />}
          </button>
        </div>
      </div>

      {/* Pipeline Stepper */}
      <div className="grid grid-cols-5 gap-2">
        {STAGES.map((st, idx) => {
          const isDone = status === 'completed' || (activeIdx > idx && status !== 'failed')
          const isCurrent = !isTerminal && activeIdx === idx
          const isFailedHere = (status === 'failed' || status === 'cancelled') && activeIdx === idx
          return (
            <div
              key={st.key}
              className={`px-2.5 py-2 rounded-xl border text-xs flex items-center gap-2 ${
                isDone
                  ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-300'
                  : isCurrent
                    ? 'bg-amber-400/15 border-amber-400/40 text-amber-200'
                    : isFailedHere
                      ? 'bg-rose-500/15 border-rose-500/40 text-rose-300'
                      : 'bg-zinc-950/60 border-zinc-800 text-zinc-500'
              }`}
            >
              {isDone ? (
                <Check className="h-3.5 w-3.5 shrink-0" />
              ) : isCurrent ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin shrink-0" />
              ) : isFailedHere ? (
                <XCircle className="h-3.5 w-3.5 shrink-0" />
              ) : (
                <span className="h-2 w-2 rounded-full bg-zinc-700 shrink-0" />
              )}
              <span className="truncate font-medium">{st.label}</span>
            </div>
          )
        })}
      </div>

      {/* Progress Bar */}
      <div className="h-1.5 w-full rounded-full bg-zinc-950 overflow-hidden">
        <div
          className={`h-full transition-all duration-300 ${
            status === 'failed' || status === 'cancelled'
              ? 'bg-rose-500'
              : status === 'completed'
                ? 'bg-emerald-400'
                : 'bg-amber-400'
          }`}
          style={{ width: `${Math.max(2, Math.min(100, progress))}%` }}
        />
      </div>

      {/* Collapsible Live Logs Terminal */}
      {showLogs && (
        <div className="rounded-xl bg-zinc-950 border border-zinc-800 overflow-hidden">
          <div className="px-3 py-1.5 border-b border-zinc-800/80 flex items-center justify-between text-[11px] text-zinc-400">
            <span>Pipeline Console</span>
            <button
              type="button"
              onClick={handleCopyLogs}
              disabled={logs.length === 0}
              className="px-2 py-0.5 rounded bg-zinc-900 hover:bg-zinc-800 text-zinc-300 inline-flex items-center gap-1 disabled:opacity-40"
            >
              <Copy className="h-3 w-3" /> {copied ? 'Copied!' : 'Copy Logs'}
            </button>
          </div>
          <div className="p-3 max-h-48 overflow-y-auto font-mono text-[11px] space-y-1">
            {logs.length === 0 ? (
              <div className="text-zinc-600">Waiting for pipeline logs...</div>
            ) : (
              logs.map((entry) => (
                <div key={entry.seq} className="flex items-start gap-2 leading-snug">
                  <span className="text-zinc-600 shrink-0">{entry.ts}</span>
                  <span className="text-zinc-500 shrink-0">[{entry.stage}]</span>
                  <span
                    className={
                      entry.level === 'error'
                        ? 'text-rose-400'
                        : entry.level === 'warn'
                          ? 'text-amber-300'
                          : entry.level === 'success'
                            ? 'text-emerald-400'
                            : 'text-zinc-200'
                    }
                  >
                    {entry.message}
                  </span>
                </div>
              ))
            )}
            <div ref={logEndRef} />
          </div>
        </div>
      )}
    </div>
  )
}
