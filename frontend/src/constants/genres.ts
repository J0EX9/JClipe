export type GenreId = 'podcast' | 'gaming' | 'talking_head' | 'reaction' | 'vlog'

export interface GenrePreset {
  id: GenreId
  label: string
  shortLabel: string
  description: string
}

export const GENRE_PRESETS: GenrePreset[] = [
  {
    id: 'podcast',
    label: 'Podcast / Interview',
    shortLabel: 'Podcast',
    description: 'Debates, stories & punchy takeaways (25–65s)',
  },
  {
    id: 'gaming',
    label: 'Gaming / Stream',
    shortLabel: 'Gaming',
    description: 'Clutches, fails, facecam split & hype (15–40s)',
  },
  {
    id: 'talking_head',
    label: 'Talking Head / Educational',
    shortLabel: 'Educational',
    description: 'Hooks, stats, frameworks & steps (20–55s)',
  },
  {
    id: 'reaction',
    label: 'Reaction / Commentary',
    shortLabel: 'Reaction',
    description: 'Sharp takes, shock & comedic timing (15–45s)',
  },
  {
    id: 'vlog',
    label: 'Vlog / General',
    shortLabel: 'Vlog',
    description: 'Storytelling beats & transitions (18–50s)',
  },
]

export function getGenreLabel(id?: string | null): string {
  return GENRE_PRESETS.find((g) => g.id === id)?.shortLabel ?? 'Podcast'
}
