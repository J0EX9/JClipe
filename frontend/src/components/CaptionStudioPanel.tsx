import { useEffect, useMemo, useState } from 'react'
import { AlertTriangle, ChevronDown, ChevronUp, Frame, Sparkles, Type } from 'lucide-react'
import {
  fetchCaptionStyles,
  type CaptionStudioOptions,
  type CaptionStylePreset,
  type FramingMode,
} from '../api/client'

interface CaptionStudioPanelProps {
  value: CaptionStudioOptions
  onChange: (next: CaptionStudioOptions) => void
  framing: FramingMode
  onChangeFraming: (next: FramingMode) => void
  gameplayAssetsCount?: number
  previewProjectId?: number | null
}

const HEADLINE_COLORS = ['#FFE000', '#FFFFFF', '#2FED7B', '#FF3B30', '#00E5FF']

const FRAMING_CARDS: { id: FramingMode; label: string; desc: string }[] = [
  { id: 'smart_framing', label: 'Smart framing', desc: 'Face crop or blurred fallback' },
  { id: 'face_track', label: 'Face track', desc: 'Active speaker 9:16 crop' },
  { id: 'blurred_backdrop', label: 'Blurred backdrop', desc: '16:9 centered over blur' },
  { id: 'letterbox', label: 'Letterbox', desc: '16:9 on clean black bars' },
  { id: 'variety_pack', label: 'Variety pack', desc: 'Alternates styles per clip' },
  { id: 'split_gameplay', label: 'Split-screen gameplay', desc: 'Top speaker + bottom gameplay' },
]

