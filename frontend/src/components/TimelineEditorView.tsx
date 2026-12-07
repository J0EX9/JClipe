import { useEffect, useMemo, useRef, useState } from 'react'
import {
  Film,
  Loader2,
  Music,
  Pause,
  Play,
  Plus,
  Save,
  Sparkles,
  Trash2,
  ZoomIn,
} from 'lucide-react'
import {
  applyStylePack,
  autoFinishClip,
  downloadRetentionVideo,
  exportClip,
  fetchCaptionRecommendations,
  listRetentionVideos,
  shuffleClipRetention,
  tagClipHeadline,
  updateClip,
  uploadRetentionVideo,
  type CaptionRecommendationsResponse,
  type CaptionToggles,
  type CaptionWord,
  type Clip,
  type FinishingPresets,
  type HeadlineConfig,
  type Job,
  type MotionGraphicItem,
  type Project,
  type RetentionConfig,
  type RetentionVideoItem,
  type StylePack,
  type TimelineData,
} from '../api/client'
import { ASPECT_RATIO_PRESETS, getAspectPreset, type AspectRatioId } from '../constants/aspectRatios'

interface TimelineEditorViewProps {
  clips: Clip[]
  projects?: Project[]
  jobs: Job[]
  presets: FinishingPresets | null
  stylePacks: StylePack[]
  activeClipId: number | null
  onSelectClip: (id: number) => void
  onRefresh: () => void
}

const RAINBOW = ['#FACC15', '#38BDF8', '#F472B6', '#34D399', '#FB923C']
const KW_COLORS: Record<string, string> = {
  cyan: '#00E5FF',
  yellow: '#FFE600',
  green: '#39FF14',
  red: '#FF3B30',
}
const KW_CYCLE: (undefined | 'cyan' | 'yellow' | 'green' | 'red')[] = [
  undefined,
  'cyan',
  'yellow',
  'green',
  'red',
]
const NEON_PALETTES: Record<string, [string, string][]> = {
  classic: [
    ['#FFFFFF', '#FFE600'],
    ['#39FF14', '#FF3B30'],
  ],
  cyber: [
    ['#FFFFFF', '#00E5FF'],
    ['#F472B6', '#FFE600'],
  ],
  fire: [
    ['#FFFFFF', '#FB923C'],
    ['#FFE600', '#FF3B30'],
  ],
}

