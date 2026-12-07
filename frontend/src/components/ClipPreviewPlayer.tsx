import { useEffect, useMemo, useRef, useState } from 'react'
import { Pause, Play, Scissors } from 'lucide-react'
import { updateClip, type Clip, type Project } from '../api/client'
import type { AspectRatioPreset } from '../constants/aspectRatios'

interface ClipPreviewPlayerProps {
  clip: Clip
  project?: Project | null
  preset: AspectRatioPreset
  onRefresh: () => void
}

export function ClipPreviewPlayer({ clip, project, preset, onRefresh }: ClipPreviewPlayerProps) {
  const videoRef = useRef<HTMLVideoElement | null>(null)
  const hasLocalVideo = project ? Boolean(project.has_local_video) : true
  const [playing, setPlaying] = useState(false)
  const [useRendered, setUseRendered] = useState(() => Boolean(clip.render_path && !hasLocalVideo))
  const [relTime, setRelTime] = useState(0)
  const [savingTrim, setSavingTrim] = useState(false)

  const clipDuration = Math.max(0.5, clip.end_time - clip.start_time)
  const captions = useMemo(() => clip.timeline_json?.captions ?? [], [clip.timeline_json])

  useEffect(() => {
    if (clip.render_path && !hasLocalVideo) {
      setUseRendered(true)
    } else if (!clip.render_path) {
      setUseRendered(false)
    }
  }, [clip.id, clip.render_path, hasLocalVideo])

  const isYouTubeEmbed = Boolean(
    !useRendered && !hasLocalVideo && project?.source_type === 'youtube' && project?.youtube_id
  )
  const youtubeEmbedUrl = isYouTubeEmbed
    ? `https://www.youtube.com/embed/${project!.youtube_id}?start=${Math.floor(clip.start_time)}&end=${Math.ceil(clip.end_time)}&autoplay=0&rel=0`
    : ''

  const activeSource = useRendered && clip.render_path
    ? clip.render_path
    : hasLocalVideo
      ? `/api/projects/${clip.project_id}/stream`
      : ''

  useEffect(() => {
    setPlaying(false)
    setRelTime(0)
  }, [activeSource, clip.id])

  function handleLoadedMetadata() {
    const v = videoRef.current
    if (!v) return
    if (!useRendered) {
      v.currentTime = clip.start_time
    }
  }

  function handleTimeUpdate() {
    const v = videoRef.current
    if (!v) return
    if (useRendered) {
      setRelTime(v.currentTime)
      return
    }
    if (v.currentTime < clip.start_time - 0.15) {
      v.currentTime = clip.start_time
      setRelTime(0)
      return
    }
    if (v.currentTime >= clip.end_time) {
      v.currentTime = clip.start_time
      setRelTime(0)
      if (!v.paused) v.play().catch(() => {})
      return
    }
    setRelTime(Math.max(0, v.currentTime - clip.start_time))
  }

  function togglePlay() {
    const v = videoRef.current
    if (!v) return
    if (v.paused) {
      if (!useRendered && (v.currentTime < clip.start_time || v.currentTime >= clip.end_time)) {
        v.currentTime = clip.start_time
      }
      v.play().then(() => setPlaying(true)).catch(() => {})
    } else {
      v.pause()
      setPlaying(false)
    }
  }

  function handleSeek(e: React.ChangeEvent<HTMLInputElement>) {
    const nextRel = parseFloat(e.target.value)
    setRelTime(nextRel)
    const v = videoRef.current
    if (!v) return
    v.currentTime = useRendered ? nextRel : clip.start_time + nextRel
  }

  async function adjustTrim(which: 'start' | 'end', delta: number) {
    setSavingTrim(true)
    try {
      const nextStart = which === 'start' ? Math.max(0, Number((clip.start_time + delta).toFixed(2))) : clip.start_time
      const nextEnd = which === 'end' ? Math.max(nextStart + 1.0, Number((clip.end_time + delta).toFixed(2))) : clip.end_time
      if (nextEnd <= nextStart + 0.5) return
      await updateClip(clip.id, { start_time: nextStart, end_time: nextEnd })
      if (videoRef.current && !useRendered) {
        videoRef.current.currentTime = nextStart
      }
      onRefresh()
    } finally {
      setSavingTrim(false)
    }
  }

  // Find current 4-word caption window synced to relTime
  const captionWindow = useMemo(() => {
    if (!captions.length) return []
    const activeIdx = captions.findIndex((w) => relTime >= w.start && relTime <= w.end)
    const anchor = activeIdx >= 0 ? activeIdx : captions.findIndex((w) => w.start > relTime)
    const idx = anchor >= 0 ? anchor : captions.length - 1
    const windowStart = Math.floor(idx / 4) * 4
    return captions.slice(windowStart, windowStart + 4).map((w, i) => ({
      ...w,
      isActive: windowStart + i === activeIdx,
    }))
  }, [captions, relTime])

  return (
    <div className="space-y-2.5">
      {clip.render_path && (
        <div className="flex items-center justify-end gap-1.5 text-[11px]">
          <button
            type="button"
            onClick={() => setUseRendered(false)}
            className={`px-2 py-0.5 rounded border ${
              !useRendered ? 'bg-amber-400/15 border-amber-400/40 text-amber-200' : 'border-zinc-800 text-zinc-400'
            }`}
          >
            {!hasLocalVideo && project?.youtube_id ? 'YouTube Preview' : 'Instant Preview'}
          </button>
          <button
            type="button"
            onClick={() => setUseRendered(true)}
            className={`px-2 py-0.5 rounded border ${
              useRendered ? 'bg-emerald-500/15 border-emerald-500/40 text-emerald-300' : 'border-zinc-800 text-zinc-400'
            }`}
          >
            Rendered MP4
          </button>
        </div>
      )}

      {/* Aspect-Aware Video Frame */}
      <div className="rounded-xl bg-zinc-950 border border-zinc-800 p-3 flex justify-center">
        <div
          onClick={isYouTubeEmbed || !activeSource ? undefined : togglePlay}
          className={`relative overflow-hidden rounded-lg bg-black border border-zinc-800 ${
            isYouTubeEmbed ? '' : 'cursor-pointer'
          } group ${isYouTubeEmbed ? 'w-full aspect-video' : `${preset.aspectClass} ${preset.id === '16:9' ? 'w-full' : 'h-72'}`}`}
        >
          {isYouTubeEmbed ? (
            <iframe
              key={youtubeEmbedUrl}
              src={youtubeEmbedUrl}
              title={clip.title}
              allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
              allowFullScreen
              className="w-full h-full border-0"
            />
          ) : activeSource ? (
            <video
              ref={videoRef}
              src={activeSource}
              preload="metadata"
              playsInline
              onLoadedMetadata={handleLoadedMetadata}
              onTimeUpdate={handleTimeUpdate}
              onEnded={() => setPlaying(false)}
              className="w-full h-full object-cover"
            />
          ) : (
            <div className="w-full h-full flex items-center justify-center p-4 text-center text-xs text-zinc-500">
              No local source video. Render this clip to generate a local MP4 preview.
            </div>
          )}

          {/* Top Safe-Margin Headline Overlay (on instant local preview) */}
          {!useRendered && !isYouTubeEmbed && clip.headline && (
            <div className="pointer-events-none absolute top-3 inset-x-3 flex justify-center">
              <span className="px-2.5 py-1 rounded-md bg-amber-400 text-zinc-950 text-[11px] font-extrabold tracking-tight text-center shadow-md leading-tight line-clamp-2">
                {clip.headline}
              </span>
            </div>
          )}

          {/* Bottom Safe-Margin Word-Synced Captions */}
          {!useRendered && !isYouTubeEmbed && captionWindow.length > 0 && (
            <div className="pointer-events-none absolute bottom-4 inset-x-3 flex flex-wrap justify-center gap-1">
              {captionWindow.map((w, i) => (
                <span
                  key={`${w.start}-${i}`}
                  className={`px-1.5 py-0.5 rounded text-xs font-black uppercase tracking-tight transition-transform ${
                    w.isActive
                      ? 'bg-amber-400 text-zinc-950 scale-105'
                      : 'bg-black/75 text-white'
                  }`}
                >
                  {w.word}
                </span>
              ))}
            </div>
          )}

          {/* Play/Pause Hover Badge */}
          {!isYouTubeEmbed && activeSource && (
            <div className="pointer-events-none absolute inset-0 flex items-center justify-center opacity-0 group-hover:opacity-100 transition-opacity bg-black/20">
              <div className="h-10 w-10 rounded-full bg-zinc-950/80 border border-zinc-700 flex items-center justify-center text-white">
                {playing ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4 ml-0.5" />}
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Scrubber & Quick Trim Controls */}
      <div className="space-y-1.5 px-1">
        {!isYouTubeEmbed && activeSource ? (
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={togglePlay}
              className="p-1.5 rounded-md bg-zinc-800 hover:bg-zinc-700 text-zinc-100"
              title={playing ? 'Pause' : 'Play clip preview'}
            >
              {playing ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
            </button>
            <input
              type="range"
              min={0}
              max={clipDuration}
              step={0.05}
              value={Math.min(relTime, clipDuration)}
              onChange={handleSeek}
              className="flex-1 accent-amber-400 h-1.5 bg-zinc-800 rounded-lg cursor-pointer"
            />
            <span className="text-[11px] font-mono text-zinc-400 w-20 text-right">
              {relTime.toFixed(1)}s / {clipDuration.toFixed(1)}s
            </span>
          </div>
        ) : isYouTubeEmbed ? (
          <div className="flex items-center justify-between text-[11px] text-zinc-400">
            <span>YouTube Embed Preview ({Math.floor(clip.start_time)}s – {Math.ceil(clip.end_time)}s)</span>
            <span className="font-mono text-zinc-500">{clipDuration.toFixed(1)}s</span>
          </div>
        ) : null}

        <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-zinc-400">
          <span className="inline-flex items-center gap-1 text-zinc-500">
            <Scissors className="h-3 w-3" /> Quick Trim
          </span>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              disabled={savingTrim}
              onClick={() => adjustTrim('start', -0.5)}
              className="px-1.5 py-0.5 rounded bg-zinc-800 hover:bg-zinc-700 text-zinc-200 disabled:opacity-50"
            >
              Start -0.5s
            </button>
            <button
              type="button"
              disabled={savingTrim}
              onClick={() => adjustTrim('start', 0.5)}
              className="px-1.5 py-0.5 rounded bg-zinc-800 hover:bg-zinc-700 text-zinc-200 disabled:opacity-50"
            >
              +0.5s
            </button>
            <span className="text-zinc-700">|</span>
            <button
              type="button"
              disabled={savingTrim}
              onClick={() => adjustTrim('end', -0.5)}
              className="px-1.5 py-0.5 rounded bg-zinc-800 hover:bg-zinc-700 text-zinc-200 disabled:opacity-50"
            >
              End -0.5s
            </button>
            <button
              type="button"
              disabled={savingTrim}
              onClick={() => adjustTrim('end', 0.5)}
              className="px-1.5 py-0.5 rounded bg-zinc-800 hover:bg-zinc-700 text-zinc-200 disabled:opacity-50"
            >
              +0.5s
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