export function CaptionStudioPanel({
  value,
  onChange,
  framing,
  onChangeFraming,
  gameplayAssetsCount = 0,
  previewProjectId = null,
}: CaptionStudioPanelProps) {
  const [activeTab, setActiveTab] = useState<'captions' | 'framing'>('captions')
  const [styles, setStyles] = useState<CaptionStylePreset[]>([])
  const [showAll, setShowAll] = useState(false)
  const [previewUrl, setPreviewUrl] = useState<string | null>(null)
  const [previewState, setPreviewState] = useState<'idle' | 'preparing' | 'ready'>('idle')

  useEffect(() => {
    fetchCaptionStyles()
      .then((res) => setStyles(res.styles || []))
      .catch(() => {})
  }, [])

  // Poll /api/projects/{id}/framing-preview cleanly while source_not_ready
  useEffect(() => {
    if (!previewProjectId) {
      setPreviewUrl(null)
      setPreviewState('idle')
      return
    }
    let cancelled = false
    let timer: number | undefined
    let attempts = 0

    async function checkPreview() {
      if (cancelled) return
      const url = `/api/projects/${previewProjectId}/framing-preview`
      try {
        const res = await fetch(url)
        if (cancelled) return
        if (res.ok) {
          setPreviewUrl(`${url}?t=${Date.now()}`)
          setPreviewState('ready')
          return
        }
        setPreviewState('preparing')
      } catch {
        if (!cancelled) setPreviewState('preparing')
      }
      attempts += 1
      if (attempts < 15 && !cancelled) {
        timer = window.setTimeout(checkPreview, 3000)
      }
    }

    checkPreview()
    return () => {
      cancelled = true
      if (timer) window.clearTimeout(timer)
    }
  }, [previewProjectId])

  const visibleStyles = useMemo(() => (showAll ? styles : styles.slice(0, 7)), [styles, showAll])

  const activePreset = useMemo(() => {
    if (value.caption_style === 'auto') {
      return styles.find((s) => s.id === 'default_pro') ?? styles[0] ?? null
    }
    return styles.find((s) => s.id === value.caption_style) ?? styles[0] ?? null
  }, [styles, value.caption_style])

  const effectivePos = framing === 'split_gameplay' ? 'middle' : value.caption_position
  const posClass =
    effectivePos === 'middle'
      ? 'top-1/2 -translate-y-1/2'
      : effectivePos === 'bottom'
        ? 'bottom-3'
        : 'bottom-9'

  const previewWords = useMemo(() => {
    const base = ['MAKE', 'EVERY', 'SECOND', 'COUNT']
    if (value.caption_emoji) {
      base[3] = 'COUNT 🔥'
    }
    return base
  }, [value.caption_emoji])

  return (
    <div className="rounded-xl bg-zinc-950/70 border border-zinc-800 p-3.5 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <div className="inline-flex rounded-lg bg-zinc-900 border border-zinc-800 p-0.5 text-xs">
            <button
              type="button"
              onClick={() => setActiveTab('captions')}
              className={`px-2.5 py-1 rounded-md inline-flex items-center gap-1.5 font-medium ${
                activeTab === 'captions'
                  ? 'bg-amber-400 text-zinc-950 font-bold'
                  : 'text-zinc-300 hover:text-white'
              }`}
            >
              <Type className="h-3.5 w-3.5" /> Captions &amp; Headline
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('framing')}
              className={`px-2.5 py-1 rounded-md inline-flex items-center gap-1.5 font-medium ${
                activeTab === 'framing'
                  ? 'bg-amber-400 text-zinc-950 font-bold'
                  : 'text-zinc-300 hover:text-white'
              }`}
            >
              <Frame className="h-3.5 w-3.5" /> Framing ({FRAMING_CARDS.find((f) => f.id === framing)?.label})
            </button>
          </div>
          <span className="text-[10px] px-1.5 py-0.5 rounded bg-zinc-900 border border-zinc-800 text-zinc-400">
            {styles.length || 23} styles · RTL Cairo
          </span>
        </div>

        {activeTab === 'captions' && styles.length > 7 && (
          <button
            type="button"
            onClick={() => setShowAll((s) => !s)}
            className="text-[11px] font-medium text-amber-300 hover:text-amber-200 inline-flex items-center gap-1"
          >
            {showAll ? (
              <>
                Show fewer <ChevronUp className="h-3.5 w-3.5" />
              </>
            ) : (
              <>
                Show all {styles.length} styles <ChevronDown className="h-3.5 w-3.5" />
              </>
            )}
          </button>
        )}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
        {/* Left: Captions or Framing Selector */}
        <div className="lg:col-span-8 space-y-3">
          {activeTab === 'captions' ? (
            <>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                <button
                  type="button"
                  onClick={() => onChange({ ...value, caption_style: 'auto' })}
                  className={`px-2.5 py-2 rounded-lg border text-left transition-colors ${
                    value.caption_style === 'auto'
                      ? 'bg-amber-400/15 border-amber-400 text-amber-200'
                      : 'bg-zinc-900/70 border-zinc-800 text-zinc-300 hover:border-zinc-700'
                  }`}
                >
                  <div className="flex items-center gap-1 text-[11px] font-bold">
                    <Sparkles className="h-3 w-3 text-amber-400" /> Auto
                  </div>
                  <div className="text-[10px] text-zinc-400 truncate">Smart default</div>
                </button>

                {visibleStyles.map((st) => {
                  const selected = value.caption_style === st.id
                  return (
                    <button
                      key={st.id}
                      type="button"
                      onClick={() => onChange({ ...value, caption_style: st.id })}
                      className={`px-2.5 py-2 rounded-lg border text-left transition-colors ${
                        selected
                          ? 'bg-amber-400/15 border-amber-400 text-amber-100'
                          : 'bg-zinc-900/70 border-zinc-800 text-zinc-300 hover:border-zinc-700'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-1">
                        <span className="text-[11px] font-bold truncate">{st.name}</span>
                        <span
                          className="h-2.5 w-2.5 rounded-full shrink-0 border border-white/20"
                          style={{
                            backgroundColor:
                              st.border_style === 3 && st.bg_color !== 'transparent'
                                ? st.bg_color
                                : st.active_color,
                          }}
                        />
                      </div>
                      <div className="text-[10px] text-zinc-500 truncate">{st.font_family}</div>
                    </button>
                  )
                })}
              </div>

              <div className="flex flex-wrap items-center gap-3 pt-1">
                <div className="flex items-center gap-1 rounded-lg bg-zinc-900 border border-zinc-800 p-0.5 text-[11px]">
                  <span className="px-2 text-zinc-500">Pos:</span>
                  {(['middle', 'lower', 'bottom'] as const).map((pos) => (
                    <button
                      key={pos}
                      type="button"
                      onClick={() => onChange({ ...value, caption_position: pos })}
                      className={`px-2 py-1 rounded-md capitalize font-medium ${
                        value.caption_position === pos
                          ? 'bg-amber-400 text-zinc-950 font-bold'
                          : 'text-zinc-300 hover:text-white'
                      }`}
                    >
                      {pos}
                    </button>
                  ))}
                </div>

                <label className="inline-flex items-center gap-1.5 text-xs text-zinc-300 cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={value.caption_glow}
                    onChange={(e) => onChange({ ...value, caption_glow: e.target.checked })}
                    className="rounded border-zinc-700 bg-zinc-950 accent-amber-400"
                  />
                  Glow
                </label>

                <label className="inline-flex items-center gap-1.5 text-xs text-zinc-300 cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={value.caption_emoji}
                    onChange={(e) => onChange({ ...value, caption_emoji: e.target.checked })}
                    className="rounded border-zinc-700 bg-zinc-950 accent-amber-400"
                  />
                  AI emojis
                </label>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-12 gap-2 items-center">
                <select
                  value={value.headline_style}
                  onChange={(e) =>
                    onChange({
                      ...value,
                      headline_style: e.target.value as CaptionStudioOptions['headline_style'],
                    })
                  }
                  className="sm:col-span-4 px-2.5 py-1.5 rounded-lg bg-zinc-900 border border-zinc-800 text-xs text-zinc-200"
                  title="Top Headline Style"
                >
                  <option value="none">Headline: None</option>
                  <option value="native">Headline: Native</option>
                  <option value="bold_bar">Headline: Bold Bar</option>
                </select>
                <input
                  type="text"
                  value={value.headline_text}
                  onChange={(e) => onChange({ ...value, headline_text: e.target.value })}
                  placeholder="Optional top headline override..."
                  disabled={value.headline_style === 'none'}
                  className="sm:col-span-5 px-2.5 py-1.5 rounded-lg bg-zinc-900 border border-zinc-800 text-xs text-zinc-100 placeholder:text-zinc-500 disabled:opacity-45"
                />
                <div className="sm:col-span-3 flex items-center gap-1.5 justify-end">
                  {HEADLINE_COLORS.map((c) => (
                    <button
                      key={c}
                      type="button"
                      disabled={value.headline_style === 'none'}
                      onClick={() => onChange({ ...value, headline_color: c })}
                      className={`h-5 w-5 rounded-full border-2 transition-transform disabled:opacity-40 ${
                        value.headline_color === c ? 'border-white scale-110' : 'border-zinc-700'
                      }`}
                      style={{ backgroundColor: c }}
                      title={`Headline color ${c}`}
                    />
                  ))}
                </div>
              </div>
            </>
          ) : (
            <div className="space-y-3">
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
                {FRAMING_CARDS.map((card) => {
                  const selected = framing === card.id
                  return (
                    <button
                      key={card.id}
                      type="button"
                      onClick={() => onChangeFraming(card.id)}
                      className={`p-2.5 rounded-lg border text-left transition-colors ${
                        selected
                          ? 'bg-amber-400/15 border-amber-400 text-amber-100'
                          : 'bg-zinc-900/70 border-zinc-800 text-zinc-300 hover:border-zinc-700'
                      }`}
                    >
                      <div className="text-xs font-bold">{card.label}</div>
                      <div className="text-[10px] text-zinc-400 mt-0.5">{card.desc}</div>
                    </button>
                  )
                })}
              </div>

              {framing === 'split_gameplay' && gameplayAssetsCount === 0 && (
                <div className="flex items-start gap-2 rounded-lg bg-amber-500/10 border border-amber-500/30 px-3 py-2 text-[11px] text-amber-200">
                  <AlertTriangle className="h-4 w-4 text-amber-400 shrink-0 mt-0.5" />
                  <span>
                    No gameplay clips found in <code className="text-amber-300">storage/assets/gameplay/</code> yet.
                    Renders will fall back to Blurred backdrop until you add .mp4/.mov clips.
                  </span>
                </div>
              )}
            </div>
          )}
        </div>

        {/* Right: Live 9:16 Framing + Captions + Headline Preview */}
        <div className="lg:col-span-4 flex flex-col items-center gap-1.5">
          <div className="relative w-36 aspect-[9/16] rounded-xl bg-black border border-zinc-700 overflow-hidden shadow-lg flex flex-col items-center justify-center select-none">
            {/* Framing layer */}
            {previewUrl ? (
              framing === 'blurred_backdrop' ? (
                <>
                  <video
                    src={previewUrl}
                    autoPlay
                    loop
                    muted
                    playsInline
                    className="absolute inset-0 w-full h-full object-cover blur-md scale-110 opacity-70"
                  />
                  <video
                    src={previewUrl}
                    autoPlay
                    loop
                    muted
                    playsInline
                    className="relative z-10 w-full aspect-video object-contain"
                  />
                </>
              ) : framing === 'letterbox' ? (
                <video
                  src={previewUrl}
                  autoPlay
                  loop
                  muted
                  playsInline
                  className="w-full aspect-video object-contain bg-black"
                />
              ) : framing === 'split_gameplay' ? (
                <div className="w-full h-full flex flex-col">
                  <video
                    src={previewUrl}
                    autoPlay
                    loop
                    muted
                    playsInline
                    className="w-full h-1/2 object-cover"
                  />
                  <div className="w-full h-1/2 bg-gradient-to-br from-emerald-950 via-zinc-900 to-cyan-950 flex items-center justify-center text-[9px] text-zinc-400 border-t border-white/30">
                    Gameplay Loop
                  </div>
                </div>
              ) : (
                <video
                  src={previewUrl}
                  autoPlay
                  loop
                  muted
                  playsInline
                  className="w-full h-full object-cover"
                />
              )
            ) : framing === 'split_gameplay' ? (
              <div className="w-full h-full flex flex-col">
                <div className="w-full h-1/2 bg-gradient-to-b from-zinc-800 to-zinc-900 flex items-center justify-center text-[9px] text-zinc-500">
                  Speaker
                </div>
                <div className="w-full h-1/2 bg-gradient-to-br from-emerald-950 via-zinc-900 to-cyan-950 flex items-center justify-center text-[9px] text-zinc-400 border-t border-white/25">
                  Gameplay
                </div>
              </div>
            ) : framing === 'letterbox' ? (
              <div className="w-full h-full bg-black flex items-center justify-center">
                <div className="w-full aspect-video bg-zinc-800/80 border-y border-zinc-700" />
              </div>
            ) : (
              <div className="w-full h-full bg-gradient-to-b from-zinc-800 via-zinc-900 to-black" />
            )}

            <div className="absolute top-1.5 inset-x-0 text-center text-[8px] font-mono text-zinc-400 uppercase tracking-wider z-20">
              {FRAMING_CARDS.find((f) => f.id === framing)?.label}
            </div>

            {value.headline_style !== 'none' && (
              <div className="absolute top-6 inset-x-2 flex justify-center z-20">
                <span
                  className="px-2 py-0.5 rounded text-[9px] font-black text-center leading-tight line-clamp-2"
                  style={
                    value.headline_style === 'bold_bar'
                      ? { backgroundColor: value.headline_color, color: '#09090B' }
                      : {
                          color: value.headline_color,
                          textShadow: '0 1px 3px rgba(0,0,0,0.95)',
                        }
                  }
                >
                  {value.headline_text.trim() || 'VIRAL HOOK HEADLINE'}
                </span>
              </div>
            )}

            <div className={`absolute inset-x-2 flex flex-wrap justify-center gap-1 transition-all z-20 ${posClass}`}>
              <div
                className="flex flex-wrap justify-center gap-1 px-1.5 py-0.5 rounded"
                style={{
                  backgroundColor:
                    activePreset?.border_style === 3 && activePreset.bg_color !== 'transparent'
                      ? activePreset.bg_color
                      : 'transparent',
                  filter:
                    value.caption_glow || activePreset?.glow_default
                      ? `drop-shadow(0 0 6px ${activePreset?.active_color || '#FFD94A'})`
                      : undefined,
                }}
              >
                {previewWords.map((w, idx) => {
                  const isAct = idx === 2
                  const palette = activePreset?.word_rainbow?.length
                    ? activePreset.word_rainbow
                    : activePreset?.color_cycle?.length
                      ? activePreset.color_cycle
                      : null
                  const wordColor = isAct
                    ? palette
                      ? palette[idx % palette.length]
                      : activePreset?.active_color || '#FFD94A'
                    : activePreset?.primary_color || '#FFFFFF'
                  return (
                    <span
                      key={w}
                      className={`text-[11px] font-black leading-tight ${
                        activePreset?.uppercase ? 'uppercase' : ''
                      } ${isAct ? 'scale-110' : ''}`}
                      style={{
                        color: wordColor,
                        textShadow:
                          activePreset?.border_style === 3
                            ? undefined
                            : `0 1px 2px ${activePreset?.outline_color || '#000'}, 0 0 3px ${
                                activePreset?.outline_color || '#000'
                              }`,
                      }}
                    >
                      {w}
                    </span>
                  )
                })}
              </div>
            </div>
          </div>
          {previewState === 'preparing' && (
            <span className="text-[10px] text-zinc-500">Preparing 360p preview...</span>
          )}
        </div>
      </div>
    </div>
  )
}
