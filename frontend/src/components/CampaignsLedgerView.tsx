import { useCallback, useEffect, useState } from 'react'
import {
  Briefcase,
  CalendarDays,
  Download,
  ExternalLink,
  Link2,
  Loader2,
  Plus,
  RefreshCw,
  Search,
  TrendingUp,
} from 'lucide-react'
import {
  createCampaignFull,
  createPayout,
  createPublication,
  getCadenceHeatmap,
  getLedgerSummary,
  listAccounts,
  listCampaignsFull,
  listPublications,
  scanAccounts,
  syncAllViews,
  updatePayoutStatus,
  type CampaignFull,
  type Clip,
  type ClipPublication,
  type ConnectedAccount,
} from '../api/client'
import { GENRE_PRESETS } from '../constants/genres'
import { ASPECT_RATIO_PRESETS } from '../constants/aspectRatios'

interface CampaignsLedgerViewProps {
  clips: Clip[]
  onRefresh: () => void
}

export function CampaignsLedgerView({ clips, onRefresh }: CampaignsLedgerViewProps) {
  const [campaigns, setCampaigns] = useState<CampaignFull[]>([])
  const [ledger, setLedger] = useState<any>(null)
  const [heatmap, setHeatmap] = useState<{ date: string; count: number }[]>([])
  const [accounts, setAccounts] = useState<ConnectedAccount[]>([])
  const [publications, setPublications] = useState<ClipPublication[]>([])
  const [suggestions, setSuggestions] = useState<any[]>([])
  const [syncing, setSyncing] = useState(false)
  const [scanning, setScanning] = useState(false)
  const [syncMsg, setSyncMsg] = useState<string | null>(null)

  // New Campaign form
  const [cName, setCName] = useState('')
  const [cClient, setCClient] = useState('Whop Content Rewards')
  const [cRateType, setCRateType] = useState('rpm')
  const [cRate, setCRate] = useState('1.50')
  const [cBudget, setCBudget] = useState('1000')
  const [cGenre, setCGenre] = useState('podcast')
  const [cRatio, setCRatio] = useState('9:16')
  const [cSplitRet, setCSplitRet] = useState(false)
  const [cBrief, setCBrief] = useState('')

  // Link Publication form
  const [pubClipId, setPubClipId] = useState<number>(clips[0]?.id ?? 0)
  const [pubPlatform, setPubPlatform] = useState('youtube')
  const [pubUrl, setPubUrl] = useState('')

  // New Payout form
  const [payCampId, setPayCampId] = useState<number>(0)
  const [payAmount, setPayAmount] = useState('')
  const [payMonth, setPayMonth] = useState(new Date().toISOString().slice(0, 7))

  const loadAll = useCallback(async () => {
    const [camps, led, hm, accs, pubs] = await Promise.all([
      listCampaignsFull(),
      getLedgerSummary(),
      getCadenceHeatmap(),
      listAccounts(),
      listPublications(),
    ])
    setCampaigns(camps)
    setLedger(led)
    setHeatmap(hm)
    setAccounts(accs)
    setPublications(pubs)
    if (camps.length > 0 && payCampId === 0) setPayCampId(camps[0].id)
    if (clips.length > 0 && pubClipId === 0) setPubClipId(clips[0].id)
  }, [clips, payCampId, pubClipId])

  useEffect(() => {
    loadAll().catch(() => {})
  }, [loadAll])

  async function handleCreateCampaign(e: React.FormEvent) {
    e.preventDefault()
    if (!cName.trim()) return
    const fd = new FormData()
    fd.append('name', cName.trim())
    fd.append('client_or_source', cClient.trim())
    fd.append('rate_type', cRateType)
    fd.append('rate_amount', cRate || '0')
    fd.append('total_budget', cBudget || '0')
    fd.append('default_content_type', cGenre)
    fd.append('default_aspect_ratio', cRatio)
    fd.append('default_split_retention', String(cSplitRet))
    if (cBrief.trim()) fd.append('brief_text', cBrief.trim())
    await createCampaignFull(fd)
    setCName('')
    setCBrief('')
    await loadAll()
    onRefresh()
  }

  async function handleSyncViews() {
    setSyncing(true)
    setSyncMsg(null)
    try {
      const res = await syncAllViews()
      setSyncMsg(`Synced ${res.synced} publication(s)${res.errors.length ? ` · ${res.errors.length} warning(s)` : ''}`)
      await loadAll()
      onRefresh()
    } finally {
      setSyncing(false)
    }
  }

  async function handleScanAccounts() {
    setScanning(true)
    try {
      const res = await scanAccounts()
      setSuggestions(res.suggestions || [])
    } finally {
      setScanning(false)
    }
  }

  async function handleLinkPub(e: React.FormEvent) {
    e.preventDefault()
    if (!pubClipId || !pubUrl.trim()) return
    await createPublication({ clip_id: pubClipId, platform: pubPlatform, published_url: pubUrl.trim() })
    setPubUrl('')
    await loadAll()
    onRefresh()
  }

  async function handleAddPayout(e: React.FormEvent) {
    e.preventDefault()
    if (!payCampId || !payAmount) return
    await createPayout({
      campaign_id: payCampId,
      amount: Number(payAmount),
      status: 'pending',
      period_month: payMonth,
    })
    setPayAmount('')
    await loadAll()
  }

  const summary = ledger?.telemetry?.summary

  return (
    <div className="space-y-8">
      {/* Top Action Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 p-4 rounded-2xl bg-zinc-900/70 border border-zinc-800">
        <div className="text-xs text-zinc-300">
          <span className="font-semibold text-amber-300">{accounts.length}</span> Connected Account(s) ·{' '}
          <span className="font-semibold text-cyan-300">{publications.length}</span> Tracked Publication(s)
          {syncMsg && <span className="ml-3 text-emerald-400">{syncMsg}</span>}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={handleScanAccounts}
            disabled={scanning || accounts.length === 0}
            className="px-3 py-1.5 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-xs font-medium inline-flex items-center gap-1.5 disabled:opacity-40"
          >
            {scanning ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Search className="h-3.5 w-3.5" />}
            Scan Linked Accounts
          </button>
          <button
            type="button"
            onClick={handleSyncViews}
            disabled={syncing || publications.length === 0}
            className="px-3 py-1.5 rounded-lg bg-amber-400 text-zinc-950 hover:bg-amber-300 text-xs font-bold inline-flex items-center gap-1.5 disabled:opacity-40"
          >
            {syncing ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
            Sync Views Now
          </button>
          <a
            href="/api/ledger/export.csv"
            download
            className="px-3 py-1.5 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-xs font-medium inline-flex items-center gap-1.5"
          >
            <Download className="h-3.5 w-3.5" /> Export CSV
          </a>
        </div>
      </div>

      {/* Summary Stat Tiles */}
      <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
        {[
          ['Total Views', (summary?.total_views ?? 0).toLocaleString()],
          ['Likes / Shares', `${(summary?.total_likes ?? 0).toLocaleString()} / ${(summary?.total_shares ?? 0).toLocaleString()}`],
          ['Est. Earnings', `$${(summary?.calculated_earnings ?? 0).toFixed(2)}`],
          ['Effective $/1K', `$${(summary?.effective_rpm ?? 0).toFixed(2)}`],
          ['Paid / Pending', `$${(summary?.paid_total ?? 0).toFixed(0)} / $${(summary?.pending_total ?? 0).toFixed(0)}`],
        ].map(([label, val]) => (
          <div key={String(label)} className="p-4 rounded-xl bg-zinc-900/70 border border-zinc-800">
            <div className="text-[11px] uppercase text-zinc-500">{label}</div>
            <div className="text-lg font-bold text-zinc-100 mt-1">{val}</div>
          </div>
        ))}
      </div>

      {/* Auto-Discovered Account Videos */}
      {suggestions.length > 0 && (
        <div className="p-5 rounded-2xl bg-zinc-900/70 border border-cyan-500/30 space-y-3">
          <div className="text-sm font-semibold text-cyan-300">
            Discovered Videos from Linked Accounts ({suggestions.length})
          </div>
          <div className="space-y-2 max-h-60 overflow-y-auto">
            {suggestions.map((s, i) => (
              <div key={i} className="p-3 rounded-xl bg-zinc-950 border border-zinc-800 flex flex-wrap items-center justify-between gap-2 text-xs">
                <div>
                  <span className="px-1.5 py-0.5 rounded bg-zinc-800 uppercase text-[10px] mr-2">{s.platform}</span>
                  <span className="font-semibold text-zinc-100">{s.video_title}</span>
                  <span className="text-zinc-400 ml-2">({s.views.toLocaleString()} views)</span>
                  {s.suggested_clip_title && (
                    <div className="text-[11px] text-emerald-400 mt-0.5">
                      Suggested match ({s.match_confidence}%): {s.suggested_clip_title}
                    </div>
                  )}
                </div>
                {s.suggested_clip_id && (
                  <button
                    type="button"
                    onClick={async () => {
                      await createPublication({
                        clip_id: s.suggested_clip_id,
                        platform: s.platform,
                        published_url: s.published_url,
                        account_id: s.account_id,
                      })
                      setSuggestions((prev) => prev.filter((_, idx) => idx !== i))
                      await loadAll()
                    }}
                    className="px-2.5 py-1 rounded bg-emerald-500/20 hover:bg-emerald-500/30 text-emerald-300 font-semibold"
                  >
                    Link to Clip #{s.suggested_clip_id}
                  </button>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Monthly P&L & 90-Day Cadence Calendar */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="p-5 rounded-2xl bg-zinc-900/70 border border-zinc-800 space-y-3">
          <div className="text-sm font-semibold flex items-center gap-2">
            <TrendingUp className="h-4 w-4 text-amber-400" /> Monthly P&amp;L Breakdown
          </div>
          {(ledger?.monthly_pnl ?? []).length === 0 ? (
            <div className="text-xs text-zinc-500 py-6 text-center">No payouts logged yet.</div>
          ) : (
            <div className="space-y-2">
              {(ledger?.monthly_pnl ?? []).map((m: any) => {
                const total = Object.values(m.breakdown as Record<string, number>).reduce((a, b) => a + b, 0)
                return (
                  <div key={m.month} className="space-y-1 text-xs">
                    <div className="flex justify-between text-zinc-300">
                      <span className="font-mono">{m.month}</span>
                      <span className="font-bold text-emerald-400">${total.toFixed(2)}</span>
                    </div>
                    <div className="h-3 rounded-full bg-zinc-950 overflow-hidden flex">
                      {Object.entries(m.breakdown as Record<string, number>).map(([cname, amt], idx) => (
                        <div
                          key={cname}
                          title={`${cname}: $${amt.toFixed(2)}`}
                          style={{ width: `${Math.max(8, (amt / Math.max(1, total)) * 100)}%` }}
                          className={idx % 2 === 0 ? 'bg-amber-400' : 'bg-cyan-400'}
                        />
                      ))}
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </div>

        <div className="p-5 rounded-2xl bg-zinc-900/70 border border-zinc-800 space-y-3">
          <div className="text-sm font-semibold flex items-center gap-2">
            <CalendarDays className="h-4 w-4 text-emerald-400" /> 90-Day Posting Cadence Heatmap
          </div>
          <div className="flex flex-wrap gap-1">
            {heatmap.map((d) => (
              <div
                key={d.date}
                title={`${d.date}: ${d.count} post(s)`}
                className={`h-3.5 w-3.5 rounded-sm ${
                  d.count === 0
                    ? 'bg-zinc-800'
                    : d.count === 1
                      ? 'bg-emerald-700'
                      : d.count === 2
                        ? 'bg-emerald-500'
                        : 'bg-emerald-300'
                }`}
              />
            ))}
          </div>
          <div className="text-[11px] text-zinc-500">
            Active posting days (30d): {summary?.active_posting_days_30d ?? 0}
          </div>
        </div>
      </div>

      {/* Campaign Hub */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <form onSubmit={handleCreateCampaign} className="lg:col-span-5 p-5 rounded-2xl bg-zinc-900/70 border border-zinc-800 space-y-3">
          <div className="text-sm font-semibold flex items-center gap-2">
            <Briefcase className="h-4 w-4 text-amber-400" /> New Campaign
          </div>
          <input
            type="text"
            required
            value={cName}
            onChange={(e) => setCName(e.target.value)}
            placeholder="Campaign Name (e.g. Acme Podcast Clips)"
            className="w-full px-3 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-xs"
          />
          <input
            type="text"
            value={cClient}
            onChange={(e) => setCClient(e.target.value)}
            placeholder="Client / Source (Whop, Direct, Owned)"
            className="w-full px-3 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-xs"
          />
          <div className="grid grid-cols-3 gap-2">
            <select value={cRateType} onChange={(e) => setCRateType(e.target.value)} className="px-2 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-xs">
              <option value="rpm">$/1K Views</option>
              <option value="flat">Flat Fee</option>
            </select>
            <input type="number" step="0.1" value={cRate} onChange={(e) => setCRate(e.target.value)} placeholder="Rate $" className="px-2 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-xs" />
            <input type="number" value={cBudget} onChange={(e) => setCBudget(e.target.value)} placeholder="Budget Cap $" className="px-2 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-xs" />
          </div>
          <div className="grid grid-cols-2 gap-2">
            <select value={cGenre} onChange={(e) => setCGenre(e.target.value)} className="px-2 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-xs">
              {GENRE_PRESETS.map((g) => (
                <option key={g.id} value={g.id}>{g.shortLabel}</option>
              ))}
            </select>
            <select value={cRatio} onChange={(e) => setCRatio(e.target.value)} className="px-2 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-xs">
              {ASPECT_RATIO_PRESETS.map((a) => (
                <option key={a.id} value={a.id}>{a.id}</option>
              ))}
            </select>
          </div>
          <label className="inline-flex items-center gap-2 text-xs text-zinc-400">
            <input type="checkbox" checked={cSplitRet} onChange={(e) => setCSplitRet(e.target.checked)} className="accent-cyan-400" />
            Default Split-Screen Retention
          </label>
          <textarea
            rows={2}
            value={cBrief}
            onChange={(e) => setCBrief(e.target.value)}
            placeholder="Campaign brief / brand guidelines..."
            className="w-full px-3 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-xs"
          />
          <button type="submit" className="w-full py-2 rounded-lg bg-amber-400 text-zinc-950 font-semibold text-xs hover:bg-amber-300 inline-flex items-center justify-center gap-1.5">
            <Plus className="h-3.5 w-3.5" /> Create Campaign
          </button>
        </form>

        <div className="lg:col-span-7 space-y-3">
          {campaigns.length === 0 ? (
            <div className="p-8 rounded-2xl border border-dashed border-zinc-800 text-center text-xs text-zinc-500">
              No campaigns created yet.
            </div>
          ) : (
            campaigns.map((c) => (
              <div key={c.id} className="p-4 rounded-2xl bg-zinc-900/70 border border-zinc-800 flex flex-wrap items-center justify-between gap-3">
                <div>
                  <div className="font-semibold text-sm">{c.name}</div>
                  <div className="text-xs text-zinc-400 mt-0.5">
                    {c.client_or_source} · {c.rate_type === 'rpm' ? `$${c.rate_amount}/1K` : `$${c.rate_amount} flat`} · {c.default_content_type} · {c.default_aspect_ratio}
                  </div>
                </div>
                <div className="text-right text-xs">
                  <div className="font-bold text-emerald-400">${c.calculated_earnings.toFixed(2)}</div>
                  <div className="text-zinc-400">{c.tracked_views.toLocaleString()} views · Eff ${c.effective_rpm.toFixed(2)}/1K</div>
                </div>
              </div>
            ))
          )}
        </div>
      </div>

      {/* Link Published Clip URL + Payouts */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <form onSubmit={handleLinkPub} className="p-5 rounded-2xl bg-zinc-900/70 border border-zinc-800 space-y-3">
          <div className="text-sm font-semibold flex items-center gap-2">
            <Link2 className="h-4 w-4 text-cyan-400" /> Track Published Clip URL (YouTube / TikTok)
          </div>
          <div className="grid grid-cols-2 gap-2">
            <select value={pubClipId} onChange={(e) => setPubClipId(Number(e.target.value))} className="px-2 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-xs">
              {clips.map((c) => (
                <option key={c.id} value={c.id}>#{c.id} {c.headline || c.title}</option>
              ))}
            </select>
            <select value={pubPlatform} onChange={(e) => setPubPlatform(e.target.value)} className="px-2 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-xs">
              <option value="youtube">YouTube Shorts</option>
              <option value="tiktok">TikTok</option>
              <option value="reels">Instagram Reels</option>
              <option value="x">X (Twitter)</option>
            </select>
          </div>
          <input
            type="url"
            required
            value={pubUrl}
            onChange={(e) => setPubUrl(e.target.value)}
            placeholder="https://youtube.com/shorts/... or https://tiktok.com/@user/video/..."
            className="w-full px-3 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-xs"
          />
          <button type="submit" className="px-4 py-2 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-xs font-semibold">
            Link Publication
          </button>

          <div className="space-y-1.5 pt-2 max-h-40 overflow-y-auto">
            {publications.map((p) => (
              <div key={p.id} className="flex items-center justify-between text-xs p-2 rounded-lg bg-zinc-950 border border-zinc-800">
                <a href={p.published_url} target="_blank" rel="noreferrer" className="text-cyan-300 hover:underline inline-flex items-center gap-1 truncate max-w-[220px]">
                  <span className="uppercase text-[10px] px-1 rounded bg-zinc-800 text-zinc-300">{p.platform}</span>
                  Clip #{p.clip_id} <ExternalLink className="h-3 w-3" />
                </a>
                <span className="text-zinc-300 font-mono">{p.views.toLocaleString()} views · {p.likes}♥</span>
              </div>
            ))}
          </div>
        </form>

        <div className="p-5 rounded-2xl bg-zinc-900/70 border border-zinc-800 space-y-3">
          <div className="text-sm font-semibold">Payouts Ledger</div>
          <form onSubmit={handleAddPayout} className="grid grid-cols-4 gap-2">
            <select value={payCampId} onChange={(e) => setPayCampId(Number(e.target.value))} className="px-2 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-xs">
              {campaigns.map((c) => (
                <option key={c.id} value={c.id}>{c.name}</option>
              ))}
            </select>
            <input type="number" step="0.01" required value={payAmount} onChange={(e) => setPayAmount(e.target.value)} placeholder="$ Amount" className="px-2 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-xs" />
            <input type="month" value={payMonth} onChange={(e) => setPayMonth(e.target.value)} className="px-2 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-xs" />
            <button type="submit" className="px-3 py-2 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 text-emerald-300 text-xs font-semibold">
              Log Payout
            </button>
          </form>

          <div className="space-y-1.5 max-h-48 overflow-y-auto">
            {(ledger?.payouts ?? []).map((p: any) => (
              <div key={p.id} className="flex items-center justify-between text-xs p-2.5 rounded-lg bg-zinc-950 border border-zinc-800">
                <div>
                  <span className="font-semibold text-zinc-200">{p.campaign_name}</span>
                  <span className="text-zinc-500 ml-2">{p.period_month}</span>
                </div>
                <div className="flex items-center gap-2">
                  <span className="font-bold text-emerald-400">${Number(p.amount).toFixed(2)}</span>
                  <select
                    value={p.status}
                    onChange={async (e) => {
                      await updatePayoutStatus(p.id, e.target.value)
                      await loadAll()
                    }}
                    className="px-1.5 py-0.5 rounded bg-zinc-900 border border-zinc-700 text-[11px]"
                  >
                    <option value="pending">Pending</option>
                    <option value="approved">Approved</option>
                    <option value="paid">Paid</option>
                  </select>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}
