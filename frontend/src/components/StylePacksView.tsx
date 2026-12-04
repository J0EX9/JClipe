import { useState } from 'react'
import { ImagePlus, Loader2, Palette, Sparkles } from 'lucide-react'
import { extractStylePack, type StylePack } from '../api/client'

interface StylePacksViewProps {
  stylePacks: StylePack[]
  onRefresh: () => void
}

export function StylePacksView({ stylePacks, onRefresh }: StylePacksViewProps) {
  const [name, setName] = useState('')
  const [image, setImage] = useState<File | null>(null)
  const [extracting, setExtracting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function handleExtract(e: React.FormEvent) {
    e.preventDefault()
    if (!image) {
      setError('Select an inspiration image first.')
      return
    }
    setError(null)
    setExtracting(true)
    try {
      const fd = new FormData()
      fd.append('name', name.trim() || 'Extracted Style')
      fd.append('image', image)
      await extractStylePack(fd)
      setName('')
      setImage(null)
      onRefresh()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Extraction failed')
    } finally {
      setExtracting(false)
    }
  }

  return (
    <div className="space-y-6">
      <form
        onSubmit={handleExtract}
        className="p-6 rounded-2xl bg-zinc-900/70 border border-zinc-800 space-y-4"
      >
        <div>
          <h2 className="text-base font-semibold flex items-center gap-2">
            <ImagePlus className="h-4 w-4 text-amber-400" />
            Image-to-Style Extractor (AI Vision)
          </h2>
          <p className="text-xs text-zinc-400 mt-0.5">
            Upload any creator screenshot or design reference. AIRouter Vision extracts a reusable color palette, caption preset, and graphics theme.
          </p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <input
            type="text"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Style Pack Name (e.g. Hormozi Neon)"
            className="px-3 py-2 rounded-lg bg-zinc-950 border border-zinc-800 text-sm focus:outline-none focus:border-amber-400"
          />
          <input
            type="file"
            accept="image/*"
            onChange={(e) => setImage(e.target.files?.[0] ?? null)}
            className="text-xs text-zinc-300 file:mr-3 file:py-1.5 file:px-3 file:rounded-lg file:border-0 file:bg-zinc-800 file:text-zinc-200 hover:file:bg-zinc-700"
          />
        </div>

        {error && <div className="text-xs text-rose-400">{error}</div>}

        <div className="flex justify-end">
          <button
            type="submit"
            disabled={extracting}
            className="px-4 py-2 rounded-lg bg-amber-400 text-zinc-950 font-semibold text-sm hover:bg-amber-300 disabled:opacity-50 inline-flex items-center gap-2"
          >
            {extracting ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
            {extracting ? 'Extracting Style...' : 'Extract Style Pack'}
          </button>
        </div>
      </form>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {stylePacks.length === 0 ? (
          <div className="col-span-full p-8 rounded-2xl border border-dashed border-zinc-800 text-center text-sm text-zinc-500">
            No Style Packs saved yet. Upload an inspiration image above to create your first pack.
          </div>
        ) : (
          stylePacks.map((pack) => (
            <div key={pack.id} className="p-5 rounded-2xl bg-zinc-900/70 border border-zinc-800 space-y-3">
              <div className="flex items-center justify-between">
                <div className="font-semibold text-sm flex items-center gap-2">
                  <Palette className="h-4 w-4 text-amber-400" />
                  {pack.name}
                </div>
                <span className="px-2 py-0.5 rounded text-[11px] bg-zinc-800 text-zinc-300">
                  {pack.caption_preset}
                </span>
              </div>
              <div className="flex items-center gap-2">
                {Object.entries(pack.palette_json || {}).map(([k, hex]) => (
                  <div key={k} className="flex items-center gap-1 text-[10px] text-zinc-400">
                    <span
                      className="h-4 w-4 rounded border border-zinc-700 inline-block"
                      style={{ backgroundColor: String(hex) }}
                    />
                    {k}
                  </div>
                ))}
              </div>
              <div className="text-xs text-zinc-400">
                Grade: <span className="text-zinc-200">{pack.color_grade}</span> · Theme:{' '}
                <span className="text-zinc-200">{pack.graphics_theme}</span>
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  )
}