export function TimelineEditorView({
  clips,
  projects,
  jobs,
  presets,
  stylePacks,
  activeClipId,
  onSelectClip,
  onRefresh,
}: TimelineEditorViewProps) {
  const clip = useMemo(
    () => clips.find((c) => c.id === activeClipId) ?? clips[0] ?? null,
    [clips, activeClipId]
  )
  const clipProject = useMemo(
    () => (clip && projects ? projects.find((p) => p.id === clip.project_id) ?? null : null),
    [clip, projects]
  )
  const hasLocalVideo = clipProject ? Boolean(clipProject.has_local_video) : true
  const useRenderedVideo = Boolean(!hasLocalVideo && clip?.render_path)
  const useYouTubeEmbed = Boolean(
    !hasLocalVideo && !clip?.render_path && clipProject?.source_type === 'youtube' && clipProject?.youtube_id
  )
  const editorVideoSrc = clip
    ? useRenderedVideo
      ? clip.render_path!
      : hasLocalVideo
        ? `/api/projects/${clip.project_id}/stream`
        : ''
    : ''

  const [headline, setHeadline] = useState('')
  const [startTime, setStartTime] = useState(0)
  const [endTime, setEndTime] = useState(15)
  const [aspectRatio, setAspectRatio] = useState<AspectRatioId>('9:16')
  const [layoutMode, setLayoutMode] = useState<string>('auto')
  const [facecamCorner, setFacecamCorner] = useState<string>('top-right')
  const [recommendations, setRecommendations] = useState<CaptionRecommendationsResponse | null>(null)
  const [retentionVideos, setRetentionVideos] = useState<RetentionVideoItem[]>([])
  const [retUrl, setRetUrl] = useState('')
  const [retCategory, setRetCategory] = useState('minecraft')
  const [retBusy, setRetBusy] = useState(false)
  const [timeline, setTimeline] = useState<TimelineData>({})
  const [selectedWordIdx, setSelectedWordIdx] = useState<number | null>(null)
  const [playing, setPlaying] = useState(false)
  const [relTime, setRelTime] = useState(0)
  const [saving, setSaving] = useState(false)
  const [autoFinishing, setAutoFinishing] = useState(false)

  const videoRef = useRef<HTMLVideoElement | null>(null)
  const retVideoRef = useRef<HTMLVideoElement | null>(null)

  useEffect(() => {
    if (!clip) return
    setHeadline(clip.headline || '')
    setStartTime(clip.start_time)
    setEndTime(clip.end_time)
    setAspectRatio(clip.aspect_ratio || '9:16')
    setLayoutMode(clip.layout_mode || 'auto')
    setFacecamCorner(clip.facecam_corner || 'top-right')
    setTimeline(clip.timeline_json || {})
    setSelectedWordIdx(null)
    setRelTime(0)
    setPlaying(false)
    fetchCaptionRecommendations(clip.id).then(setRecommendations).catch(() => setRecommendations(null))
    listRetentionVideos().then((r) => setRetentionVideos(r.videos)).catch(() => {})
  }, [clip?.id])

  if (!clip) {
    return (
      <div className="p-8 rounded-2xl border border-dashed border-zinc-800 text-center text-sm text-zinc-500">
        No clips available yet. Run a project in <strong>Clipping Studio</strong> first.
      </div>
    )
  }

  const clipDuration = Math.max(0.5, endTime - startTime)
  const preset = getAspectPreset(aspectRatio)
  const captions = timeline.captions ?? []
  const motionGraphics = timeline.motion_graphics ?? []
  const emojis = timeline.emojis_enabled !== false ? timeline.emojis ?? [] : []
  const zoomKeyframes = timeline.zoom_keyframes ?? []
  const toggles: CaptionToggles = timeline.caption_toggles ?? {
    bold: true,
    italic: false,
    highlight: true,
    dim_previous: false,
    rainbow: false,
    word_glow: false,
  }
  const headlineCfg: HeadlineConfig = timeline.headline_config ?? {
    show_headline: true,
    duration_mode: 'hook',
    hook_duration: 3.0,
    position: 'auto',
    y_offset_pct: 5,
    font_size: 26,
  }
  const updateHeadlineCfg = (patch: Partial<HeadlineConfig>) => {
    setTimeline((prev) => ({
      ...prev,
      headline_config: { ...headlineCfg, ...patch },
    }))
  }
  const showHeadlineNow =
    Boolean(headline) &&
    headlineCfg.show_headline !== false &&
    headlineCfg.duration_mode !== 'hidden' &&
    (headlineCfg.duration_mode !== 'hook' || relTime <= (headlineCfg.hook_duration ?? 3.0))
  const activeCapPreset =
    presets?.caption_presets.find((p) => p.id === (timeline.caption_preset || 'hormozi-bold')) ??
    presets?.caption_presets[0]

  const renderJob = jobs.find(
    (j) => j.clip_id === clip.id && j.job_type === 'render' && (j.status === 'queued' || j.status === 'processing')
  )

  const retentionCfg: RetentionConfig = timeline.retention ?? {
    retention_video_path: 'auto_random',
    retention_start_offset: 0,
    split_ratio: '50/50',
    divider_style: 'thin_line',
  }
  const updateRetentionCfg = (patch: Partial<RetentionConfig>) => {
    setTimeline((prev) => ({
      ...prev,
      retention: { ...retentionCfg, ...patch },
    }))
  }
  const isSplitRetention = layoutMode === 'split_retention' && (aspectRatio === '9:16' || aspectRatio === '4:5')
  const splitTopPct = retentionCfg.split_ratio === '60/40' ? 60 : retentionCfg.split_ratio === '55/45' ? 55 : 50
  const activeRetVideo =
    retentionVideos.find((v) => v.rel_path === retentionCfg.retention_video_path) ?? retentionVideos[0] ?? null

  function togglePlay() {
    const v = videoRef.current
    const rv = retVideoRef.current
    if (!v) return
    if (v.paused) {
      if (v.currentTime < startTime || v.currentTime >= endTime) v.currentTime = startTime
      v.play().then(() => setPlaying(true)).catch(() => {})
      if (rv && isSplitRetention) {
        const off = retentionCfg.retention_start_offset ?? 0
        rv.currentTime = off + Math.max(0, v.currentTime - startTime)
        rv.play().catch(() => {})
      }
    } else {
      v.pause()
      if (rv) rv.pause()
      setPlaying(false)
    }
  }

  function handleTimeUpdate() {
    const v = videoRef.current
    const rv = retVideoRef.current
    if (!v) return
    if (v.currentTime < startTime - 0.1) {
      v.currentTime = startTime
      setRelTime(0)
      if (rv) rv.currentTime = retentionCfg.retention_start_offset ?? 0
      return
    }
    if (v.currentTime >= endTime) {
      v.currentTime = startTime
      setRelTime(0)
      if (rv) rv.currentTime = retentionCfg.retention_start_offset ?? 0
      return
    }
    const nextRel = Math.max(0, v.currentTime - startTime)
    setRelTime(nextRel)
    if (rv && isSplitRetention) {
      const targetRetTime = (retentionCfg.retention_start_offset ?? 0) + nextRel
      if (Math.abs(rv.currentTime - targetRetTime) > 0.4) {
        rv.currentTime = targetRetTime % Math.max(1, rv.duration || 10)
      }
    }
  }

  async function handleSave() {
    if (!clip) return
    setSaving(true)
    try {
      await updateClip(clip.id, {
        headline,
        start_time: startTime,
        end_time: endTime,
        aspect_ratio: aspectRatio,
        layout_mode: layoutMode,
        facecam_corner: facecamCorner,
        timeline_json: timeline,
      })
      onRefresh()
    } finally {
      setSaving(false)
    }
  }

  async function handleAutoFinish() {
    if (!clip) return
    setAutoFinishing(true)
    try {
      const updated = await autoFinishClip(clip.id)
      setTimeline(updated.timeline_json || {})
      onRefresh()
    } finally {
      setAutoFinishing(false)
    }
  }

  async function handleRender() {
    if (!clip) return
    await handleSave()
    await exportClip(clip.id, aspectRatio)
    onRefresh()
  }

  function updateToggle(key: keyof CaptionToggles) {
    setTimeline((prev) => ({
      ...prev,
      caption_toggles: { ...toggles, [key]: !toggles[key] },
    }))
  }

  function updateWord(idx: number, patch: Partial<CaptionWord>) {
    const next = [...captions]
    next[idx] = { ...next[idx], ...patch }
    setTimeline((prev) => ({ ...prev, captions: next }))
  }

  function addMotionGraphic() {
    const newItem: MotionGraphicItem = {
      id: `mg_${Date.now()}`,
      template: presets?.motion_graphic_templates[0]?.id || 'stat-card',
      start: Number(Math.min(clipDuration - 2, relTime).toFixed(1)),
      end: Number(Math.min(clipDuration, relTime + 3.0).toFixed(1)),
      title: 'Key Metric',
      value: '+64%',
      subtitle: 'Retention Lift',
      items: [],
    }
    setTimeline((prev) => ({ ...prev, motion_graphics: [...motionGraphics, newItem] }))
  }

  function addZoomKeyframe() {
    setTimeline((prev) => ({
      ...prev,
      zoom_keyframes: [
        ...zoomKeyframes,
        { id: `zk_${Date.now()}`, time: Number(relTime.toFixed(1)), duration: 1.0, scale: 1.1 },
      ],
    }))
  }

  // Live synced overlays
  const isViralNeon = (timeline.caption_preset || 'hormozi-bold') === 'viral-neon-italic'
  const chunkSize = timeline.max_words_per_line ?? (isViralNeon ? 2 : 4)
  const activeMg = motionGraphics.find((m) => relTime >= m.start && relTime <= m.end)
  const activeEmoji = emojis.find((e) => relTime >= e.start && relTime <= e.end)
  const activeWordIdx = captions.findIndex((w) => relTime >= w.start && relTime <= w.end)
  const anchorIdx = activeWordIdx >= 0 ? activeWordIdx : Math.max(0, captions.findIndex((w) => w.start > relTime))
  const chunkIdx = Math.floor(anchorIdx / chunkSize)
  const winStart = chunkIdx * chunkSize
  const capWindow = captions.slice(winStart, winStart + chunkSize)
  const palPairs = NEON_PALETTES[timeline.neon_palette || 'classic'] ?? NEON_PALETTES.classic
  const neonScheme = palPairs[chunkIdx % palPairs.length]

  const headlineWords = useMemo(() => headline.trim().split(/\s+/).filter(Boolean), [headline])

  function cycleHeadlineWordColor(wordIdx: number) {
    const hl = { ...(headlineCfg.highlights ?? {}) }
    const current = hl[String(wordIdx)]
    const nextIdx = (KW_CYCLE.indexOf(current) + 1) % KW_CYCLE.length
    const nextVal = KW_CYCLE[nextIdx]
    if (!nextVal) {
      delete hl[String(wordIdx)]
    } else {
      hl[String(wordIdx)] = nextVal
    }
    updateHeadlineCfg({ highlights: hl })
  }

  async function applyViralNeonPreset() {
    if (!clip) return
    let highlights = headlineCfg.highlights
    if (!highlights || Object.keys(highlights).length === 0) {
      try {
        const res = await tagClipHeadline(clip.id)
        highlights = res.highlights
      } catch {
        highlights = headlineWords.length ? { '0': 'cyan' } : {}
      }
    }
    setTimeline((prev) => ({
      ...prev,
      caption_preset: 'viral-neon-italic',
      max_words_per_line: 2,
      neon_palette: prev.neon_palette || 'classic',
      headline_config: {
        ...headlineCfg,
        show_headline: true,
        duration_mode: 'full',
        position: 'auto',
        y_offset_pct: 11,
        font_size: 32,
        style: 'keyword-boxed',
        highlights,
      },
    }))
  }

  return (
    <div className="space-y-6">
      {/* Top Toolbar */}
      <div className="p-4 rounded-2xl bg-zinc-900/70 border border-zinc-800 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <select
            value={clip.id}
            onChange={(e) => onSelectClip(Number(e.target.value))}
            className="px-3 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-sm font-medium max-w-xs"
          >
            {clips.map((c) => (
              <option key={c.id} value={c.id}>
                #{c.id} · {c.headline || c.title} ({c.virality_score.toFixed(0)})
              </option>
            ))}
          </select>

          <div className="flex items-center gap-1 bg-zinc-950 border border-zinc-800 rounded-lg p-1">
            {ASPECT_RATIO_PRESETS.map((p) => (
              <button
                key={p.id}
                type="button"
                onClick={() => setAspectRatio(p.id)}
                className={`px-2 py-1 rounded text-xs font-medium ${
                  aspectRatio === p.id ? 'bg-amber-400 text-zinc-950' : 'text-zinc-400 hover:text-zinc-200'
                }`}
              >
                {p.id}
              </button>
            ))}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={handleAutoFinish}
            disabled={autoFinishing}
            className="px-3 py-2 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-xs font-semibold text-amber-300 inline-flex items-center gap-1.5"
          >
            {autoFinishing ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
            {autoFinishing ? 'Scheduling AI...' : 'AI Auto-Finish'}
          </button>

          <button
            type="button"
            onClick={handleSave}
            disabled={saving}
            className="px-3 py-2 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-xs font-semibold text-zinc-100 inline-flex items-center gap-1.5"
          >
            <Save className="h-3.5 w-3.5" /> {saving ? 'Saving...' : 'Save Timeline'}
          </button>

          <button
            type="button"
            onClick={handleRender}
            disabled={Boolean(renderJob)}
            className="px-4 py-2 rounded-lg bg-amber-400 text-zinc-950 hover:bg-amber-300 text-xs font-bold inline-flex items-center gap-1.5 disabled:opacity-50"
          >
            {renderJob ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Film className="h-3.5 w-3.5" />}
            {renderJob ? `Rendering ${renderJob.progress.toFixed(0)}%` : `Render ${aspectRatio} MP4`}
          </button>
        </div>
      </div>

      {/* Preview + Inspector */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Live Canvas */}
        <div className="lg:col-span-5 p-4 rounded-2xl bg-zinc-900/70 border border-zinc-800 flex flex-col items-center gap-3">
          <div
            onClick={useYouTubeEmbed ? undefined : togglePlay}
            className={`relative overflow-hidden rounded-xl bg-black border border-zinc-800 ${
              useYouTubeEmbed ? 'w-full aspect-video' : `cursor-pointer ${preset.aspectClass} ${aspectRatio === '16:9' ? 'w-full' : 'h-[420px]'}`
            }`}
          >
            {useYouTubeEmbed ? (
              <iframe
                key={`yt-${clipProject!.youtube_id}-${Math.floor(startTime)}-${Math.ceil(endTime)}`}
                src={`https://www.youtube.com/embed/${clipProject!.youtube_id}?start=${Math.floor(startTime)}&end=${Math.ceil(endTime)}&autoplay=0&rel=0`}
                title={clip.title}
                allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
                allowFullScreen
                className="w-full h-full border-0"
              />
            ) : isSplitRetention ? (
              <div className="w-full h-full flex flex-col">
                <div className="w-full overflow-hidden" style={{ height: `${splitTopPct}%` }}>
                  {editorVideoSrc ? (
                    <video
                      ref={videoRef}
                      src={editorVideoSrc}
                      onLoadedMetadata={() => {
                        if (videoRef.current && !useRenderedVideo) videoRef.current.currentTime = startTime
                      }}
                      onTimeUpdate={handleTimeUpdate}
                      playsInline
                      className="w-full h-full object-cover"
                    />
                  ) : null}
                </div>
                {retentionCfg.divider_style !== 'none' && (
                  <div
                    className={
                      retentionCfg.divider_style === 'soft_gradient'
                        ? 'h-2 w-full bg-gradient-to-b from-black/70 via-black/40 to-black/70 shrink-0'
                        : 'h-[2px] w-full bg-white/85 shrink-0'
                    }
                  />
                )}
                <div className="w-full flex-1 overflow-hidden bg-zinc-950 flex items-center justify-center">
                  {activeRetVideo ? (
                    <video
                      ref={retVideoRef}
                      src={activeRetVideo.url}
                      muted
                      loop
                      playsInline
                      className="w-full h-full object-cover"
                    />
                  ) : (
                    <span className="text-[11px] text-zinc-500 px-3 text-center">
                      No retention video in ./assets/retention/ — upload or download one in the sidebar
                    </span>
                  )}
                </div>
              </div>
            ) : editorVideoSrc ? (
              <video
                ref={videoRef}
                src={editorVideoSrc}
                onLoadedMetadata={() => {
                  if (videoRef.current && !useRenderedVideo) videoRef.current.currentTime = startTime
                }}
                onTimeUpdate={handleTimeUpdate}
                playsInline
                className="w-full h-full object-cover"
              />
            ) : (
              <div className="w-full h-full flex items-center justify-center p-4 text-center text-xs text-zinc-500">
                No local source video. Render this clip to generate a local MP4 preview.
              </div>
            )}

            {(layoutMode === 'split_gaming' || layoutMode === 'split_dual') && (
              <div className="pointer-events-none absolute inset-x-0 border-t border-dashed border-cyan-400/70 flex justify-end px-2 py-0.5 text-[9px] font-bold text-cyan-300 bg-black/35"
                style={{ top: layoutMode === 'split_gaming' ? '35%' : '50%' }}
              >
                {layoutMode === 'split_gaming' ? `Split Gaming (${facecamCorner})` : 'Split Dual 50/50'}
              </div>
            )}

            {showHeadlineNow && (
              <div
                className="pointer-events-none absolute inset-x-3 flex justify-center"
                style={{ top: `${headlineCfg.y_offset_pct ?? 11}%` }}
              >
                {headlineCfg.style === 'keyword-boxed' || isViralNeon ? (
                  <div dir="auto" className="flex flex-wrap justify-center items-center gap-1 max-w-[90%] text-center">
                    {headlineWords.map((w, idx) => {
                      const tag = headlineCfg.highlights?.[String(idx)]
                      const bg = tag ? KW_COLORS[tag] : undefined
                      const fs = `${Math.max(11, Math.round((headlineCfg.font_size ?? 32) * 0.42))}px`
                      return bg ? (
                        <span
                          key={`${w}-${idx}`}
                          className="px-1.5 py-0.5 rounded font-black uppercase text-black leading-tight shadow"
                          style={{ backgroundColor: bg, fontSize: fs }}
                        >
                          {w}
                        </span>
                      ) : (
                        <span
                          key={`${w}-${idx}`}
                          className="font-black uppercase text-white leading-tight"
                          style={{
                            fontSize: fs,
                            WebkitTextStroke: '1.5px #000',
                            paintOrder: 'stroke fill',
                            textShadow: '0 2px 6px rgba(0,0,0,0.95)',
                          }}
                        >
                          {w}
                        </span>
                      )
                    })}
                  </div>
                ) : (
                  <span
                    dir="auto"
                    className="px-3 py-1 rounded-lg text-white font-extrabold text-center shadow-lg line-clamp-2 max-w-[84%]"
                    style={{
                      background: 'linear-gradient(135deg, rgba(9,9,11,0.88), rgba(24,24,27,0.78))',
                      border: `1.5px solid ${activeCapPreset?.primary || '#FACC15'}`,
                      fontSize: `${Math.max(10, Math.round((headlineCfg.font_size ?? 26) * 0.45))}px`,
                      lineHeight: 1.2,
                    }}
                  >
                    {headline}
                  </span>
                )}
              </div>
            )}

            {activeMg && (
              <div className="pointer-events-none absolute top-16 inset-x-4 flex justify-center">
                <div
                  dir="auto"
                  className="rounded-xl bg-zinc-950/90 border-2 p-3 text-center shadow-2xl max-w-[88%]"
                  style={{ borderColor: activeCapPreset?.primary || '#FACC15' }}
                >
                  <div className="text-[10px] font-bold uppercase tracking-wider text-amber-400">
                    {activeMg.title || activeMg.template}
                  </div>
                  {activeMg.value && <div className="text-xl font-black text-white">{activeMg.value}</div>}
                  {activeMg.subtitle && <div className="text-[11px] text-zinc-300">{activeMg.subtitle}</div>}
                </div>
              </div>
            )}

            {activeEmoji && (
              <div className="pointer-events-none absolute bottom-20 inset-x-0 flex justify-center text-3xl drop-shadow-lg">
                {activeEmoji.emoji}
              </div>
            )}

            {capWindow.length > 0 && (
              <div
                dir="auto"
                className={`pointer-events-none absolute inset-x-3 flex flex-wrap justify-center gap-1.5 ${
                  isSplitRetention ? '-translate-y-1/2' : isViralNeon ? 'bottom-[24%]' : 'bottom-5'
                }`}
                style={isSplitRetention ? { top: `${splitTopPct}%` } : undefined}
              >
                {capWindow.map((w, i) => {
                  const gIdx = winStart + i
                  const isActive = gIdx === activeWordIdx
                  const isPast = activeWordIdx >= 0 && gIdx < activeWordIdx
                  if (isViralNeon) {
                    const color = neonScheme[i % neonScheme.length]
                    const glow =
                      color === '#FFFFFF'
                        ? '0 2px 6px rgba(0,0,0,0.95)'
                        : `0 0 ${isActive ? 14 : 6}px ${color}, 0 2px 6px rgba(0,0,0,0.95)`
                    return (
                      <span
                        key={`${w.start}-${i}`}
                        className="px-1 font-black italic uppercase transition-transform"
                        style={{
                          color,
                          fontSize: '18px',
                          WebkitTextStroke: '1.5px #000',
                          paintOrder: 'stroke fill',
                          textShadow: glow,
                          transform: isActive ? 'scale(1.12)' : 'scale(1)',
                        }}
                      >
                        {w.word}
                      </span>
                    )
                  }
                  const color =
                    isActive && toggles.highlight !== false
                      ? toggles.rainbow
                        ? RAINBOW[gIdx % RAINBOW.length]
                        : activeCapPreset?.primary || '#FACC15'
                      : activeCapPreset?.secondary || '#FFFFFF'
                  return (
                    <span
                      key={`${w.start}-${i}`}
                      className="px-1.5 py-0.5 rounded text-xs uppercase transition-transform"
                      style={{
                        color,
                        opacity: toggles.dim_previous && isPast ? 0.45 : 1,
                        fontWeight: toggles.bold === false ? 600 : 900,
                        fontStyle: toggles.italic ? 'italic' : 'normal',
                        backgroundColor: 'rgba(0,0,0,0.55)',
                        textShadow: isActive && toggles.word_glow ? `0 0 12px ${color}` : undefined,
                        transform: isActive ? 'scale(1.08)' : undefined,
                      }}
                    >
                      {w.word}
                    </span>
                  )
                })}
              </div>
            )}
          </div>

          <div className="w-full flex items-center gap-2">
            <button
              type="button"
              onClick={togglePlay}
              className="p-2 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-zinc-100"
            >
              {playing ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4" />}
            </button>
            <input
              type="range"
              min={0}
              max={clipDuration}
              step={0.05}
              value={Math.min(relTime, clipDuration)}
              onChange={(e) => {
                const r = parseFloat(e.target.value)
                setRelTime(r)
                if (videoRef.current) videoRef.current.currentTime = startTime + r
                if (retVideoRef.current && isSplitRetention) {
                  retVideoRef.current.currentTime = (retentionCfg.retention_start_offset ?? 0) + r
                }
              }}
              className="flex-1 accent-amber-400"
            />
            <span className="text-xs font-mono text-zinc-400">
              {relTime.toFixed(1)}s / {clipDuration.toFixed(1)}s
            </span>
          </div>
        </div>

        {/* Right Inspector: 15 Caption Styles, Style Packs, Music/SFX */}
        <div className="lg:col-span-7 p-5 rounded-2xl bg-zinc-900/70 border border-zinc-800 space-y-5">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div className="space-y-1">
              <label className="text-xs text-zinc-400">On-Screen Headline</label>
              <input
                type="text"
                value={headline}
                onChange={(e) => setHeadline(e.target.value)}
                className="w-full px-3 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-sm"
              />
            </div>

            <div className="space-y-1">
              <label className="text-xs text-zinc-400">Apply Saved Style Pack</label>
              <select
                value={clip.style_pack_id ?? ''}
                onChange={async (e) => {
                  const id = Number(e.target.value)
                  if (!id) return
                  const updated = await applyStylePack(clip.id, id)
                  setTimeline(updated.timeline_json || {})
                  onRefresh()
                }}
                className="w-full px-3 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-sm"
              >
                <option value="">Custom / Default</option>
                {stylePacks.map((sp) => (
                  <option key={sp.id} value={sp.id}>
                    {sp.name} ({sp.caption_preset})
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* Headline Controls (Face-Safe, Duration Mode, Offset, Size, Keyword Boxes) */}
          <div className="p-3 rounded-xl bg-zinc-950 border border-zinc-800 space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="text-xs font-semibold text-zinc-300">Headline Overlay Controls</span>
                <button
                  type="button"
                  onClick={applyViralNeonPreset}
                  className="px-2 py-0.5 rounded bg-cyan-400/15 border border-cyan-400/40 text-[11px] font-bold text-cyan-300 hover:bg-cyan-400/25"
                >
                  ⚡ Apply Brez / Viral Neon
                </button>
              </div>
              <div className="flex items-center gap-1.5">
                {(['hook', 'full', 'hidden'] as const).map((mode) => (
                  <button
                    key={mode}
                    type="button"
                    onClick={() =>
                      updateHeadlineCfg({
                        duration_mode: mode,
                        show_headline: mode !== 'hidden',
                      })
                    }
                    className={`px-2 py-0.5 rounded text-[11px] border capitalize ${
                      (headlineCfg.duration_mode ?? 'hook') === mode
                        ? 'bg-amber-400/15 border-amber-400/50 text-amber-200'
                        : 'bg-zinc-900 border-zinc-800 text-zinc-400'
                    }`}
                  >
                    {mode === 'hook' ? 'Hook Only' : mode === 'full' ? 'Full Clip' : 'Hidden'}
                  </button>
                ))}
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-1.5">
              {(
                [
                  ['auto', 'Auto Face-Safe', 5],
                  ['top', 'Top', 5],
                  ['above_captions', 'Above Captions', 65],
                ] as const
              ).map(([pos, label, defaultY]) => (
                <button
                  key={pos}
                  type="button"
                  onClick={() =>
                    updateHeadlineCfg({
                      position: pos,
                      y_offset_pct: defaultY,
                      manual_offset: pos !== 'auto',
                    })
                  }
                  className={`px-2 py-1 rounded text-[11px] border ${
                    (headlineCfg.position ?? 'auto') === pos
                      ? 'bg-emerald-500/15 border-emerald-500/40 text-emerald-300'
                      : 'bg-zinc-900 border-zinc-800 text-zinc-400'
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-[11px] text-zinc-400">
              {(headlineCfg.duration_mode ?? 'hook') === 'hook' && (
                <label className="flex flex-col gap-1">
                  <span>Hook Duration: {(headlineCfg.hook_duration ?? 3.0).toFixed(1)}s</span>
                  <input
                    type="range"
                    min={1.5}
                    max={6.0}
                    step={0.5}
                    value={headlineCfg.hook_duration ?? 3.0}
                    onChange={(e) => updateHeadlineCfg({ hook_duration: Number(e.target.value) })}
                    className="accent-amber-400"
                  />
                </label>
              )}
              <label className="flex flex-col gap-1">
                <span>Y-Offset: {headlineCfg.y_offset_pct ?? 5}%</span>
                <input
                  type="range"
                  min={3}
                  max={72}
                  step={1}
                  value={headlineCfg.y_offset_pct ?? 5}
                  onChange={(e) =>
                    updateHeadlineCfg({ y_offset_pct: Number(e.target.value), manual_offset: true })
                  }
                  className="accent-amber-400"
                />
              </label>
              <label className="flex flex-col gap-1">
                <span>Font Size: {headlineCfg.font_size ?? 26}px</span>
                <input
                  type="range"
                  min={18}
                  max={42}
                  step={1}
                  value={headlineCfg.font_size ?? 26}
                  onChange={(e) => updateHeadlineCfg({ font_size: Number(e.target.value) })}
                  className="accent-amber-400"
                />
              </label>
            </div>

            {/* Clickable Headline Keyword Box Tagger */}
            {headlineWords.length > 0 && (
              <div className="pt-2 border-t border-zinc-800/80 space-y-1.5">
                <div className="flex items-center justify-between text-[11px]">
                  <span className="text-zinc-400">
                    Click headline words to cycle highlight box (None → Cyan → Yellow → Green → Red):
                  </span>
                  <button
                    type="button"
                    onClick={async () => {
                      const res = await tagClipHeadline(clip.id)
                      updateHeadlineCfg({ style: 'keyword-boxed', highlights: res.highlights })
                    }}
                    className="px-2 py-0.5 rounded bg-zinc-800 hover:bg-zinc-700 text-amber-300"
                  >
                    AI Tag Keywords
                  </button>
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {headlineWords.map((w, idx) => {
                    const tag = headlineCfg.highlights?.[String(idx)]
                    const bg = tag ? KW_COLORS[tag] : undefined
                    return (
                      <button
                        key={`${w}-${idx}`}
                        type="button"
                        onClick={() => {
                          if (headlineCfg.style !== 'keyword-boxed') {
                            updateHeadlineCfg({ style: 'keyword-boxed' })
                          }
                          cycleHeadlineWordColor(idx)
                        }}
                        className="px-2 py-0.5 rounded text-xs font-bold uppercase border border-zinc-700"
                        style={{
                          backgroundColor: bg || '#18181b',
                          color: bg ? '#000000' : '#f4f4f5',
                        }}
                      >
                        {w}
                      </button>
                    )
                  })}
                </div>
              </div>
            )}
          </div>

          {/* Reframing Layout Mode & Gaming Facecam */}
          <div className="p-3 rounded-xl bg-zinc-950 border border-zinc-800 space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-semibold text-zinc-300">Reframing Layout</span>
              <div className="flex flex-wrap gap-1">
                {(
                  [
                    ['auto', 'Auto'],
                    ['face_track', 'Face Track'],
                    ['split_gaming', 'Split Gaming'],
                    ['split_dual', 'Split Dual'],
                    ['split_retention', 'Split Retention'],
                    ['center_crop', 'Center Crop'],
                  ] as const
                ).map(([mode, lbl]) => (
                  <button
                    key={mode}
                    type="button"
                    onClick={() => setLayoutMode(mode)}
                    className={`px-2 py-0.5 rounded text-[11px] border ${
                      layoutMode === mode
                        ? 'bg-cyan-400/15 border-cyan-400/50 text-cyan-200'
                        : 'bg-zinc-900 border-zinc-800 text-zinc-400'
                    }`}
                  >
                    {lbl}
                  </button>
                ))}
              </div>
            </div>
            {layoutMode === 'split_gaming' && (
              <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-zinc-400">
                <span>Facecam Corner:</span>
                {(['top-left', 'top-right', 'bottom-left', 'bottom-right', 'none'] as const).map((corner) => (
                  <button
                    key={corner}
                    type="button"
                    onClick={() => setFacecamCorner(corner)}
                    className={`px-2 py-0.5 rounded border capitalize ${
                      facecamCorner === corner
                        ? 'bg-amber-400/15 border-amber-400/50 text-amber-200'
                        : 'bg-zinc-900 border-zinc-800 text-zinc-400'
                    }`}
                  >
                    {corner}
                  </button>
                ))}
              </div>
            )}
            {layoutMode === 'split_retention' && (
              <div className="pt-2 border-t border-zinc-800 space-y-2.5 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-cyan-300">Split-Screen Retention B-Roll</span>
                  <button
                    type="button"
                    disabled={retentionVideos.length === 0}
                    onClick={async () => {
                      const updated = await shuffleClipRetention(clip.id)
                      setTimeline(updated.timeline_json || {})
                      onRefresh()
                    }}
                    className="px-2 py-1 rounded bg-cyan-400/15 hover:bg-cyan-400/25 border border-cyan-400/40 text-cyan-200 text-[11px] font-semibold disabled:opacity-40"
                  >
                    Randomize Segment ({(retentionCfg.retention_start_offset ?? 0).toFixed(1)}s)
                  </button>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                  <select
                    value={retentionCfg.retention_video_path || 'auto_random'}
                    onChange={(e) => updateRetentionCfg({ retention_video_path: e.target.value })}
                    className="px-2 py-1.5 rounded bg-zinc-900 border border-zinc-800 text-xs"
                  >
                    <option value="auto_random">Auto Random ({retentionVideos.length} clips)</option>
                    {retentionVideos.map((v) => (
                      <option key={v.id} value={v.rel_path}>
                        [{v.category}] {v.name} ({v.duration.toFixed(0)}s)
                      </option>
                    ))}
                  </select>

                  <select
                    value={retentionCfg.split_ratio || '50/50'}
                    onChange={(e) => updateRetentionCfg({ split_ratio: e.target.value as RetentionConfig['split_ratio'] })}
                    className="px-2 py-1.5 rounded bg-zinc-900 border border-zinc-800 text-xs"
                  >
                    <option value="50/50">Split: 50/50</option>
                    <option value="55/45">Split: 55/45</option>
                    <option value="60/40">Split: 60/40</option>
                  </select>

                  <select
                    value={retentionCfg.divider_style || 'thin_line'}
                    onChange={(e) => updateRetentionCfg({ divider_style: e.target.value as RetentionConfig['divider_style'] })}
                    className="px-2 py-1.5 rounded bg-zinc-900 border border-zinc-800 text-xs"
                  >
                    <option value="thin_line">Divider: Thin Line</option>
                    <option value="soft_gradient">Divider: Soft Gradient</option>
                    <option value="none">Divider: None</option>
                  </select>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <select
                    value={retCategory}
                    onChange={(e) => setRetCategory(e.target.value)}
                    className="px-2 py-1 rounded bg-zinc-900 border border-zinc-800 text-[11px]"
                  >
                    <option value="minecraft">minecraft</option>
                    <option value="subway_surfers">subway_surfers</option>
                    <option value="gta">gta</option>
                    <option value="satisfying">satisfying</option>
                    <option value="custom">custom</option>
                  </select>
                  <label className="px-2 py-1 rounded bg-zinc-800 hover:bg-zinc-700 text-[11px] cursor-pointer">
                    Upload MP4
                    <input
                      type="file"
                      accept=".mp4,.mov,.mkv,.webm"
                      className="hidden"
                      onChange={async (e) => {
                        const f = e.target.files?.[0]
                        if (!f) return
                        setRetBusy(true)
                        try {
                          const item = await uploadRetentionVideo(f, retCategory)
                          setRetentionVideos((prev) => [...prev, item])
                          updateRetentionCfg({ retention_video_path: item.rel_path, retention_start_offset: 0 })
                        } finally {
                          setRetBusy(false)
                        }
                      }}
                    />
                  </label>
                  <input
                    type="url"
                    value={retUrl}
                    onChange={(e) => setRetUrl(e.target.value)}
                    placeholder="Or YouTube URL for B-roll..."
                    className="flex-1 min-w-[160px] px-2 py-1 rounded bg-zinc-900 border border-zinc-800 text-[11px]"
                  />
                  <button
                    type="button"
                    disabled={retBusy || !retUrl.trim()}
                    onClick={async () => {
                      setRetBusy(true)
                      try {
                        const item = await downloadRetentionVideo(retUrl, retCategory)
                        setRetentionVideos((prev) => [...prev, item])
                        updateRetentionCfg({ retention_video_path: item.rel_path, retention_start_offset: 0 })
                        setRetUrl('')
                      } finally {
                        setRetBusy(false)
                      }
                    }}
                    className="px-2.5 py-1 rounded bg-zinc-800 hover:bg-zinc-700 text-[11px] disabled:opacity-40"
                  >
                    {retBusy ? 'Saving...' : 'Download'}
                  </button>
                </div>
              </div>
            )}
          </div>

          {/* 16 Caption Presets + Data-Backed Recommendations */}
          <div className="space-y-2">
            {recommendations && recommendations.top_recommendations.length > 0 && (
              <div className="p-3 rounded-xl bg-zinc-950 border border-amber-400/25 space-y-2">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-semibold text-amber-300">
                    Recommended for {recommendations.genre_label}
                  </span>
                  <span className="text-[11px] text-zinc-400">
                    Measured pace: {recommendations.speaking_pace_wps} wps
                  </span>
                </div>
                <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
                  {recommendations.top_recommendations.map((rec) => (
                    <div
                      key={rec.preset_id}
                      className="p-2.5 rounded-lg bg-zinc-900/90 border border-zinc-800 flex flex-col justify-between gap-2"
                    >
                      <div className="space-y-1">
                        <div className="flex items-center justify-between gap-1">
                          <span className="text-xs font-bold text-zinc-100 truncate">{rec.preset_name}</span>
                          <span
                            title={`Pacing: ${rec.breakdown.pacing_pts}/30 · Genre: ${rec.breakdown.genre_pts}/35 · Aspect: ${rec.breakdown.aspect_pts}/20 · Language: ${rec.breakdown.language_pts}/15 (${rec.breakdown.speaking_pace_wps} wps)`}
                            className="px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-300 text-[10px] font-bold cursor-help shrink-0"
                          >
                            {rec.fit_score}% Fit
                          </span>
                        </div>
                        <div className="flex flex-wrap gap-1">
                          <span className="px-1.5 py-0.5 rounded bg-zinc-800 text-[10px] text-cyan-300">
                            {rec.trend_tier}
                          </span>
                          <span className="px-1.5 py-0.5 rounded bg-zinc-800 text-[10px] text-zinc-400 truncate max-w-full">
                            {rec.historical.label}
                          </span>
                        </div>
                        <p className="text-[10px] text-zinc-400 leading-snug">{rec.why_it_fits}</p>
                      </div>
                      <button
                        type="button"
                        onClick={() => {
                          if (rec.preset_id === 'viral-neon-italic') {
                            applyViralNeonPreset()
                          } else {
                            setTimeline((prev) => ({ ...prev, caption_preset: rec.preset_id }))
                          }
                        }}
                        className="w-full py-1 rounded bg-amber-400/15 hover:bg-amber-400/25 border border-amber-400/40 text-[11px] font-semibold text-amber-200"
                      >
                        Apply Preset
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div className="text-xs font-semibold text-zinc-300">Caption Styles ({presets?.caption_presets.length ?? 16})</div>
            <div className="grid grid-cols-3 sm:grid-cols-5 gap-1.5">
              {(presets?.caption_presets ?? []).map((cp) => {
                const active = (timeline.caption_preset || 'hormozi-bold') === cp.id
                return (
                  <button
                    key={cp.id}
                    type="button"
                    onClick={() => setTimeline((prev) => ({ ...prev, caption_preset: cp.id }))}
                    className={`px-2 py-1.5 rounded-lg border text-[11px] font-semibold truncate ${
                      active
                        ? 'bg-amber-400/15 border-amber-400/60 text-amber-200'
                        : 'bg-zinc-950 border-zinc-800 text-zinc-400 hover:text-zinc-200'
                    }`}
                  >
                    <span
                      className="inline-block h-2 w-2 rounded-full mr-1.5"
                      style={{ backgroundColor: cp.primary }}
                    />
                    {cp.name}
                  </button>
                )
              })}
            </div>

            <div className="flex flex-wrap gap-1.5 pt-1">
              {(
                [
                  ['bold', 'Bold'],
                  ['italic', 'Italic'],
                  ['highlight', 'Highlight'],
                  ['dim_previous', 'Dim Previous'],
                  ['rainbow', 'Rainbow'],
                  ['word_glow', 'Word Glow'],
                ] as [keyof CaptionToggles, string][]
              ).map(([k, lbl]) => (
                <button
                  key={k}
                  type="button"
                  onClick={() => updateToggle(k)}
                  className={`px-2.5 py-1 rounded-md text-xs border ${
                    toggles[k]
                      ? 'bg-amber-400/15 border-amber-400/40 text-amber-200'
                      : 'bg-zinc-950 border-zinc-800 text-zinc-400'
                  }`}
                >
                  {lbl}
                </button>
              ))}
              <button
                type="button"
                onClick={() =>
                  setTimeline((prev) => ({ ...prev, emojis_enabled: !(prev.emojis_enabled !== false) }))
                }
                className={`px-2.5 py-1 rounded-md text-xs border ${
                  timeline.emojis_enabled !== false
                    ? 'bg-emerald-500/15 border-emerald-500/40 text-emerald-300'
                    : 'bg-zinc-950 border-zinc-800 text-zinc-400'
                }`}
              >
                Auto-Emoji {timeline.emojis_enabled !== false ? 'ON' : 'OFF'}
              </button>
            </div>

            {/* Chunking & Neon Palette Customization */}
            <div className="flex flex-wrap items-center gap-3 pt-1 text-xs text-zinc-400">
              <div className="flex items-center gap-1">
                <span>Words/Chunk:</span>
                {[1, 2, 3, 4].map((n) => (
                  <button
                    key={n}
                    type="button"
                    onClick={() => setTimeline((prev) => ({ ...prev, max_words_per_line: n }))}
                    className={`px-2 py-0.5 rounded border ${
                      chunkSize === n
                        ? 'bg-amber-400/20 border-amber-400/50 text-amber-200'
                        : 'bg-zinc-950 border-zinc-800 text-zinc-400'
                    }`}
                  >
                    {n}
                  </button>
                ))}
              </div>
              {isViralNeon && (
                <div className="flex items-center gap-1">
                  <span>Neon Pair:</span>
                  {(['classic', 'cyber', 'fire'] as const).map((pal) => (
                    <button
                      key={pal}
                      type="button"
                      onClick={() => setTimeline((prev) => ({ ...prev, neon_palette: pal }))}
                      className={`px-2 py-0.5 rounded border capitalize ${
                        (timeline.neon_palette || 'classic') === pal
                          ? 'bg-cyan-400/20 border-cyan-400/50 text-cyan-200'
                          : 'bg-zinc-950 border-zinc-800 text-zinc-400'
                      }`}
                    >
                      {pal}
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* Music Selector */}
          <div className="space-y-1.5">
            <label className="text-xs font-semibold text-zinc-300 flex items-center gap-1.5">
              <Music className="h-3.5 w-3.5 text-amber-400" /> Background Music (./assets/music)
            </label>
            <select
              value={timeline.music?.filename ?? ''}
              onChange={(e) =>
                setTimeline((prev) => ({
                  ...prev,
                  music: e.target.value ? { filename: e.target.value, volume: 0.18, ducking: true } : null,
                }))
              }
              className="w-full px-3 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-xs"
            >
              <option value="">None (Speech Only · -14 LUFS)</option>
              {(presets?.audio_assets.music ?? []).map((m) => (
                <option key={m.name} value={m.name}>
                  {m.name}
                </option>
              ))}
            </select>
          </div>
        </div>
      </div>

      {/* Multi-Track Non-Destructive Timeline */}
      <div className="p-5 rounded-2xl bg-zinc-900/70 border border-zinc-800 space-y-4">
        <div className="text-xs font-semibold uppercase tracking-wider text-zinc-400">
          Non-Destructive Multi-Track Timeline
        </div>

        {/* Track 1: Video Trim */}
        <div className="p-3 rounded-xl bg-zinc-950 border border-zinc-800 flex flex-wrap items-center justify-between gap-3">
          <span className="text-xs font-semibold text-sky-300 w-28">1. Video Cut</span>
          <div className="flex items-center gap-2 text-xs">
            <label className="text-zinc-400">Start (s)</label>
            <input
              type="number"
              step={0.1}
              value={startTime}
              onChange={(e) => setStartTime(Number(e.target.value))}
              className="w-20 px-2 py-1 rounded bg-zinc-900 border border-zinc-800"
            />
            <label className="text-zinc-400">End (s)</label>
            <input
              type="number"
              step={0.1}
              value={endTime}
              onChange={(e) => setEndTime(Number(e.target.value))}
              className="w-20 px-2 py-1 rounded bg-zinc-900 border border-zinc-800"
            />
          </div>
        </div>

        {/* Track 2: Word-Level Editable Captions */}
        <div className="p-3 rounded-xl bg-zinc-950 border border-zinc-800 space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-amber-300">2. Captions (Click any word to edit)</span>
            <span className="text-[11px] text-zinc-500">{captions.length} words</span>
          </div>
          <div className="flex flex-wrap gap-1 max-h-28 overflow-y-auto">
            {captions.map((w, idx) => (
              <button
                key={`${w.start}-${idx}`}
                type="button"
                onClick={() => setSelectedWordIdx(idx)}
                className={`px-2 py-0.5 rounded text-xs border ${
                  selectedWordIdx === idx
                    ? 'bg-amber-400 text-zinc-950 border-amber-300 font-bold'
                    : 'bg-zinc-900 text-zinc-300 border-zinc-800 hover:border-zinc-700'
                }`}
              >
                {w.word}
              </button>
            ))}
          </div>
          {selectedWordIdx !== null && captions[selectedWordIdx] && (
            <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-zinc-800 text-xs">
              <input
                type="text"
                value={captions[selectedWordIdx].word}
                onChange={(e) => updateWord(selectedWordIdx, { word: e.target.value })}
                className="px-2 py-1 rounded bg-zinc-900 border border-zinc-700 w-36"
              />
              <label className="text-zinc-400">Start</label>
              <input
                type="number"
                step={0.05}
                value={captions[selectedWordIdx].start}
                onChange={(e) => updateWord(selectedWordIdx, { start: Number(e.target.value) })}
                className="px-2 py-1 rounded bg-zinc-900 border border-zinc-700 w-20"
              />
              <label className="text-zinc-400">End</label>
              <input
                type="number"
                step={0.05}
                value={captions[selectedWordIdx].end}
                onChange={(e) => updateWord(selectedWordIdx, { end: Number(e.target.value) })}
                className="px-2 py-1 rounded bg-zinc-900 border border-zinc-700 w-20"
              />
            </div>
          )}
        </div>

        {/* Track 3: Motion Graphics (22 Templates) */}
        <div className="p-3 rounded-xl bg-zinc-950 border border-zinc-800 space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-emerald-300">
              3. Motion Graphics ({motionGraphics.length})
            </span>
            <button
              type="button"
              onClick={addMotionGraphic}
              className="px-2 py-1 rounded bg-zinc-800 hover:bg-zinc-700 text-xs inline-flex items-center gap-1"
            >
              <Plus className="h-3 w-3" /> Add Overlay
            </button>
          </div>
          <div className="space-y-2">
            {motionGraphics.map((mg, idx) => (
              <div key={mg.id} className="grid grid-cols-1 md:grid-cols-6 gap-2 items-center bg-zinc-900/70 p-2 rounded-lg">
                <select
                  value={mg.template}
                  onChange={(e) => {
                    const next = [...motionGraphics]
                    next[idx] = { ...mg, template: e.target.value }
                    setTimeline((prev) => ({ ...prev, motion_graphics: next }))
                  }}
                  className="px-2 py-1 rounded bg-zinc-950 border border-zinc-800 text-xs"
                >
                  {(presets?.motion_graphic_templates ?? []).map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.name}
                    </option>
                  ))}
                </select>
                <input
                  type="text"
                  value={mg.title}
                  onChange={(e) => {
                    const next = [...motionGraphics]
                    next[idx] = { ...mg, title: e.target.value }
                    setTimeline((prev) => ({ ...prev, motion_graphics: next }))
                  }}
                  placeholder="Title"
                  className="px-2 py-1 rounded bg-zinc-950 border border-zinc-800 text-xs"
                />
                <input
                  type="text"
                  value={mg.value}
                  onChange={(e) => {
                    const next = [...motionGraphics]
                    next[idx] = { ...mg, value: e.target.value }
                    setTimeline((prev) => ({ ...prev, motion_graphics: next }))
                  }}
                  placeholder="Value"
                  className="px-2 py-1 rounded bg-zinc-950 border border-zinc-800 text-xs"
                />
                <input
                  type="number"
                  step={0.1}
                  value={mg.start}
                  onChange={(e) => {
                    const next = [...motionGraphics]
                    next[idx] = { ...mg, start: Number(e.target.value) }
                    setTimeline((prev) => ({ ...prev, motion_graphics: next }))
                  }}
                  className="px-2 py-1 rounded bg-zinc-950 border border-zinc-800 text-xs"
                />
                <input
                  type="number"
                  step={0.1}
                  value={mg.end}
                  onChange={(e) => {
                    const next = [...motionGraphics]
                    next[idx] = { ...mg, end: Number(e.target.value) }
                    setTimeline((prev) => ({ ...prev, motion_graphics: next }))
                  }}
                  className="px-2 py-1 rounded bg-zinc-950 border border-zinc-800 text-xs"
                />
                <button
                  type="button"
                  onClick={() =>
                    setTimeline((prev) => ({
                      ...prev,
                      motion_graphics: motionGraphics.filter((_, i) => i !== idx),
                    }))
                  }
                  className="p-1.5 rounded bg-rose-500/15 text-rose-300 hover:bg-rose-500/25 justify-self-end"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            ))}
          </div>
        </div>

        {/* Track 4: Zoom Keyframes */}
        <div className="p-3 rounded-xl bg-zinc-950 border border-zinc-800 space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-purple-300 flex items-center gap-1.5">
              <ZoomIn className="h-3.5 w-3.5" /> 4. Zoom Punch-Ins ({zoomKeyframes.length})
            </span>
            <button
              type="button"
              onClick={addZoomKeyframe}
              className="px-2 py-1 rounded bg-zinc-800 hover:bg-zinc-700 text-xs inline-flex items-center gap-1"
            >
              <Plus className="h-3 w-3" /> Add Zoom
            </button>
          </div>
          <div className="flex flex-wrap gap-2">
            {zoomKeyframes.map((zk, idx) => (
              <div key={zk.id} className="px-2.5 py-1 rounded-lg bg-zinc-900 border border-zinc-800 text-xs flex items-center gap-2">
                <span>@{zk.time}s ({zk.scale}x)</span>
                <button
                  type="button"
                  onClick={() =>
                    setTimeline((prev) => ({
                      ...prev,
                      zoom_keyframes: zoomKeyframes.filter((_, i) => i !== idx),
                    }))
                  }
                  className="text-rose-400 hover:text-rose-300"
                >
                  ×
                </button>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}
