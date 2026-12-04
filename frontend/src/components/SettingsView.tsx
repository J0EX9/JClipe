import { useCallback, useEffect, useState } from 'react'
import {
  Activity,
  Bell,
  Database,
  HardDrive,
  Plus,
  Send,
  Settings,
  Trash2,
  UserCheck,
} from 'lucide-react'
import {
  backupDatabase,
  cleanupStorage,
  createAccount,
  deleteAccount,
  getNotificationsConfig,
  getSettingsStatus,
  getStorageBreakdown,
  getSystemHealth,
  listAccounts,
  saveNotificationsConfig,
  testDiscordWebhook,
  type ConnectedAccount,
  type SettingsStatus,
} from '../api/client'

export function SettingsView() {
  const [status, setStatus] = useState<SettingsStatus | null>(null)
  const [sysHealth, setSysHealth] = useState<any>(null)
  const [storage, setStorage] = useState<any>(null)
  const [notif, setNotif] = useState<any>(null)
  const [accounts, setAccounts] = useState<ConnectedAccount[]>([])
  const [platform, setPlatform] = useState('youtube')
  const [handle, setHandle] = useState('')
  const [channelUrl, setChannelUrl] = useState('')
  const [actionMsg, setActionMsg] = useState<string | null>(null)

  const load = useCallback(async () => {
    const [s, a, sh, sb, nf] = await Promise.all([
      getSettingsStatus(),
      listAccounts(),
      getSystemHealth(false),
      getStorageBreakdown(),
      getNotificationsConfig(),
    ])
    setStatus(s)
    setAccounts(a)
    setSysHealth(sh)
    setStorage(sb)
    setNotif(nf)
  }, [])

  useEffect(() => {
    load().catch(() => {})
  }, [load])

  async function handleAddAccount(e: React.FormEvent) {
    e.preventDefault()
    if (!handle.trim() || !channelUrl.trim()) return
    await createAccount({ platform, handle: handle.trim(), channel_url: channelUrl.trim() })
    setHandle('')
    setChannelUrl('')
    await load()
  }

  return (
    <div className="space-y-6">
      {actionMsg && (
        <div className="p-3 rounded-xl bg-emerald-500/15 border border-emerald-500/30 text-xs text-emerald-300">
          {actionMsg}
        </div>
      )}

      {/* System Health Diagnostics */}
      {sysHealth && (
        <div className="p-5 rounded-2xl bg-zinc-900/70 border border-zinc-800 space-y-3">
          <div className="flex items-center justify-between">
            <div className="text-sm font-semibold flex items-center gap-2">
              <Activity className="h-4 w-4 text-emerald-400" /> System Diagnostics &amp; Health
            </div>
            <button
              type="button"
              onClick={async () => {
                const res = await getSystemHealth(true)
                setSysHealth(res)
                setActionMsg(`AI Router Ping: ${res.ai_router.ping_result}`)
              }}
              className="px-3 py-1 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-xs font-medium"
            >
              Ping AI Router
            </button>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-4 gap-3 text-xs">
            <div className="p-3 rounded-xl bg-zinc-950 border border-zinc-800 space-y-1">
              <div className="text-zinc-400 font-semibold">FFmpeg &amp; GPU</div>
              <div>FFmpeg: <span className={sysHealth.ffmpeg.available ? 'text-emerald-400' : 'text-rose-400'}>{sysHealth.ffmpeg.available ? 'OK' : 'Missing'}</span></div>
              <div>Encoder: <span className="text-amber-300">{sysHealth.ffmpeg.hw_encoder}</span></div>
            </div>
            <div className="p-3 rounded-xl bg-zinc-950 border border-zinc-800 space-y-1">
              <div className="text-zinc-400 font-semibold">yt-dlp &amp; Cookies</div>
              <div>Version: <span className="text-zinc-200">{sysHealth.yt_dlp.version || 'N/A'}</span></div>
              <div>Node EJS: <span className={sysHealth.yt_dlp.node_ejs_available ? 'text-emerald-400' : 'text-rose-400'}>{sysHealth.yt_dlp.node_ejs_available ? 'OK' : 'Missing'}</span></div>
              <div>Cookies: <span className={sysHealth.yt_dlp.cookies_present ? 'text-emerald-400' : 'text-amber-400'}>{sysHealth.yt_dlp.cookies_present ? 'Loaded' : 'Missing'}</span></div>
            </div>
            <div className="p-3 rounded-xl bg-zinc-950 border border-zinc-800 space-y-1">
              <div className="text-zinc-400 font-semibold">AIRouter</div>
              <div>Gemini Keys: <span className="text-emerald-400">{sysHealth.ai_router.gemini_keys}</span></div>
              <div>OpenRouter: <span className={sysHealth.ai_router.openrouter_configured ? 'text-emerald-400' : 'text-zinc-500'}>{sysHealth.ai_router.openrouter_configured ? 'Ready' : 'Not Set'}</span></div>
            </div>
            <div className="p-3 rounded-xl bg-zinc-950 border border-zinc-800 space-y-1">
              <div className="text-zinc-400 font-semibold">Whisper &amp; Playwright</div>
              <div>Groq / Local: <span className="text-zinc-200">{sysHealth.transcription.groq_configured ? 'Groq + Local' : sysHealth.transcription.local_model}</span></div>
              <div>Playwright: <span className={sysHealth.playwright_ready ? 'text-emerald-400' : 'text-rose-400'}>{sysHealth.playwright_ready ? 'Ready' : 'Missing'}</span></div>
            </div>
          </div>
        </div>
      )}

      {/* Discord Webhook Alerts */}
      {notif && (
        <div className="p-5 rounded-2xl bg-zinc-900/70 border border-zinc-800 space-y-3">
          <div className="flex items-center justify-between">
            <div className="text-sm font-semibold flex items-center gap-2">
              <Bell className="h-4 w-4 text-amber-400" /> Discord Webhook Alerts
            </div>
            <button
              type="button"
              onClick={async () => {
                try {
                  await testDiscordWebhook()
                  setActionMsg('Test Discord notification sent!')
                } catch (err) {
                  setActionMsg(err instanceof Error ? err.message : 'Test failed')
                }
              }}
              className="px-3 py-1 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-xs inline-flex items-center gap-1"
            >
              <Send className="h-3 w-3" /> Send Test Notification
            </button>
          </div>
          <div className="flex flex-wrap gap-2">
            <input
              type="url"
              value={notif.discord_webhook_url || ''}
              onChange={(e) => setNotif({ ...notif, discord_webhook_url: e.target.value })}
              placeholder="https://discord.com/api/webhooks/..."
              className="flex-1 min-w-[260px] px-3 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-xs"
            />
            <button
              type="button"
              onClick={async () => {
                const saved = await saveNotificationsConfig(notif)
                setNotif(saved)
                setActionMsg('Discord notification settings saved.')
              }}
              className="px-4 py-2 rounded-lg bg-amber-400 text-zinc-950 font-semibold text-xs hover:bg-amber-300"
            >
              Save Webhook
            </button>
          </div>
          <div className="flex flex-wrap gap-4 text-xs text-zinc-300">
            {[
              ['watchlist_complete', 'Auto-Pilot Watchlist Queued'],
              ['batch_render_complete', 'Batch Render Queued'],
              ['view_milestones', 'View Milestones (10K / 50K / 100K)'],
            ].map(([k, lbl]) => (
              <label key={k} className="inline-flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={Boolean(notif[k])}
                  onChange={(e) => setNotif({ ...notif, [k]: e.target.checked })}
                  className="accent-amber-400"
                />
                {lbl}
              </label>
            ))}
          </div>
        </div>
      )}

      {/* Storage Manager & DB Backups */}
      {storage && (
        <div className="p-5 rounded-2xl bg-zinc-900/70 border border-zinc-800 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="text-sm font-semibold flex items-center gap-2">
              <HardDrive className="h-4 w-4 text-cyan-400" /> Storage Manager ({storage.total_mb} MB)
            </div>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={async () => {
                  const res = await cleanupStorage('cache')
                  setActionMsg(`Cleared ${res.deleted_files} cache file(s) (${res.freed_mb} MB freed).`)
                  await load()
                }}
                className="px-3 py-1 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-xs"
              >
                Clear Reframe Cache
              </button>
              <button
                type="button"
                onClick={async () => {
                  const res = await cleanupStorage('old_renders', 7)
                  setActionMsg(`Purged ${res.deleted_files} old render(s) (${res.freed_mb} MB freed).`)
                  await load()
                }}
                className="px-3 py-1 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-xs"
              >
                Purge Renders &gt; 7d
              </button>
              <button
                type="button"
                onClick={async () => {
                  const res = await backupDatabase()
                  setActionMsg(`SQLite backup saved: ./storage/backups/${res.filename} (${res.size_mb} MB)`)
                  await load()
                }}
                className="px-3 py-1 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 text-emerald-300 text-xs font-semibold inline-flex items-center gap-1"
              >
                <Database className="h-3 w-3" /> Backup SQLite DB
              </button>
            </div>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 md:grid-cols-7 gap-2 text-xs">
            {Object.entries(storage.folders || {}).map(([name, info]: [string, any]) => (
              <div key={name} className="p-2.5 rounded-xl bg-zinc-950 border border-zinc-800">
                <div className="text-zinc-400 capitalize">{name}</div>
                <div className="font-bold text-zinc-100">{info.mb} MB</div>
                <div className="text-[10px] text-zinc-500">{info.files} files</div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Connected YouTube & TikTok Accounts */}
      <div className="p-5 rounded-2xl bg-zinc-900/70 border border-zinc-800 space-y-4">
        <div className="text-sm font-semibold flex items-center gap-2">
          <UserCheck className="h-4 w-4 text-cyan-400" /> Connected YouTube &amp; TikTok Accounts
        </div>
        <form onSubmit={handleAddAccount} className="grid grid-cols-1 md:grid-cols-4 gap-2">
          <select value={platform} onChange={(e) => setPlatform(e.target.value)} className="px-3 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-xs">
            <option value="youtube">YouTube</option>
            <option value="tiktok">TikTok</option>
          </select>
          <input
            type="text"
            required
            value={handle}
            onChange={(e) => setHandle(e.target.value)}
            placeholder="@handle"
            className="px-3 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-xs"
          />
          <input
            type="url"
            required
            value={channelUrl}
            onChange={(e) => setChannelUrl(e.target.value)}
            placeholder="https://youtube.com/@handle or https://tiktok.com/@handle"
            className="px-3 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-xs"
          />
          <button type="submit" className="px-4 py-2 rounded-lg bg-amber-400 text-zinc-950 font-semibold text-xs hover:bg-amber-300 inline-flex items-center justify-center gap-1.5">
            <Plus className="h-3.5 w-3.5" /> Link Account
          </button>
        </form>

        <div className="space-y-2">
          {accounts.map((acc) => (
            <div key={acc.id} className="p-3 rounded-xl bg-zinc-950 border border-zinc-800 flex items-center justify-between text-xs">
              <div>
                <span className="px-1.5 py-0.5 rounded bg-zinc-800 uppercase text-[10px] mr-2">{acc.platform}</span>
                <span className="font-semibold text-zinc-100">{acc.handle}</span>
                <span className="text-zinc-500 ml-2">{acc.channel_url}</span>
              </div>
              <button
                type="button"
                onClick={async () => {
                  await deleteAccount(acc.id)
                  await load()
                }}
                className="p-1.5 rounded bg-rose-500/15 text-rose-300 hover:bg-rose-500/25"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            </div>
          ))}
        </div>
      </div>

      {status && (
        <div className="p-4 rounded-2xl bg-zinc-900/70 border border-zinc-800 text-xs text-zinc-400 flex flex-wrap gap-4">
          <span className="inline-flex items-center gap-1.5 text-zinc-200 font-semibold">
            <Settings className="h-3.5 w-3.5 text-amber-400" /> Runtime Config:
          </span>
          <span>Sync Interval: {status.metrics_sync_interval_hours}h</span>
          <span>Max Concurrent Jobs: {status.max_concurrent_jobs}</span>
          <span>YouTube API v3: {status.youtube_api_configured ? 'Active' : 'yt-dlp fallback'}</span>
        </div>
      )}
    </div>
  )
}
