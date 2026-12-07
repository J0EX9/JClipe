import { useState } from 'react'
import {
  CheckCircle2,
  Download,
  FileText,
  Film,
  Link2,
  Loader2,
  Sparkles,
  Trash2,
  Upload,
  XCircle,
} from 'lucide-react'
import {
  batchClipAction,
  deleteProject,
  exportClip,
  ingestProject,
  renderClipsBatch,
  retranscribeProject,
  retryJob,
  updateClip,
  type CaptionStudioOptions,
  type Clip,
  type FramingMode,
  type HealthStatus,
  type Job,
  type Project,
  type StylePack,
} from '../api/client'
import { CaptionStudioPanel } from './CaptionStudioPanel'
import { ClipPreviewPlayer } from './ClipPreviewPlayer'
import { LiveJobTracker } from './LiveJobTracker'
import { PublishPackModal } from './PublishPackModal'
import {
  ASPECT_RATIO_PRESETS,
  getAspectPreset,
  type AspectRatioId,
} from '../constants/aspectRatios'
import { GENRE_PRESETS, getGenreLabel, type GenreId } from '../constants/genres'

interface StudioViewProps {
  projects: Project[]
  clips: Clip[]
  jobs: Job[]
  health?: HealthStatus | null
  stylePacks?: StylePack[]
  selectedProjectId: number | null
  onSelectProject: (id: number | null) => void
  onOpenEditor: (clipId: number) => void
  onRefresh: () => void
}

function formatTime(sec: number): string {
  const m = Math.floor(sec / 60)
  const s = Math.floor(sec % 60)
  return `${m}:${s.toString().padStart(2, '0')}`
}

function parseTimestampToSeconds(raw: string): number {
  const clean = raw.trim()
  if (!clean) return 0
  if (/^\d+(\.\d+)?$/.test(clean)) return Math.max(0, parseFloat(clean))
  const parts = clean.split(':').map((p) => parseFloat(p))
  if (parts.some((n) => Number.isNaN(n) || n < 0)) return 0
  if (parts.length === 2) return parts[0] * 60 + parts[1]
  if (parts.length === 3) return parts[0] * 3600 + parts[1] * 60 + parts[2]
  return 0
}

