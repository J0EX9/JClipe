import { useState } from 'react'
import { Bot, Loader2, Sparkles } from 'lucide-react'
import { runAiCoach } from '../api/client'

export function CoachView() {
  const [loading, setLoading] = useState(false)
  const [data, setData] = useState<any>(null)
  const [error, setError] = useState<string | null>(null)

  async function handleAnalyze() {
    setLoading(true)
    setError(null)
    try {
      const res = await runAiCoach()
      setData(res)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to run AI Coach')
    } finally {
      setLoading(false)
    }
  }

  const report = data?.report
  const summary = data?.telemetry?.summary

  return (
    <div className="space-y-6">
      <div className="p-6 rounded-2xl bg-zinc-900/70 border border-zinc-800 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-base font-semibold flex items-center gap-2">
            <Bot className="h-5 w-5 text-amber-400" /> AI Clipping Performance Coach
          </h2>
          <p className="text-xs text-zinc-400 mt-0.5">
            Analyzes your real SQLite campaigns, synced YouTube/TikTok views, Effective $/1K, genres, and posting cadence via AIRouter.
          </p>
        </div>
        <button
          type="button"
          onClick={handleAnalyze}
          disabled={loading}
          className="px-4 py-2 rounded-lg bg-amber-400 text-zinc-950 font-bold text-xs hover:bg-amber-300 inline-flex items-center gap-2 disabled:opacity-50"
        >
          {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
          {loading ? 'Analyzing SQLite Telemetry...' : 'Generate Coaching Report'}
        </button>
      </div>

      {error && <div className="p-4 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">{error}</div>}

      {report && (
        <div className="space-y-4">
          <div className="p-5 rounded-2xl bg-zinc-900/70 border border-zinc-800 space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold uppercase tracking-wider text-amber-300">Executive Summary</span>
              <span className="px-2 py-0.5 rounded bg-zinc-800 text-[11px] text-zinc-300">
                Data Confidence: {report.data_confidence}
              </span>
            </div>
            <p className="text-sm text-zinc-200 leading-relaxed">{report.executive_summary}</p>
            {summary && (
              <div className="text-[11px] text-zinc-400 pt-1">
                Grounded in: {summary.total_clips} clips · {summary.published_count} publications · {summary.total_views.toLocaleString()} views · ${summary.calculated_earnings} est. earnings
              </div>
            )}
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <div className="p-5 rounded-2xl bg-zinc-900/70 border border-emerald-500/30 space-y-2">
              <div className="text-xs font-bold uppercase text-emerald-400">Double Down On</div>
              <ul className="space-y-1.5 text-xs text-zinc-300 list-disc pl-4">
                {(report.double_down_on ?? []).map((item: string, i: number) => (
                  <li key={i}>{item}</li>
                ))}
              </ul>
            </div>

            <div className="p-5 rounded-2xl bg-zinc-900/70 border border-rose-500/30 space-y-2">
              <div className="text-xs font-bold uppercase text-rose-400">Bottlenecks</div>
              <ul className="space-y-1.5 text-xs text-zinc-300 list-disc pl-4">
                {(report.bottlenecks ?? []).map((item: string, i: number) => (
                  <li key={i}>{item}</li>
                ))}
              </ul>
            </div>

            <div className="p-5 rounded-2xl bg-zinc-900/70 border border-amber-400/30 space-y-2">
              <div className="text-xs font-bold uppercase text-amber-300">Weekly Action Plan</div>
              <ul className="space-y-1.5 text-xs text-zinc-300 list-disc pl-4">
                {(report.weekly_action_plan ?? []).map((item: string, i: number) => (
                  <li key={i}>{item}</li>
                ))}
              </ul>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
