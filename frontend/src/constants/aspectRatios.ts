export type AspectRatioId = '9:16' | '4:5' | '1:1' | '16:9'

export interface AspectRatioPreset {
  id: AspectRatioId
  label: string
  resolution: string
  platforms: string[]
  aspectClass: string
  boxStyle: { width: number; height: number }
}

export const ASPECT_RATIO_PRESETS: AspectRatioPreset[] = [
  {
    id: '9:16',
    label: '9:16 Vertical',
    resolution: '1080×1920',
    platforms: ['YouTube Shorts', 'TikTok', 'Reels', 'Snapchat'],
    aspectClass: 'aspect-[9/16]',
    boxStyle: { width: 14, height: 24 },
  },
  {
    id: '4:5',
    label: '4:5 Portrait',
    resolution: '1080×1350',
    platforms: ['Instagram Feed', 'Facebook Feed', 'LinkedIn'],
    aspectClass: 'aspect-[4/5]',
    boxStyle: { width: 18, height: 22 },
  },
  {
    id: '1:1',
    label: '1:1 Square',
    resolution: '1080×1080',
    platforms: ['X (Twitter)', 'Instagram', 'Facebook', 'LinkedIn'],
    aspectClass: 'aspect-square',
    boxStyle: { width: 20, height: 20 },
  },
  {
    id: '16:9',
    label: '16:9 Landscape',
    resolution: '1920×1080',
    platforms: ['YouTube', 'X (Twitter)', 'Highlights'],
    aspectClass: 'aspect-video',
    boxStyle: { width: 26, height: 15 },
  },
]

export function getAspectPreset(id?: string | null): AspectRatioPreset {
  return ASPECT_RATIO_PRESETS.find((p) => p.id === id) ?? ASPECT_RATIO_PRESETS[0]
}
