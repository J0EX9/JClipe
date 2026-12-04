import { useState } from 'react'
import { Check, Copy, Download, Loader2, Package, Sparkles, X } from 'lucide-react'
import { generatePublishPack, updatePublishPack, type Clip } from '../api/client'

interface PublishPackModalProps {
  clip: Clip
  onClose: () => void
  onRefresh: () => void
}

export function PublishPackModal({ clip, onClose, onRefresh }: PublishPackModalProps) {
  const existing = (clip.timeline_json as any)?.publish_pack ?? null
  const [pack, setPack] = useState<any>(existing)
  const [loading, setLoading] = useState(false)
  const [copied, setCopied] = useState<string | null>(null)

  async function handleGenerate() {
    setLoading(true)
    try {
      const res = await generatePublishPack(clip.id)
      setPack(res.publish_pack)
      onRefresh()
    } finally {
      setLoading(false)
    }
  }

  async function handleSave(nextPack = pack) {
    if (!nextPack) return
    await updatePublishPack(clip.id, nextPack)
    onRefresh()
  }

  function copyPlatform(platform: 'tiktok' | 'youtube_shorts' | 'instagram_reels') {
    if (!pack) return
    const p = pack[platform] || {}
    const tags = (p.hashtags || []).join(' ')
    const text = [p.title, p.description || p.caption, tags].filter(Boolean).join('\n\n')
    navigator.clipboard.writeText(text)
    setCopied(platform)
    setTimeout(() => setCopied(null), 2000)
  }

  const thumbs: string[] = pack?.thumbnails || []
  const selectedIdx: number = pack?.selected_thumbnail_index ?? 0

  return (
    <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="w-full max-w-3xl max-h-[90vh] overflow-y-auto rounded-2xl bg-zinc-900 border border-zinc-800 p-6 space-y-5">
        <div className="flex items-center justify-between">
          <div>
            <h3 className="text-base font-bold flex items-center gap-2">
              <Package className="h-4 w-4 text-amber-400" /> Publish Pack · Clip #{clip.id}
            </h3>
            <p className="text-xs text-zinc-400">{clip.headline || clip.title}</p>
          </div>
          <button type="button" onClick={onClose} className="p-1.5 rounded-lg bg-zinc-800 hover:bg-zinc-700">
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={handleGenerate}
            disabled={loading}
            className="px-3.5 py-2 rounded-lg bg-amber-400 text-zinc-950 font-bold text-xs hover:bg-amber-300 inline-flex items-center gap-1.5 disabled:opacity-50"
          >
            {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
            {pack ? 'Regenerate AI Copy & Thumbnails' : 'Generate Publish Pack'}
          </button>
          {pack && (
            <a
              href={`/api/clips/${clip.id}/publish-pack.zip`}
              download
              className="px-3.5 py-2 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/40 text-emerald-300 text-xs font-semibold inline-flex items-center gap-1.5"
            >
              <Download className="h-3.5 w-3.5" /> Download Publish Pack (.zip)
            </a>
          )}
        </div>

        {pack && (
          <div className="space-y-5">
            {thumbs.length > 0 && (
              <div className="space-y-2">
                <div className="text-xs font-semibold text-zinc-300">Cover Thumbnail (Click to select for .zip)</div>
                <div className="grid grid-cols-3 gap-3">
                  {thumbs.map((url, idx) => (
                    <button
                      key={url}
                      type="button"
                      onClick={async () => {
                        const next = { ...pack, selected_thumbnail_index: idx }
                        setPack(next)
                        await handleSave(next)
                      }}
                      className={`rounded-xl overflow-hidden border-2 transition-all ${
                        selectedIdx === idx ? 'border-amber-400 scale-[1.02]' : 'border-zinc-800 opacity-75 hover:opacity-100'
                      }`}
                    >
                      <img src={url} alt={`Cover ${idx + 1}`} className="w-full h-36 object-cover" />
                    </button>
                  ))}
                </div>
              </div>
            )}

            {(
              [
                ['youtube_shorts', 'YouTube Shorts', 'description'],
                ['tiktok', 'TikTok', 'caption'],
                ['instagram_reels', 'Instagram Reels', 'caption'],
              ] as const
            ).map(([key, label, bodyField]) => {
              const item = pack[key] || {}
              return (
                <div key={key} className="p-4 rounded-xl bg-zinc-950 border border-zinc-800 space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold text-amber-300">{label}</span>
                    <button
                      type="button"
                      onClick={() => copyPlatform(key)}
                      className="px-2.5 py-1 rounded bg-zinc-800 hover:bg-zinc-700 text-[11px] inline-flex items-center gap-1"
                    >
                      {copied === key ? <Check className="h-3 w-3 text-emerald-400" /> : <Copy className="h-3 w-3" />}
                      {copied === key ? 'Copied!' : `Copy for ${label}`}
                    </button>
                  </div>
                  <input
                    type="text"
                    value={item.title || ''}
                    onChange={(e) => setPack({ ...pack, [key]: { ...item, title: e.target.value } })}
                    placeholder="Title"
                    className="w-full px-2.5 py-1.5 rounded bg-zinc-900 border border-zinc-800 text-xs"
                  />
                  <textarea
                    rows={2}
                    value={item[bodyField] || ''}
                    onChange={(e) => setPack({ ...pack, [key]: { ...item, [bodyField]: e.target.value } })}
                    placeholder="Caption / Description"
                    className="w-full px-2.5 py-1.5 rounded bg-zinc-900 border border-zinc-800 text-xs"
                  />
                  <input
                    type="text"
                    value={(item.hashtags || []).join(' ')}
                    onChange={(e) =>
                      setPack({ ...pack, [key]: { ...item, hashtags: e.target.value.split(/\s+/).filter(Boolean) } })
                    }
                    placeholder="#hashtags"
                    className="w-full px-2.5 py-1.5 rounded bg-zinc-900 border border-zinc-800 text-xs text-cyan-300"
                  />
                </div>
              )
            })}

            <div className="flex justify-end">
              <button
                type="button"
                onClick={() => handleSave(pack)}
                className="px-4 py-2 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-xs font-semibold"
              >
                Save Edits
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
