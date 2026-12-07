import { useCallback, useEffect, useState } from 'react'
import {
  Activity,
  Bot,
  Briefcase,
  Clapperboard,
  Film,
  Layers,
  Palette,
  Radio,
  Settings,
} from 'lucide-react'
import {
  fetchFinishingPresets,
  fetchHealth,
  listClips,
  listJobs,
  listProjects,
  listStylePacks,
  type Clip,
  type FinishingPresets,
  type HealthStatus,
  type Job,
  type Project,
  type StylePack,
} from './api/client'
import { StudioView } from './components/StudioView'
import { JobsView } from './components/JobsView'
import { TimelineEditorView } from './components/TimelineEditorView'
import { StylePacksView } from './components/StylePacksView'
import { CampaignsLedgerView } from './components/CampaignsLedgerView'
import { WatchlistsView } from './components/WatchlistsView'
import { CoachView } from './components/CoachView'
import { SettingsView } from './components/SettingsView'

type NavTab =
  | 'studio'
  | 'editor'
  | 'styles'
  | 'campaigns'
  | 'watchlists'
  | 'coach'
  | 'jobs'
  | 'settings'

const NAV_ITEMS: { id: NavTab; label: string; icon: typeof Clapperboard }[] = [
  { id: 'studio', label: 'Studio / Projects', icon: Clapperboard },
  { id: 'editor', label: 'Timeline Editor', icon: Film },
  { id: 'styles', label: 'Style Packs & B-Roll', icon: Palette },
  { id: 'campaigns', label: 'Campaigns & Ledger', icon: Briefcase },
  { id: 'watchlists', label: 'Auto-Pilot Watchlists', icon: Radio },
  { id: 'coach', label: 'AI Coach', icon: Bot },
  { id: 'jobs', label: 'Job Queue', icon: Layers },
  { id: 'settings', label: 'Settings', icon: Settings },
]

