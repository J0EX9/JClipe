import type { AspectRatioId } from '../constants/aspectRatios'
import type { GenreId } from '../constants/genres'

export interface HealthStatus {
  status: string
  database: boolean
  ffmpeg: boolean
  gemini_configured: boolean
  models: {
    flash: string
    pro: string
  }
  transcription_provider: string
  providers?: {
    deepgram: boolean
    whisper_cpp: boolean
    groq: boolean
    faster_whisper: boolean
  }
  gameplay_assets_count?: number
}

export interface Project {
  id: number
  title: string
  source_type: string
  source_url: string | null
  file_path: string | null
  youtube_id?: string | null
  has_local_video?: boolean
  duration_seconds: number
  language: string
  aspect_ratio: AspectRatioId
  content_type: GenreId
  status: string
  campaign_id: number | null
  created_at: string
}

export interface CaptionWord {
  word: string
  start: number
  end: number
}

export interface MotionGraphicItem {
  id: string
  template: string
  start: number
  end: number
  title: string
  value: string
  subtitle: string
  items: string[]
}

export interface EmojiCue {
  id: string
  word_index: number
  word: string
  emoji: string
  codepoint: string
  start: number
  end: number
}

export interface ZoomKeyframe {
  id: string
  time: number
  duration: number
  scale: number
}

export interface CaptionToggles {
  bold?: boolean
  italic?: boolean
  highlight?: boolean
  dim_previous?: boolean
  rainbow?: boolean
  word_glow?: boolean
}

export interface HeadlineConfig {
  show_headline?: boolean
  duration_mode?: 'hook' | 'full' | 'hidden'
  hook_duration?: number
  position?: 'auto' | 'top' | 'above_captions'
  y_offset_pct?: number
  manual_offset?: boolean
  font_size?: number
  style?: 'pill' | 'keyword-boxed'
  highlights?: Record<string, 'cyan' | 'yellow' | 'green' | 'red'>
}

export interface RetentionConfig {
  retention_video_path?: string
  retention_start_offset?: number
  split_ratio?: '50/50' | '55/45' | '60/40'
  divider_style?: 'none' | 'thin_line' | 'soft_gradient'
}

export interface RetentionVideoItem {
  id: string
  name: string
  category: string
  rel_path: string
  url: string
  duration: number
  width: number
  height: number
}

export interface TimelineData {
  captions?: CaptionWord[]
  caption_preset?: string
  caption_toggles?: CaptionToggles
  max_words_per_line?: number
  neon_palette?: 'classic' | 'cyber' | 'fire'
  headline_config?: HeadlineConfig
  retention?: RetentionConfig
  palette?: Record<string, string>
  motion_graphics?: MotionGraphicItem[]
  emojis?: EmojiCue[]
  emojis_enabled?: boolean
  zoom_keyframes?: ZoomKeyframe[]
  music?: { filename: string; volume: number; ducking: boolean } | null
  sfx?: { id: string; filename: string; time: number; volume: number }[]
}

export interface Clip {
  id: number
  project_id: number
  style_pack_id: number | null
  title: string
  headline: string
  headline_passed_gate: boolean
  start_time: number
  end_time: number
  aspect_ratio: AspectRatioId
  layout_mode: string
  facecam_corner: string
  hook_score: number
  retention_score: number
  story_score: number
  shareability_score: number
  virality_score: number
  editorial_rationale: string | null
  timeline_json?: TimelineData | null
  triage_status: string
  tracked_views: number
  render_path: string | null
  created_at: string
}

export interface StylePack {
  id: number
  name: string
  caption_preset: string
  caption_toggles_json: CaptionToggles
  palette_json: Record<string, string>
  color_grade: string
  graphics_theme: string
  is_shared: boolean
  created_at: string
}

export interface FinishingPresets {
  caption_presets: { id: string; name: string; primary: string; secondary: string; bg: string }[]
  motion_graphic_templates: { id: string; name: string; description: string }[]
  audio_assets: { music: { name: string; path: string }[]; sfx: { name: string; path: string }[] }
}

export interface Job {
  id: number
  job_type: string
  status: string
  progress: number
  current_stage?: string
  stage_detail?: string | null
  project_id: number | null
  clip_id: number | null
  error_message: string | null
  source_minutes: number
  processing_seconds: number
  created_at: string
}

export interface JobLogEntry {
  seq: number
  ts: string
  level: string
  stage: string
  message: string
}

