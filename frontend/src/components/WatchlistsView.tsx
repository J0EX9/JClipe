import { useCallback, useEffect, useState } from 'react'
import { Loader2, Plus, Radio, RefreshCw, Trash2 } from 'lucide-react'
import {
  addWatchlist,
  checkWatchlistsNow,
  deleteWatchlist,
  listCampaignsFull,
  listWatchlists,
  toggleWatchlist,
  type CampaignFull,
  type WatchlistItem,
} from '../api/client'
import { GENRE_PRESETS } from '../constants/genres'
import { ASPECT_RATIO_PRESETS } from '../constants/aspectRatios'

interface WatchlistsViewProps {
  onRefresh: () => void
}

export function WatchlistsView({ onRefresh }: WatchlistsViewProps) {
  const [items, setItems] = useState<WatchlistItem[]>([])
  const [campaigns, setCampaigns] = useState<CampaignFull[]>([])
  const [channelName, setChannelName] = useState('')
  const [channelId, setChannelId] = useState('')
  const [rssUrl, setRssUrl] = useState('')
  const [sourceType, setSourceType] = useState('channel')
  const [contentType, setContentType] = useState('podcast')
  const [aspectRatio, setAspectRatio] = useState('9:16')
  const [splitRetention, setSplitRetention] = useState(false)
  const [campaignId, setCampaignId] = useState<string>('')
  const [checking, setChecking] = useState(false)
  const [checkMsg, setCheckMsg] = useState<string | null>(null)

  const load = useCallback(async () => {
    const [w, c] = await Promise.all([listWatchlists(), listCampaignsFull()])
    setItems(w)
    setCampaigns(c)
  }, [])

  useEffect(() => {
    load().catch(() => {})
  }, [load])

  async function handleAdd(e: React.FormEvent) {
    e.preventDefault()
    if (!channelName.trim() || !channelId.trim()) return
    await addWatchlist({
      channel_name: channelName.trim(),
      channel_id: channelId.trim(),
      rss_url: rssUrl.trim(),
      source_type: sourceType,
      content_type: contentType,
      aspect_ratio: aspectRatio,
      split_retention: splitRetention,
      campaign_id: campaignId ? Number(campaignId) : null,
    })
    setChannelName('')
    setChannelId('')
    setRssUrl('')
    await load()
  }

  async function handleCheckNow() {
    setChecking(true)
    setCheckMsg(null)
    try {
      const res = await checkWatchlistsNow()
      setCheckMsg(`Checked ${res.checked} watchlist(s) · Queued ${res.queued.length} new video(s)`)
      await load()
      onRefresh()
    } finally {
      setChecking(false)
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3 p-4 rounded-2xl bg-zinc-900/70 border border-zinc-800">
        <div className="text-xs text-zinc-300">
          Monitors YouTube channels &amp; playlists automatically and queues new uploads as ready-to-preview drafts.
          {checkMsg && <span className="ml-3 text-emerald-400 font-medium">{checkMsg}</span>}
        </div>
        <button
          type="button"
          onClick={handleCheckNow}
          disabled={checking}
          className="px-3.5 py-2 rounded-lg bg-amber-400 text-zinc-950 hover:bg-amber-300 text-xs font-bold inline-flex items-center gap-1.5"
        >
          {checking ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
          Check Watchlists Now
        </button>
      </div>

      <form onSubmit={handleAdd} className="p-5 rounded-2xl bg-zinc-900/70 border border-zinc-800 space-y-3">
        <div className="text-sm font-semibold flex items-center gap-2">
          <Radio className="h-4 w-4 text-amber-400" /> Add YouTube Channel / Playlist to Watchlist
        </div>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          <input
            type="text"
            required
            value={channelName}
            onChange={(e) => setChannelName(e.target.value)}
            placeholder="Channel / Show Name"
            className="px-3 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-xs"
          />
          <input
            type="text"
            required
            value={channelId}
            onChange={(e) => setChannelId(e.target.value)}
            placeholder="Channel ID (UC...) or Playlist ID"
            className="px-3 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-xs"
          />
          <input
            type="url"
            value={rssUrl}
            onChange={(e) => setRssUrl(e.target.value)}
            placeholder="RSS URL or Playlist URL (optional for UC...)"
            className="px-3 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-xs"
          />
        </div>
        <div className="grid grid-cols-2 md:grid-cols-5 gap-2">
          <select value={sourceType} onChange={(e) => setSourceType(e.target.value)} className="px-2 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-xs">
            <option value="channel">YouTube Channel</option>
            <option value="playlist">YouTube Playlist</option>
          </select>
          <select value={contentType} onChange={(e) => setContentType(e.target.value)} className="px-2 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-xs">
            {GENRE_PRESETS.map((g) => (
              <option key={g.id} value={g.id}>{g.shortLabel}</option>
            ))}
          </select>
          <select value={aspectRatio} onChange={(e) => setAspectRatio(e.target.value)} className="px-2 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-xs">
            {ASPECT_RATIO_PRESETS.map((a) => (
              <option key={a.id} value={a.id}>{a.id}</option>
            ))}
          </select>
          <select value={campaignId} onChange={(e) => setCampaignId(e.target.value)} className="px-2 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-xs">
            <option value="">No Campaign</option>
            {campaigns.map((c) => (
              <option key={c.id} value={c.id}>{c.name}</option>
            ))}
          </select>
          <label className="inline-flex items-center gap-2 px-2 text-xs text-zinc-300">
            <input type="checkbox" checked={splitRetention} onChange={(e) => setSplitRetention(e.target.checked)} className="accent-cyan-400" />
            Split Retention
          </label>
        </div>
        <button type="submit" className="px-4 py-2 rounded-lg bg-amber-400 text-zinc-950 font-semibold text-xs hover:bg-amber-300 inline-flex items-center gap-1.5">
          <Plus className="h-3.5 w-3.5" /> Add to Watchlist
        </button>
      </form>

      <div className="space-y-2">
        {items.map((w) => (
          <div key={w.id} className="p-4 rounded-2xl bg-zinc-900/70 border border-zinc-800 flex flex-wrap items-center justify-between gap-3 text-xs">
            <div>
              <div className="font-semibold text-sm text-zinc-100">{w.channel_name}</div>
              <div className="text-zinc-400 mt-0.5">
                {w.source_type} · {w.content_type} · {w.aspect_ratio} {w.split_retention ? '· Split Retention' : ''}
                {w.last_video_id && ` · Last Video: ${w.last_video_id}`}
              </div>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={async () => {
                  await toggleWatchlist(w.id, !w.enabled)
                  await load()
                }}
                className={`px-3 py-1 rounded-lg font-medium ${
                  w.enabled ? 'bg-emerald-500/20 text-emerald-300' : 'bg-zinc-800 text-zinc-400'
                }`}
              >
                {w.enabled ? 'Active' : 'Paused'}
              </button>
              <button
                type="button"
                onClick={async () => {
                  await deleteWatchlist(w.id)
                  await load()
                }}
                className="p-1.5 rounded-lg bg-rose-500/15 text-rose-300 hover:bg-rose-500/25"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