export default function App() {
  const [activeTab, setActiveTab] = useState<NavTab>('studio')
  const [health, setHealth] = useState<HealthStatus | null>(null)
  const [healthError, setHealthError] = useState<string | null>(null)
  const [projects, setProjects] = useState<Project[]>([])
  const [clips, setClips] = useState<Clip[]>([])
  const [jobs, setJobs] = useState<Job[]>([])
  const [stylePacks, setStylePacks] = useState<StylePack[]>([])
  const [finishingPresets, setFinishingPresets] = useState<FinishingPresets | null>(null)
  const [selectedProjectId, setSelectedProjectId] = useState<number | null>(null)
  const [editorClipId, setEditorClipId] = useState<number | null>(null)

  const refreshData = useCallback(async () => {
    try {
      const [p, c, j, sp] = await Promise.all([
        listProjects(),
        listClips(),
        listJobs(),
        listStylePacks(),
      ])
      setProjects(p)
      setClips(c)
      setJobs(j)
      setStylePacks(sp)
    } catch {
      // Backend might be restarting
    }
  }, [])

  useEffect(() => {
    fetchHealth()
      .then(setHealth)
      .catch((err) => setHealthError(err instanceof Error ? err.message : 'Backend offline'))
    fetchFinishingPresets().then(setFinishingPresets).catch(() => {})
    refreshData()
  }, [refreshData])

  // SSE live job updates with clean polling fallback while any job is queued or processing
  useEffect(() => {
    const hasActive = jobs.some((j) => j.status === 'queued' || j.status === 'processing')
    if (!hasActive) return

    let es: EventSource | null = null
    try {
      es = new EventSource('/api/jobs/stream')
      es.onmessage = (ev) => {
        try {
          const nextJobs = JSON.parse(ev.data) as Job[]
          setJobs(nextJobs)
          if (!nextJobs.some((j) => j.status === 'queued' || j.status === 'processing')) {
            refreshData()
          }
        } catch {
          // ignore malformed event
        }
      }
    } catch {
      // fallback below
    }

    const timer = setInterval(refreshData, 4000)
    return () => {
      if (es) es.close()
      clearInterval(timer)
    }
  }, [jobs.some((j) => j.status === 'queued' || j.status === 'processing'), refreshData])

  return (
    <div className="flex h-screen bg-zinc-950 text-zinc-100">
      {/* Sidebar */}
      <aside className="w-64 border-r border-zinc-800/80 bg-zinc-900/50 flex flex-col">
        <div className="p-5 border-b border-zinc-800/80 flex items-center gap-3">
          <div className="h-9 w-9 rounded-xl bg-amber-400 text-zinc-950 flex items-center justify-center font-black text-lg">
            J
          </div>
          <div>
            <div className="font-semibold tracking-tight text-zinc-100">JClipe OS</div>
            <div className="text-xs text-zinc-400">Local-First Studio</div>
          </div>
        </div>

        <nav className="flex-1 overflow-y-auto p-3 space-y-1">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon
            const active = activeTab === item.id
            return (
              <button
                key={item.id}
                onClick={() => setActiveTab(item.id)}
                className={`w-full flex items-center gap-3 px-3 py-2 rounded-lg text-sm font-medium transition-colors ${
                  active
                    ? 'bg-amber-400/15 text-amber-300 border border-amber-400/30'
                    : 'text-zinc-400 hover:text-zinc-100 hover:bg-zinc-800/60 border border-transparent'
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" />
                <span>{item.label}</span>
              </button>
            )
          })}
        </nav>

        <div className="p-4 border-t border-zinc-800/80 text-xs space-y-1.5">
          <div className="flex items-center justify-between text-zinc-400">
            <span className="flex items-center gap-1.5">
              <Activity className="h-3.5 w-3.5 text-emerald-400" />
              Engine Status
            </span>
            <span className={health?.status === 'ok' ? 'text-emerald-400 font-medium' : 'text-amber-400'}>
              {health ? health.status.toUpperCase() : healthError ? 'OFFLINE' : 'CHECKING...'}
            </span>
          </div>
          {health && (
            <div className="text-[11px] text-zinc-500 truncate">
              {health.models.flash} · {health.transcription_provider}
            </div>
          )}
        </div>
      </aside>

      {/* Main Content */}
      <main className="flex-1 overflow-y-auto p-8">
        <div className="max-w-6xl mx-auto space-y-6">
          <header className="flex items-center justify-between">
            <div>
              <h1 className="text-2xl font-bold tracking-tight">
                {NAV_ITEMS.find((n) => n.id === activeTab)?.label}
              </h1>
              <p className="text-sm text-zinc-400 mt-1">
                Local-First AI Clipping &amp; Business OS · Google Gemini + Whisper + MediaPipe + FFmpeg
              </p>
            </div>
            <span className="px-3 py-1 rounded-full text-xs font-medium bg-zinc-800 text-zinc-300 border border-zinc-700">
              100% Local-First · Zero SaaS Fees
            </span>
          </header>

          {activeTab === 'studio' && (
            <StudioView
              projects={projects}
              clips={clips}
              jobs={jobs}
              health={health}
              stylePacks={stylePacks}
              selectedProjectId={selectedProjectId}
              onSelectProject={setSelectedProjectId}
              onOpenEditor={(clipId) => {
                setEditorClipId(clipId)
                setActiveTab('editor')
              }}
              onRefresh={refreshData}
            />
          )}

          {activeTab === 'editor' && (
            <TimelineEditorView
              clips={clips}
              projects={projects}
              jobs={jobs}
              presets={finishingPresets}
              stylePacks={stylePacks}
              activeClipId={editorClipId}
              onSelectClip={setEditorClipId}
              onRefresh={refreshData}
            />
          )}

          {activeTab === 'styles' && (
            <StylePacksView stylePacks={stylePacks} onRefresh={refreshData} />
          )}

          {activeTab === 'campaigns' && (
            <CampaignsLedgerView clips={clips} onRefresh={refreshData} />
          )}

          {activeTab === 'watchlists' && <WatchlistsView onRefresh={refreshData} />}

          {activeTab === 'coach' && <CoachView />}

          {activeTab === 'jobs' && <JobsView jobs={jobs} onRefresh={refreshData} />}

          {activeTab === 'settings' && <SettingsView />}
        </div>
      </main>
    </div>
  )
}