export async function fetchHealth(): Promise<HealthStatus> {
  const res = await fetch('/api/health')
  if (!res.ok) throw new Error(`Health check failed: ${res.status}`)
  return res.json()
}

export async function listProjects(): Promise<Project[]> {
  const res = await fetch('/api/projects')
  if (!res.ok) throw new Error('Failed to load projects')
  return res.json()
}

export async function deleteProject(projectId: number): Promise<{ status: string; project_id: number }> {
  const res = await fetch(`/api/projects/${projectId}`, { method: 'DELETE' })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to delete project' }))
    throw new Error(err.detail || 'Failed to delete project')
  }
  return res.json()
}

export async function ingestProject(formData: FormData): Promise<{ project: Project; job: Job }> {
  const res = await fetch('/api/projects/ingest', {
    method: 'POST',
    body: formData,
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Ingestion failed' }))
    throw new Error(err.detail || 'Ingestion failed')
  }
  return res.json()
}

export async function retranscribeProject(
  projectId: number,
  language?: string,
  proofread = true,
  transcriptionProvider = 'auto'
): Promise<{ project: Project; job: Job }> {
  const fd = new FormData()
  if (language) fd.append('language', language)
  fd.append('proofread', String(proofread))
  fd.append('transcription_provider', transcriptionProvider)
  const res = await fetch(`/api/projects/${projectId}/retranscribe`, {
    method: 'POST',
    body: fd,
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Re-transcribe failed' }))
    throw new Error(err.detail || 'Re-transcribe failed')
  }
  return res.json()
}

export async function listClips(projectId?: number): Promise<Clip[]> {
  const url = projectId ? `/api/clips?project_id=${projectId}` : '/api/clips'
  const res = await fetch(url)
  if (!res.ok) throw new Error('Failed to load clips')
  return res.json()
}

export interface CaptionRecommendation {
  preset_id: string
  preset_name: string
  primary_color: string
  fit_score: number
  trend_tier: string
  why_it_fits: string
  breakdown: {
    pacing_pts: number
    genre_pts: number
    aspect_pts: number
    language_pts: number
    speaking_pace_wps: number
  }
  historical: {
    sample_size: number
    has_sufficient_data: boolean
    avg_views: number | null
    avg_virality: number | null
    label: string
  }
}

export interface CaptionRecommendationsResponse {
  clip_id: number
  genre: string
  genre_label: string
  speaking_pace_wps: number
  top_recommendations: CaptionRecommendation[]
}

export async function updateClip(
  clipId: number,
  patch: Partial<
    Pick<
      Clip,
      | 'title'
      | 'headline'
      | 'triage_status'
      | 'start_time'
      | 'end_time'
      | 'aspect_ratio'
      | 'layout_mode'
      | 'facecam_corner'
      | 'timeline_json'
      | 'style_pack_id'
    >
  >
): Promise<Clip> {
  const res = await fetch(`/api/clips/${clipId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(patch),
  })
  if (!res.ok) throw new Error('Failed to update clip')
  return res.json()
}

export interface CaptionStylePreset {
  id: string
  name: string
  description: string
  font_family: string
  font_size: number
  primary_color: string
  active_color: string
  outline_color: string
  outline_width: number
  shadow_depth: number
  border_style: number
  bg_color: string
  animation: string
  word_rainbow: string[]
  color_cycle: string[]
  karaoke: boolean
  uppercase: boolean
  letter_spacing: number
  glow_default: boolean
  rtl_font: string
  rtl_em_ratio: number
}

export type FramingMode =
  | 'smart_framing'
  | 'face_track'
  | 'blurred_backdrop'
  | 'letterbox'
  | 'variety_pack'
  | 'split_gameplay'

export interface CaptionStudioOptions {
  caption_style: string
  caption_position: 'middle' | 'lower' | 'bottom'
  caption_glow: boolean
  caption_emoji: boolean
  headline_text: string
  headline_style: 'none' | 'native' | 'bold_bar'
  headline_color: string
  framing?: FramingMode
}

export async function fetchCaptionStyles(): Promise<{ default: string; styles: CaptionStylePreset[] }> {
  const res = await fetch('/api/caption-styles')
  if (!res.ok) throw new Error('Failed to load caption styles')
  return res.json()
}

export async function exportClip(
  clipId: number,
  aspectRatio?: AspectRatioId,
  captionOptions?: Partial<CaptionStudioOptions>
): Promise<Job> {
  const params = new URLSearchParams()
  if (aspectRatio) params.set('aspect_ratio', aspectRatio)
  if (captionOptions) {
    if (captionOptions.caption_style) params.set('caption_style', captionOptions.caption_style)
    if (captionOptions.caption_position) params.set('caption_position', captionOptions.caption_position)
    if (captionOptions.caption_glow !== undefined) params.set('caption_glow', String(captionOptions.caption_glow))
    if (captionOptions.caption_emoji !== undefined) params.set('caption_emoji', String(captionOptions.caption_emoji))
    if (captionOptions.headline_text !== undefined) params.set('headline_text', captionOptions.headline_text)
    if (captionOptions.headline_style) params.set('headline_style', captionOptions.headline_style)
    if (captionOptions.headline_color) params.set('headline_color', captionOptions.headline_color)
    if (captionOptions.framing) params.set('framing', captionOptions.framing)
  }
  const qs = params.toString() ? `?${params.toString()}` : ''
  const res = await fetch(`/api/clips/${clipId}/export${qs}`, { method: 'POST' })
  if (!res.ok) throw new Error('Failed to queue clip export')
  return res.json()
}

export async function renderClipsBatch(clipIds: number[]): Promise<Job[]> {
  const res = await fetch('/api/clips/render-batch', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ clip_ids: clipIds }),
  })
  if (!res.ok) throw new Error('Failed to queue batch render')
  return res.json()
}

export async function listJobs(): Promise<Job[]> {
  const res = await fetch('/api/jobs')
  if (!res.ok) throw new Error('Failed to load jobs')
  return res.json()
}

export async function retryJob(jobId: number): Promise<Job> {
  const res = await fetch(`/api/jobs/${jobId}/retry`, { method: 'POST' })
  if (!res.ok) throw new Error('Failed to retry job')
  return res.json()
}

export async function fetchFinishingPresets(): Promise<FinishingPresets> {
  const res = await fetch('/api/finishing/presets')
  if (!res.ok) throw new Error('Failed to load finishing presets')
  return res.json()
}

export async function autoFinishClip(clipId: number): Promise<Clip> {
  const res = await fetch(`/api/clips/${clipId}/auto-finish`, { method: 'POST' })
  if (!res.ok) throw new Error('Failed to auto-finish clip')
  return res.json()
}

export async function listStylePacks(): Promise<StylePack[]> {
  const res = await fetch('/api/style-packs')
  if (!res.ok) throw new Error('Failed to load style packs')
  return res.json()
}

export async function extractStylePack(formData: FormData): Promise<StylePack> {
  const res = await fetch('/api/style-packs/extract', { method: 'POST', body: formData })
  if (!res.ok) throw new Error('Failed to extract style pack')
  return res.json()
}

export async function applyStylePack(clipId: number, stylePackId: number): Promise<Clip> {
  const res = await fetch(`/api/clips/${clipId}/apply-style/${stylePackId}`, { method: 'POST' })
  if (!res.ok) throw new Error('Failed to apply style pack')
  return res.json()
}

export async function tagClipHeadline(clipId: number): Promise<{ highlights: Record<string, 'cyan' | 'yellow' | 'green' | 'red'>; clip: Clip }> {
  const res = await fetch(`/api/clips/${clipId}/tag-headline`, { method: 'POST' })
  if (!res.ok) throw new Error('Failed to tag headline keywords')
  return res.json()
}

export async function fetchCaptionRecommendations(clipId: number): Promise<CaptionRecommendationsResponse> {
  const res = await fetch(`/api/clips/${clipId}/caption-recommendations`)
  if (!res.ok) throw new Error('Failed to load caption recommendations')
  return res.json()
}

export async function listRetentionVideos(): Promise<{ categories: string[]; videos: RetentionVideoItem[] }> {
  const res = await fetch('/api/retention/videos')
  if (!res.ok) throw new Error('Failed to load retention videos')
  return res.json()
}

export async function uploadRetentionVideo(file: File, category = 'custom'): Promise<RetentionVideoItem> {
  const fd = new FormData()
  fd.append('category', category)
  fd.append('file', file)
  const res = await fetch('/api/retention/upload', { method: 'POST', body: fd })
  if (!res.ok) throw new Error('Failed to upload retention video')
  return res.json()
}

export async function downloadRetentionVideo(url: string, category = 'custom'): Promise<RetentionVideoItem> {
  const res = await fetch('/api/retention/download', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ url, category }),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Download failed' }))
    throw new Error(err.detail || 'Download failed')
  }
  return res.json()
}

export async function shuffleClipRetention(clipId: number): Promise<Clip> {
  const res = await fetch(`/api/clips/${clipId}/shuffle-retention`, { method: 'POST' })
  if (!res.ok) throw new Error('Failed to shuffle retention segment')
  return res.json()
}

// --- Phase 4 Business OS ---

export interface CampaignFull {
  id: number
  name: string
  client_or_source: string
  brand_guidelines: string | null
  target_platforms: string[]
  rate_type: string
  rate_amount: number
  total_budget: number
  payout_rules: string | null
  default_content_type: string
  default_aspect_ratio: string
  default_split_retention: boolean
  tracked_views: number
  calculated_earnings: number
  effective_rpm: number
  clip_count: number
  status: string
}

export interface ConnectedAccount {
  id: number
  platform: string
  handle: string
  channel_url: string
  display_name: string
  auth_mode: string
  last_synced_at: string | null
  status: string
}

export interface ClipPublication {
  id: number
  clip_id: number
  account_id: number | null
  platform: string
  published_url: string
  views: number
  likes: number
  comments: number
  shares: number
  last_synced_at: string | null
}

export interface WatchlistItem {
  id: number
  channel_name: string
  channel_id: string
  rss_url: string
  source_type: string
  content_type: string
  aspect_ratio: string
  split_retention: boolean
  enabled: boolean
  last_video_id: string | null
  last_checked_at: string | null
}

export interface SettingsStatus {
  gemini_keys_count: number
  gemini_flash_model: string
  gemini_pro_model: string
  openrouter_configured: boolean
  openrouter_model: string
  groq_configured: boolean
  whisper_model: string
  youtube_api_configured: boolean
  tiktok_api_configured: boolean
  youtube_cookies_present: boolean
  tiktok_cookies_present: boolean
  metrics_sync_interval_hours: number
  max_concurrent_jobs: number
  storage_used_mb: number
  connected_accounts_count: number
}

export async function listCampaignsFull(): Promise<CampaignFull[]> {
  const res = await fetch('/api/campaigns/full')
  if (!res.ok) throw new Error('Failed to load campaigns')
  return res.json()
}

export async function createCampaignFull(fd: FormData): Promise<CampaignFull> {
  const res = await fetch('/api/campaigns/create', { method: 'POST', body: fd })
  if (!res.ok) throw new Error('Failed to create campaign')
  return res.json()
}

export async function listAccounts(): Promise<ConnectedAccount[]> {
  const res = await fetch('/api/accounts')
  if (!res.ok) throw new Error('Failed to load accounts')
  return res.json()
}

export async function createAccount(payload: {
  platform: string
  handle: string
  channel_url: string
  display_name?: string
}): Promise<ConnectedAccount> {
  const res = await fetch('/api/accounts', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  if (!res.ok) throw new Error('Failed to add account')
  return res.json()
}

export async function deleteAccount(id: number): Promise<void> {
  await fetch(`/api/accounts/${id}`, { method: 'DELETE' })
}

export async function scanAccounts(): Promise<{ suggestions: any[] }> {
  const res = await fetch('/api/accounts/scan', { method: 'POST' })
  if (!res.ok) throw new Error('Account scan failed')
  return res.json()
}

export async function listPublications(): Promise<ClipPublication[]> {
  const res = await fetch('/api/publications')
  if (!res.ok) throw new Error('Failed to load publications')
  return res.json()
}

export async function createPublication(payload: {
  clip_id: number
  platform: string
  published_url: string
  account_id?: number | null
}): Promise<ClipPublication> {
  const res = await fetch('/api/publications', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  if (!res.ok) throw new Error('Failed to link publication')
  return res.json()
}

export async function syncAllViews(): Promise<{ synced: number; errors: string[] }> {
  const res = await fetch('/api/publications/sync', { method: 'POST' })
  if (!res.ok) throw new Error('Sync failed')
  return res.json()
}

export async function getLedgerSummary(): Promise<any> {
  const res = await fetch('/api/ledger/summary')
  if (!res.ok) throw new Error('Failed to load ledger summary')
  return res.json()
}

export async function createPayout(payload: {
  campaign_id: number
  amount: number
  status: string
  period_month: string
  notes?: string
}): Promise<any> {
  const res = await fetch('/api/payouts', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  if (!res.ok) throw new Error('Failed to create payout')
  return res.json()
}

export async function updatePayoutStatus(id: number, status: string): Promise<void> {
  await fetch(`/api/payouts/${id}?status=${encodeURIComponent(status)}`, { method: 'PATCH' })
}

export async function getCadenceHeatmap(): Promise<{ date: string; count: number }[]> {
  const res = await fetch('/api/calendar/heatmap')
  if (!res.ok) throw new Error('Failed to load heatmap')
  return res.json()
}

export async function listWatchlists(): Promise<WatchlistItem[]> {
  const res = await fetch('/api/watchlists')
  if (!res.ok) throw new Error('Failed to load watchlists')
  return res.json()
}

export async function addWatchlist(payload: {
  channel_name: string
  channel_id: string
  rss_url: string
  source_type: string
  content_type: string
  aspect_ratio: string
  split_retention: boolean
  campaign_id?: number | null
}): Promise<WatchlistItem> {
  const res = await fetch('/api/watchlists/add', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  if (!res.ok) throw new Error('Failed to add watchlist')
  return res.json()
}

export async function toggleWatchlist(id: number, enabled: boolean): Promise<void> {
  await fetch(`/api/watchlists/${id}?enabled=${enabled}`, { method: 'PATCH' })
}

export async function deleteWatchlist(id: number): Promise<void> {
  await fetch(`/api/watchlists/${id}`, { method: 'DELETE' })
}

export async function checkWatchlistsNow(): Promise<{ checked: number; queued: any[]; errors: string[] }> {
  const res = await fetch('/api/watchlists/check-now', { method: 'POST' })
  if (!res.ok) throw new Error('Watchlist check failed')
  return res.json()
}

export async function runAiCoach(): Promise<any> {
  const res = await fetch('/api/coach/analyze', { method: 'POST' })
  if (!res.ok) throw new Error('AI Coach failed')
  return res.json()
}

export async function getSettingsStatus(): Promise<SettingsStatus> {
  const res = await fetch('/api/settings/status')
  if (!res.ok) throw new Error('Failed to load settings status')
  return res.json()
}

// --- Phase 5 APIs ---

export async function cancelJob(jobId: number): Promise<void> {
  await fetch(`/api/jobs/${jobId}/cancel`, { method: 'POST' })
}

export async function fetchJobLogs(jobId: number): Promise<{
  job_id: number
  status: string
  current_stage: string
  stage_detail: string | null
  progress: number
  logs: JobLogEntry[]
}> {
  const res = await fetch(`/api/jobs/${jobId}/logs`)
  if (!res.ok) throw new Error('Failed to load job logs')
  return res.json()
}

export async function batchClipAction(clipIds: number[], action: string, value?: unknown): Promise<any> {
  const res = await fetch('/api/clips/batch-action', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ clip_ids: clipIds, action, value }),
  })
  if (!res.ok) throw new Error('Batch action failed')
  return res.json()
}

export async function generatePublishPack(clipId: number): Promise<any> {
  const res = await fetch(`/api/clips/${clipId}/publish-pack`, { method: 'POST' })
  if (!res.ok) throw new Error('Failed to generate Publish Pack')
  return res.json()
}

export async function updatePublishPack(clipId: number, pack: any): Promise<void> {
  await fetch(`/api/clips/${clipId}/publish-pack`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(pack),
  })
}

export async function getSystemHealth(pingAi = false): Promise<any> {
  const res = await fetch(`/api/system/health?ping_ai=${pingAi}`)
  if (!res.ok) throw new Error('Failed to load system health')
  return res.json()
}

export async function getStorageBreakdown(): Promise<any> {
  const res = await fetch('/api/storage/breakdown')
  if (!res.ok) throw new Error('Failed to load storage breakdown')
  return res.json()
}

export async function cleanupStorage(target: string, olderThanDays = 7): Promise<any> {
  const res = await fetch('/api/storage/cleanup', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ target, older_than_days: olderThanDays }),
  })
  if (!res.ok) throw new Error('Cleanup failed')
  return res.json()
}

export async function backupDatabase(): Promise<any> {
  const res = await fetch('/api/storage/backup', { method: 'POST' })
  if (!res.ok) throw new Error('Backup failed')
  return res.json()
}

export async function getNotificationsConfig(): Promise<any> {
  const res = await fetch('/api/notifications/config')
  if (!res.ok) throw new Error('Failed to load notifications config')
  return res.json()
}

export async function saveNotificationsConfig(cfg: any): Promise<any> {
  const res = await fetch('/api/notifications/config', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(cfg),
  })
  if (!res.ok) throw new Error('Failed to save notifications config')
  return res.json()
}

export async function testDiscordWebhook(): Promise<void> {
  const res = await fetch('/api/notifications/test', { method: 'POST' })
  if (!res.ok) throw new Error('Discord webhook test failed')
}