export function StudioView({
  projects,
  clips,
  jobs,
  health = null,
  stylePacks = [],
  selectedProjectId,
  onSelectProject,
  onOpenEditor,
  onRefresh,
}: StudioViewProps) {
  const [title, setTitle] = useState('')
  const [sourceUrl, setSourceUrl] = useState('')
  const [videoFile, setVideoFile] = useState<File | null>(null)
  const [briefFile, setBriefFile] = useState<File | null>(null)
  const [briefText, setBriefText] = useState('')
  const [aspectRatio, setAspectRatio] = useState<AspectRatioId>('9:16')
  const [contentType, setContentType] = useState<GenreId>('podcast')
  const [language, setLanguage] = useState('auto')
  const [transcriptionProvider, setTranscriptionProvider] = useState<string>(
    () => localStorage.getItem('jclipe_transcription_provider') || 'auto'
  )
  const [windowStartInput, setWindowStartInput] = useState('00:00')
  const [windowDuration, setWindowDuration] = useState<number>(1200)
  const [framing, setFraming] = useState<FramingMode>(
    () => (localStorage.getItem('jclipe_framing_mode') as FramingMode) || 'smart_framing'
  )
  const [captionOptions, setCaptionOptions] = useState<CaptionStudioOptions>(() => {
    try {
      const saved = localStorage.getItem('jclipe_caption_options')
      if (saved) return JSON.parse(saved)
    } catch {
      // ignore invalid JSON
    }
    return {
      caption_style: 'auto',
      caption_position: 'lower',
      caption_glow: false,
      caption_emoji: false,
      headline_text: '',
      headline_style: 'none',
      headline_color: '#FFE000',
    }
  })
  const [proofread, setProofread] = useState(true)
  const [autoRender, setAutoRender] = useState(false)
  const [splitRetention, setSplitRetention] = useState(false)
  const [clipRatios, setClipRatios] = useState<Record<number, AspectRatioId>>({})
  const [selectedClipIds, setSelectedClipIds] = useState<number[]>([])
  const [publishPackClip, setPublishPackClip] = useState<Clip | null>(null)
  const [projectToDelete, setProjectToDelete] = useState<Project | null>(null)
  const [deletingProjectId, setDeletingProjectId] = useState<number | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const activeJobs = jobs.filter((j) => j.status === 'queued' || j.status === 'processing')
  const trackedAnalyzeJob =
    jobs.find((j) => j.job_type === 'analyze' && (j.status === 'queued' || j.status === 'processing')) ??
    (selectedProjectId ? jobs.find((j) => j.project_id === selectedProjectId && j.job_type === 'analyze') : null)

  async function handleIngest(e: React.FormEvent) {
    e.preventDefault()
    setError(null)
    if (!videoFile && !sourceUrl.trim()) {
      setError('Provide a YouTube/VOD URL or select a local video file.')
      return
    }
    const fd = new FormData()
    fd.append('title', title.trim() || 'Untitled Video')
    if (sourceUrl.trim()) fd.append('source_url', sourceUrl.trim())
    if (videoFile) fd.append('file', videoFile)
    if (briefFile) fd.append('brief_file', briefFile)
    if (briefText.trim()) fd.append('brief_text', briefText.trim())
    fd.append('aspect_ratio', aspectRatio)
    fd.append('content_type', contentType)
    fd.append('language', language)
    fd.append('transcription_provider', transcriptionProvider)
    fd.append('window_start', String(parseTimestampToSeconds(windowStartInput)))
    fd.append('window_duration', String(windowDuration))
    fd.append('framing', framing)
    fd.append('caption_style', captionOptions.caption_style)
    fd.append('caption_position', captionOptions.caption_position)
    fd.append('caption_glow', String(captionOptions.caption_glow))
    fd.append('caption_emoji', String(captionOptions.caption_emoji))
    if (captionOptions.headline_text.trim()) {
      fd.append('headline_text', captionOptions.headline_text.trim())
    }
    fd.append('headline_style', captionOptions.headline_style)
    fd.append('headline_color', captionOptions.headline_color)
    fd.append('proofread', String(proofread))
    fd.append('auto_render', String(autoRender))
    fd.append('split_retention', String(splitRetention))

    setSubmitting(true)
    try {
      const res = await ingestProject(fd)
      setTitle('')
      setSourceUrl('')
      setVideoFile(null)
      setBriefFile(null)
      setBriefText('')
      onSelectProject(res.project.id)
      onRefresh()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to start ingestion')
    } finally {
      setSubmitting(false)
    }
  }

  async function handleTriage(clipId: number, triage_status: string) {
    await updateClip(clipId, { triage_status })
    onRefresh()
  }

  async function handleExport(clipId: number, ratio: AspectRatioId) {
    await exportClip(clipId, ratio, { ...captionOptions, framing })
    onRefresh()
  }

  async function handleRatioChange(clipId: number, ratio: AspectRatioId) {
    setClipRatios((prev) => ({ ...prev, [clipId]: ratio }))
    await updateClip(clipId, { aspect_ratio: ratio })
    onRefresh()
  }

  function toggleClipSelection(clipId: number) {
    setSelectedClipIds((prev) =>
      prev.includes(clipId) ? prev.filter((id) => id !== clipId) : [...prev, clipId]
    )
  }

  async function handleConfirmDeleteProject() {
    if (!projectToDelete) return
    const targetId = projectToDelete.id
    setDeletingProjectId(targetId)
    try {
      await deleteProject(targetId)
      if (selectedProjectId === targetId) {
        onSelectProject(null)
      }
      setProjectToDelete(null)
      onRefresh()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete project')
    } finally {
      setDeletingProjectId(null)
    }
  }

  async function handleBatchRender() {
    if (selectedClipIds.length === 0) return
    await renderClipsBatch(selectedClipIds)
    setSelectedClipIds([])
    onRefresh()
  }

  const visibleClips = selectedProjectId
    ? clips.filter((c) => c.project_id === selectedProjectId)
    : clips

  return (
    <div className="space-y-8">
      {/* Ingestion Panel */}
      <form
        onSubmit={handleIngest}
        className="p-6 rounded-2xl bg-zinc-900/70 border border-zinc-800 space-y-4"
      >
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-base font-semibold flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-amber-400" />
              New Clipping Project
            </h2>
            <p className="text-xs text-zinc-400 mt-0.5">
              Ingest a URL via yt-dlp or upload local media, attach an optional campaign brief, and let Gemini find sentence-locked viral clips.
            </p>
          </div>
          {activeJobs.length > 0 && (
            <span className="inline-flex items-center gap-2 px-3 py-1 rounded-full text-xs font-medium bg-amber-400/15 text-amber-300 border border-amber-400/30">
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
              {activeJobs.length} active job{activeJobs.length > 1 ? 's' : ''}
            </span>
          )}
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="space-y-1.5">
            <label className="text-xs font-medium text-zinc-400">Project Title</label>
            <input
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g., Founder Podcast Ep. 42"
              className="w-full px-3 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-sm focus:outline-none focus:border-amber-400"
            />
          </div>

          <div className="space-y-1.5">
            <label className="text-xs font-medium text-zinc-400 flex items-center gap-1.5">
              <Link2 className="h-3.5 w-3.5" /> Video URL (YouTube / VOD / Podcast)
            </label>
            <input
              type="url"
              value={sourceUrl}
              onChange={(e) => setSourceUrl(e.target.value)}
              placeholder="https://youtube.com/watch?v=..."
              className="w-full px-3 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-sm focus:outline-none focus:border-amber-400"
            />
          </div>

          <div className="space-y-1.5">
            <label className="text-xs font-medium text-zinc-400 flex items-center gap-1.5">
              <Upload className="h-3.5 w-3.5" /> Or Upload Local Video (mp4, mov, mkv, webm, m4v, avi)
            </label>
            <input
              type="file"
              accept=".mp4,.mov,.mkv,.webm,.m4v,.avi"
              onChange={(e) => setVideoFile(e.target.files?.[0] ?? null)}
              className="w-full text-xs text-zinc-300 file:mr-3 file:py-1.5 file:px-3 file:rounded-lg file:border-0 file:bg-zinc-800 file:text-zinc-200 hover:file:bg-zinc-700"
            />
          </div>

          <div className="space-y-1.5">
            <label className="text-xs font-medium text-zinc-400 flex items-center gap-1.5">
              <FileText className="h-3.5 w-3.5" /> Campaign Brief (.txt or .pdf, optional)
            </label>
            <input
              type="file"
              accept=".txt,.pdf"
              onChange={(e) => setBriefFile(e.target.files?.[0] ?? null)}
              className="w-full text-xs text-zinc-300 file:mr-3 file:py-1.5 file:px-3 file:rounded-lg file:border-0 file:bg-zinc-800 file:text-zinc-200 hover:file:bg-zinc-700"
            />
          </div>
        </div>

        <div className="space-y-1.5">
          <label className="text-xs font-medium text-zinc-400">Brief Angle / Notes (optional)</label>
          <textarea
            rows={2}
            value={briefText}
            onChange={(e) => setBriefText(e.target.value)}
            placeholder="Prioritize moments discussing creator monetization, retention hooks, or product demos..."
            className="w-full px-3 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-sm focus:outline-none focus:border-amber-400"
          />
        </div>

        {/* Video Genre Selector */}
        <div className="space-y-2">
          <label className="text-xs font-medium text-zinc-400">Video Genre / Content Type</label>
          <div className="grid grid-cols-2 md:grid-cols-5 gap-2">
            {GENRE_PRESETS.map((g) => {
              const selected = contentType === g.id
              return (
                <button
                  key={g.id}
                  type="button"
                  onClick={() => setContentType(g.id)}
                  className={`p-2.5 rounded-xl border text-left transition-colors ${
                    selected
                      ? 'bg-amber-400/15 border-amber-400/50 text-amber-100'
                      : 'bg-zinc-950/70 border-zinc-800 text-zinc-300 hover:border-zinc-700'
                  }`}
                >
                  <div className="text-xs font-semibold">{g.shortLabel}</div>
                  <div className="text-[10px] text-zinc-400 mt-0.5 leading-snug">{g.description}</div>
                </button>
              )
            })}
          </div>
        </div>

        {/* Aspect Ratio Selector */}
        <div className="space-y-2">
          <label className="text-xs font-medium text-zinc-400">Default Output Aspect Ratio</label>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-2.5">
            {ASPECT_RATIO_PRESETS.map((preset) => {
              const selected = aspectRatio === preset.id
              return (
                <button
                  key={preset.id}
                  type="button"
                  onClick={() => setAspectRatio(preset.id)}
                  className={`p-3 rounded-xl border text-left transition-colors flex flex-col gap-2 ${
                    selected
                      ? 'bg-amber-400/15 border-amber-400/50 text-amber-100'
                      : 'bg-zinc-950/70 border-zinc-800 text-zinc-300 hover:border-zinc-700'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span
                        className={`inline-block rounded-sm border-2 ${
                          selected ? 'border-amber-400 bg-amber-400/20' : 'border-zinc-500 bg-zinc-800/60'
                        }`}
                        style={{ width: preset.boxStyle.width, height: preset.boxStyle.height }}
                      />
                      <div>
                        <div className="text-xs font-semibold">{preset.label}</div>
                        <div className="text-[10px] text-zinc-400">{preset.resolution}</div>
                      </div>
                    </div>
                  </div>
                  <div className="text-[10px] text-zinc-400 leading-snug">
                    {preset.platforms.join(' · ')}
                  </div>
                </button>
              )
            })}
          </div>
        </div>

        <CaptionStudioPanel
          value={captionOptions}
          onChange={(next) => {
            setCaptionOptions(next)
            localStorage.setItem('jclipe_caption_options', JSON.stringify(next))
          }}
          framing={framing}
          onChangeFraming={(next) => {
            setFraming(next)
            localStorage.setItem('jclipe_framing_mode', next)
          }}
          gameplayAssetsCount={health?.gameplay_assets_count ?? 0}
          previewProjectId={selectedProjectId}
        />

        <div className="flex flex-wrap items-center gap-3 text-xs">
          <div className="flex items-center gap-2">
            <label className="text-zinc-400">Start clipping from</label>
            <input
              type="text"
              value={windowStartInput}
              onChange={(e) => setWindowStartInput(e.target.value)}
              placeholder="00:00"
              className="w-24 px-2.5 py-1.5 rounded-lg bg-zinc-950 border border-zinc-800 text-xs text-zinc-100 font-mono"
              title="MM:SS or HH:MM:SS"
            />
          </div>
          <div className="flex items-center gap-2">
            <label className="text-zinc-400">Window length</label>
            <select
              value={windowDuration}
              onChange={(e) => setWindowDuration(Number(e.target.value))}
              className="px-2.5 py-1.5 rounded-lg bg-zinc-950 border border-zinc-800 text-xs text-zinc-200"
            >
              <option value={600}>10 min</option>
              <option value={1200}>20 min</option>
              <option value={1800}>30 min</option>
              <option value={0}>Full video</option>
            </select>
          </div>
        </div>

        {error && (
          <div className="text-xs text-rose-400 bg-rose-500/10 border border-rose-500/30 rounded-lg px-3 py-2">
            {error}
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
          <div className="flex flex-wrap items-center gap-4">
            <select
              value={language}
              onChange={(e) => setLanguage(e.target.value)}
              className="px-2.5 py-1.5 rounded-lg bg-zinc-950 border border-zinc-800 text-xs text-zinc-200"
              title="Source speech language"
            >
              <option value="auto">Language: Auto-Detect</option>
              <option value="ar">Language: Arabic (AR)</option>
              <option value="en">Language: English (EN)</option>
            </select>
            <select
              value={transcriptionProvider}
              onChange={(e) => {
                setTranscriptionProvider(e.target.value)
                localStorage.setItem('jclipe_transcription_provider', e.target.value)
              }}
              className="px-2.5 py-1.5 rounded-lg bg-zinc-950 border border-zinc-800 text-xs text-zinc-200"
              title="Transcription Provider"
            >
              <option value="auto">Transcription: Auto (Recommended)</option>
              <option value="deepgram">
                Deepgram (Online - Fast){health?.providers ? (health.providers.deepgram ? ' · Ready' : ' · Not Configured') : ''}
              </option>
              <option value="whisper_cpp">
                Whisper.cpp (Local GPU){health?.providers ? (health.providers.whisper_cpp ? ' · Ready' : ' · Not Configured') : ''}
              </option>
              <option value="groq">
                Groq Whisper (Online){health?.providers ? (health.providers.groq ? ' · Ready' : ' · Not Configured') : ''}
              </option>
              <option value="faster_whisper">
                Faster-Whisper (Local CPU) · Ready
              </option>
            </select>
            <label className="inline-flex items-center gap-2 text-xs text-zinc-300 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={proofread}
                onChange={(e) => setProofread(e.target.checked)}
                className="rounded border-zinc-700 bg-zinc-950 accent-amber-400"
              />
              AI Proofread Transcript
            </label>
            <label className="inline-flex items-center gap-2 text-xs text-zinc-400 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={autoRender}
                onChange={(e) => setAutoRender(e.target.checked)}
                className="rounded border-zinc-700 bg-zinc-950 accent-amber-400"
              />
              Auto-render all clips
            </label>
            <label className="inline-flex items-center gap-2 text-xs text-cyan-300 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={splitRetention}
                onChange={(e) => setSplitRetention(e.target.checked)}
                className="rounded border-zinc-700 bg-zinc-950 accent-cyan-400"
              />
              Split-Screen Retention (B-Roll)
            </label>
          </div>
          <button
            type="submit"
            disabled={submitting}
            className="px-4 py-2 rounded-lg bg-amber-400 text-zinc-950 font-semibold text-sm hover:bg-amber-300 disabled:opacity-50 inline-flex items-center gap-2"
          >
            {submitting ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
            {submitting ? 'Starting Pipeline...' : 'Ingest & Find Viral Clips'}
          </button>
        </div>
      </form>

      {/* Live Pipeline Stepper & Console */}
      {trackedAnalyzeJob && <LiveJobTracker job={trackedAnalyzeJob} />}

      {/* Projects Filter Bar */}
      <div className="space-y-3">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-semibold text-zinc-300">Projects ({projects.length})</h3>
          <div className="flex items-center gap-3">
            {selectedProjectId !== null && (
              <>
                <button
                  type="button"
                  onClick={() => {
                    const p = projects.find((x) => x.id === selectedProjectId)
                    if (p) setProjectToDelete(p)
                  }}
                  className="text-xs text-rose-400 hover:text-rose-300 inline-flex items-center gap-1"
                >
                  <Trash2 className="h-3.5 w-3.5" /> Delete Selected Project
                </button>
                <button
                  onClick={() => onSelectProject(null)}
                  className="text-xs text-amber-400 hover:underline"
                >
                  Show all clips
                </button>
              </>
            )}
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          {projects.map((p) => {
            const selected = selectedProjectId === p.id
            const latestJob = jobs.find((j) => j.project_id === p.id && j.job_type === 'analyze')
            const isFailed = p.status === 'failed' || latestJob?.status === 'failed'
            return (
              <div
                key={p.id}
                onClick={() => onSelectProject(selected ? null : p.id)}
                role="button"
                tabIndex={0}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') onSelectProject(selected ? null : p.id)
                }}
                className={`px-3 py-2 rounded-xl text-left border text-xs transition-colors cursor-pointer ${
                  selected
                    ? 'bg-amber-400/15 border-amber-400/40 text-amber-200'
                    : isFailed
                      ? 'bg-rose-950/30 border-rose-500/40 text-zinc-200 hover:border-rose-400/60'
                      : 'bg-zinc-900/70 border-zinc-800 text-zinc-300 hover:border-zinc-700'
                }`}
              >
                <div className="font-medium truncate max-w-[240px] flex items-center justify-between gap-1.5">
                  <div className="flex items-center gap-1.5 truncate">
                    <span className="truncate">{p.title}</span>
                    <span className="px-1.5 py-0.5 rounded bg-zinc-800 text-[10px] text-amber-300 shrink-0">
                      {getGenreLabel(p.content_type)}
                    </span>
                  </div>
                  <button
                    type="button"
                    disabled={deletingProjectId === p.id}
                    onClick={(e) => {
                      e.stopPropagation()
                      setProjectToDelete(p)
                    }}
                    className="p-1 rounded hover:bg-rose-500/20 text-zinc-500 hover:text-rose-300 shrink-0 disabled:opacity-40"
                    title="Delete project"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
                <div className="text-[11px] text-zinc-400 mt-0.5 flex items-center justify-between gap-2">
                  <div>
                    <span className={isFailed ? 'text-rose-400 font-semibold' : ''}>{p.status}</span>
                    <span> · {formatTime(p.duration_seconds)}</span>
                    <span> · {p.language.toUpperCase()}</span>
                  </div>
                  {p.file_path && p.status !== 'transcribing' && (
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation()
                        retranscribeProject(p.id, p.language, true, transcriptionProvider).then(onRefresh)
                      }}
                      className="px-1.5 py-0.5 rounded bg-zinc-800 hover:bg-zinc-700 text-[10px] text-zinc-200"
                      title="Re-run upgraded Whisper + AI proofread without re-downloading"
                    >
                      Re-transcribe
                    </button>
                  )}
                </div>
                {isFailed && latestJob?.error_message && (
                  <div className="mt-1.5 flex items-center justify-between gap-2 text-[11px] text-rose-300 bg-rose-500/10 border border-rose-500/20 rounded-md px-2 py-1 max-w-[280px]">
                    <span className="truncate" title={latestJob.error_message}>
                      {latestJob.error_message}
                    </span>
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation()
                        retryJob(latestJob.id).then(onRefresh)
                      }}
                      className="shrink-0 px-1.5 py-0.5 rounded bg-rose-500/20 hover:bg-rose-500/30 text-rose-200 font-medium"
                    >
                      Retry Analysis
                    </button>
                  </div>
                )}
              </div>
            )
          })}
        </div>
      </div>

      {/* Clip Triage Grid */}
      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-semibold text-zinc-300">
            AI Editorial Clips ({visibleClips.length})
          </h3>
          {selectedClipIds.length > 0 && (
            <div className="flex flex-wrap items-center gap-2">
              {stylePacks.length > 0 && (
                <select
                  defaultValue=""
                  onChange={async (e) => {
                    if (!e.target.value) return
                    await batchClipAction(selectedClipIds, 'apply_style_pack', Number(e.target.value))
                    onRefresh()
                  }}
                  className="px-2 py-1 rounded-lg bg-zinc-900 border border-zinc-700 text-xs"
                >
                  <option value="">Batch Style Pack...</option>
                  {stylePacks.map((sp) => (
                    <option key={sp.id} value={sp.id}>{sp.name}</option>
                  ))}
                </select>
              )}
              <select
                defaultValue=""
                onChange={async (e) => {
                  if (!e.target.value) return
                  await batchClipAction(selectedClipIds, 'set_aspect_ratio', e.target.value)
                  onRefresh()
                }}
                className="px-2 py-1 rounded-lg bg-zinc-900 border border-zinc-700 text-xs"
              >
                <option value="">Batch Ratio...</option>
                <option value="9:16">9:16</option>
                <option value="4:5">4:5</option>
                <option value="1:1">1:1</option>
                <option value="16:9">16:9</option>
              </select>
              <button
                type="button"
                onClick={async () => {
                  await batchClipAction(selectedClipIds, 'toggle_split_retention', true)
                  onRefresh()
                }}
                className="px-2.5 py-1.5 rounded-lg text-xs bg-cyan-400/15 border border-cyan-400/40 text-cyan-200"
              >
                Split Retention ON
              </button>
              <button
                type="button"
                onClick={handleBatchRender}
                className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-amber-400 text-zinc-950 hover:bg-amber-300 inline-flex items-center gap-1.5"
              >
                <Film className="h-3.5 w-3.5" /> Render Selected ({selectedClipIds.length})
              </button>
            </div>
          )}
        </div>
        {visibleClips.length === 0 ? (
          <div className="p-8 rounded-2xl border border-dashed border-zinc-800 text-center text-sm text-zinc-500">
            No clips generated yet. Ingest a video above to start transcribing and scoring moments.
          </div>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            {visibleClips.map((clip) => {
              const renderJob = jobs.find(
                (j) => j.clip_id === clip.id && j.job_type === 'render' && (j.status === 'queued' || j.status === 'processing')
              )
              const rendering = Boolean(renderJob)
              const activeRatio = clipRatios[clip.id] ?? clip.aspect_ratio ?? '9:16'
              const preset = getAspectPreset(activeRatio)
              const isSelected = selectedClipIds.includes(clip.id)
              return (
                <div
                  key={clip.id}
                  className="p-5 rounded-2xl bg-zinc-900/70 border border-zinc-800 space-y-4 flex flex-col justify-between"
                >
                  <div className="space-y-3">
                    <div className="flex items-start justify-between gap-3">
                      <div className="flex items-start gap-2.5">
                        <input
                          type="checkbox"
                          checked={isSelected}
                          onChange={() => toggleClipSelection(clip.id)}
                          className="mt-1 rounded border-zinc-700 bg-zinc-950 accent-amber-400 cursor-pointer"
                          title="Select for batch render"
                        />
                        <div>
                          <div className="flex items-center gap-2 flex-wrap">
                            <span className="px-2 py-0.5 rounded-md text-[11px] font-bold bg-amber-400 text-zinc-950">
                              {clip.virality_score.toFixed(0)} VIRALITY
                            </span>
                            {clip.headline_passed_gate && (
                              <span className="px-2 py-0.5 rounded-md text-[11px] font-medium bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                                Gate Passed
                              </span>
                            )}
                            <span className="text-xs text-zinc-400">
                              {formatTime(clip.start_time)} – {formatTime(clip.end_time)} ({Math.round(clip.end_time - clip.start_time)}s)
                            </span>
                          </div>
                          <h4 className="text-base font-bold text-zinc-100 mt-2">{clip.headline || clip.title}</h4>
                          <p className="text-xs text-zinc-400 mt-0.5">{clip.title}</p>
                        </div>
                      </div>
                      <span className="px-2 py-0.5 rounded text-[11px] uppercase bg-zinc-800 text-zinc-300 shrink-0">
                        {clip.triage_status}
                      </span>
                    </div>

                    {/* 4 Editorial Sub-Metrics */}
                    <div className="grid grid-cols-4 gap-2 text-center">
                      {[
                        ['Hook', clip.hook_score],
                        ['Retention', clip.retention_score],
                        ['Story', clip.story_score],
                        ['Share', clip.shareability_score],
                      ].map(([label, val]) => (
                        <div key={String(label)} className="p-2 rounded-lg bg-zinc-950 border border-zinc-800/80">
                          <div className="text-[10px] uppercase text-zinc-500">{label}</div>
                          <div className="text-sm font-semibold text-zinc-200">{Number(val).toFixed(0)}</div>
                        </div>
                      ))}
                    </div>

                    {clip.editorial_rationale && (
                      <p className="text-xs text-zinc-400 leading-relaxed">{clip.editorial_rationale}</p>
                    )}

                    {/* Per-Clip Aspect Ratio Switcher */}
                    <div className="space-y-1.5 pt-1">
                      <div className="flex items-center justify-between text-[11px]">
                        <span className="text-zinc-400 font-medium">Format: {preset.label}</span>
                        <span className="text-zinc-500">{preset.platforms.join(' · ')}</span>
                      </div>
                      <div className="grid grid-cols-4 gap-1.5">
                        {ASPECT_RATIO_PRESETS.map((opt) => {
                          const isCurrent = activeRatio === opt.id
                          return (
                            <button
                              key={opt.id}
                              type="button"
                              onClick={() => handleRatioChange(clip.id, opt.id)}
                              className={`py-1.5 px-2 rounded-lg border text-[11px] font-medium transition-colors flex items-center justify-center gap-1.5 ${
                                isCurrent
                                  ? 'bg-amber-400/15 border-amber-400/50 text-amber-200'
                                  : 'bg-zinc-950 border-zinc-800 text-zinc-400 hover:text-zinc-200'
                              }`}
                            >
                              <span
                                className={`inline-block rounded-[2px] border ${
                                  isCurrent ? 'border-amber-400' : 'border-zinc-500'
                                }`}
                                style={{
                                  width: Math.round(opt.boxStyle.width * 0.55),
                                  height: Math.round(opt.boxStyle.height * 0.55),
                                }}
                              />
                              {opt.id}
                            </button>
                          )
                        })}
                      </div>
                    </div>

                    {/* Instant Source Preview Player + Word-Synced Captions + Quick Trim */}
                    <ClipPreviewPlayer
                      clip={clip}
                      project={projects.find((p) => p.id === clip.project_id) ?? null}
                      preset={preset}
                      onRefresh={onRefresh}
                    />
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-zinc-800/80">
                    <div className="flex items-center gap-2">
                      <button
                        onClick={() => handleTriage(clip.id, 'approved')}
                        className="px-2.5 py-1.5 rounded-lg text-xs font-medium bg-emerald-500/15 text-emerald-300 hover:bg-emerald-500/25 inline-flex items-center gap-1"
                      >
                        <CheckCircle2 className="h-3.5 w-3.5" /> Approve
                      </button>
                      <button
                        onClick={() => handleTriage(clip.id, 'rejected')}
                        className="px-2.5 py-1.5 rounded-lg text-xs font-medium bg-rose-500/15 text-rose-300 hover:bg-rose-500/25 inline-flex items-center gap-1"
                      >
                        <XCircle className="h-3.5 w-3.5" /> Reject
                      </button>
                    </div>

                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => setPublishPackClip(clip)}
                        className="px-3 py-1.5 rounded-lg text-xs font-medium bg-zinc-800 text-cyan-300 hover:bg-zinc-700"
                      >
                        Publish Pack
                      </button>
                      <button
                        type="button"
                        onClick={() => onOpenEditor(clip.id)}
                        className="px-3 py-1.5 rounded-lg text-xs font-medium bg-zinc-800 text-zinc-100 hover:bg-zinc-700"
                      >
                        Edit Timeline
                      </button>
                      {clip.render_path && (
                        <a
                          href={clip.render_path}
                          download
                          className="px-3 py-1.5 rounded-lg text-xs font-medium bg-zinc-800 text-zinc-200 hover:bg-zinc-700 inline-flex items-center gap-1.5"
                        >
                          <Download className="h-3.5 w-3.5" /> MP4
                        </a>
                      )}
                      <button
                        onClick={() => handleExport(clip.id, activeRatio)}
                        disabled={rendering}
                        className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-amber-400 text-zinc-950 hover:bg-amber-300 disabled:opacity-50 inline-flex items-center gap-1.5"
                      >
                        {rendering ? (
                          <Loader2 className="h-3.5 w-3.5 animate-spin" />
                        ) : (
                          <Film className="h-3.5 w-3.5" />
                        )}
                        {rendering
                          ? `Rendering ${activeRatio} (${renderJob?.progress.toFixed(0) ?? 0}%)...`
                          : clip.render_path
                            ? `Re-Render ${activeRatio} MP4`
                            : `Render ${activeRatio} MP4`}
                      </button>
                    </div>
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </div>

      {publishPackClip && (
        <PublishPackModal
          clip={publishPackClip}
          onClose={() => setPublishPackClip(null)}
          onRefresh={onRefresh}
        />
      )}

      {projectToDelete && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="w-full max-w-md rounded-2xl bg-zinc-900 border border-zinc-800 p-6 space-y-4">
            <h3 className="text-base font-bold text-zinc-100 flex items-center gap-2">
              <Trash2 className="h-4 w-4 text-rose-400" /> Delete Project?
            </h3>
            <p className="text-xs text-zinc-300 leading-relaxed">
              Are you sure you want to delete <strong>{projectToDelete.title}</strong>? This will permanently remove the project, all generated clips, job history, and associated local media files from <code className="text-zinc-400">./storage/</code>.
            </p>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                disabled={deletingProjectId !== null}
                onClick={() => setProjectToDelete(null)}
                className="px-3.5 py-2 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-xs font-medium"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={deletingProjectId !== null}
                onClick={handleConfirmDeleteProject}
                className="px-4 py-2 rounded-lg bg-rose-600 hover:bg-rose-500 text-white text-xs font-bold inline-flex items-center gap-1.5 disabled:opacity-50"
              >
                {deletingProjectId !== null ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Trash2 className="h-3.5 w-3.5" />}
                {deletingProjectId !== null ? 'Deleting...' : 'Delete Permanently'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
