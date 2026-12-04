# JClipe

**JClipe** is a local-first, AI-powered short-form video clipping and production OS. Turn long-form videos (YouTube or local files) into ready-to-post YouTube Shorts, TikToks, and Reels — with full local control over your files, API keys, and data.

---

## Features
- **AI Viral Moment Finder:** Detects high-retention segments with genre-aware scoring (Podcast, Gaming, Educational, Reaction, Vlog) via Gemini with automatic OpenRouter fallback.
- **Smart Reframing & Split-Screen:** MediaPipe face tracking across `9:16`, `4:5`, `1:1`, and `16:9`, plus Gaming Facecam and Split-Screen Retention (`split_retention`) gameplay layouts.
- **Captions & Finishing Engine:** 15+ animated word-by-word caption styles, genre-based preset recommendations, face-safe keyword-boxed headlines, motion graphics, and a multi-track React editor.
- **Business OS & Analytics:** Campaign & earnings ledger, automated YouTube & TikTok views tracking, Auto-Pilot YouTube watchlists, Publish Packs (`.zip`), Discord alerts, and an AI Performance Coach.

---

## Prerequisites
Before installing, make sure you have the following on your machine (Windows 10/11 recommended):
1. **Python 3.10+** — [Download Python](https://www.python.org/downloads/) *(check "Add Python to PATH" during install)*.
2. **Node.js 18+** — [Download Node.js](https://nodejs.org/).
3. **FFmpeg** — Required for video processing and rendering. Install via PowerShell:
   ```powershell
   winget install Gyan.FFmpeg
   ```
4. **Git** — [Download Git](https://git-scm.com/downloads).

---

## Installation & Setup

### 1. Clone the Repository
```powershell
git clone [https://github.com/J0EX9/JClipe.git](https://github.com/J0EX9/JClipe.git)
cd JClipe
```

### 2. Set Up the Python Backend
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend/requirements.txt
```
*(Optional: if using Playwright motion graphics, install Chromium once: `playwright install chromium`)*

### 3. Set Up the Frontend
```powershell
cd frontend
npm install
cd ..
```

### 4. Configure Environment Variables (`.env`)
Copy `.env.example` to `.env` in the project root:
```powershell
Copy-Item .env.example .env
```
Open `.env` and add at least one AI provider key:
- **Required (at least one):**
  - `GEMINI_API_KEYS=` (from Google AI Studio)
  - `OPENROUTER_API_KEY=` (fallback AI provider)
- **Optional (for faster transcription & extra features):**
  - `GROQ_API_KEY=` (ultra-fast Whisper transcription; otherwise falls back to local `faster-whisper`)
  - `YOUTUBE_API_KEY=` (fast YouTube view syncing; otherwise falls back to `yt-dlp`)
  - `DISCORD_WEBHOOK_URL=` (for render/watchlist/milestone alerts)

### 5. Optional Local Assets
- **Split-Screen Gameplay Videos:** Drop MP4 clips (e.g., Minecraft Parkour, Subway Surfers, GTA Ramps) into `assets/retention/` — or download them directly inside the app UI.
- **YouTube Cookies (if `yt-dlp` hits bot checks):** Export your YouTube cookies as `storage/cookies.txt`.

---

## Running JClipe

### One-Click Launch (Windows)
Double-click **`start_jclipe.bat`** (or run `.\start_jclipe.ps1` in PowerShell).  
It automatically starts the FastAPI backend, launches the React frontend, and opens `http://localhost:5173` in your browser.

### Manual Launch
- **Backend:**
  ```powershell
  .\.venv\Scripts\Activate.ps1
  uvicorn backend.app.main:app --reload --port 8000
  ```
- **Frontend (in a second terminal):**
  ```powershell
  cd frontend
  npm run dev
  ```

---

## How to Use JClipe (Quick Workflow)

1. **Check System Health:** Open **Settings → System Health** to verify FFmpeg, GPU encoder detection, `yt-dlp`, and your AI API keys are green.
2. **Create a Project:** Go to **Studio / Projects**, paste a YouTube URL (or upload a local MP4), choose the **Video Genre** and **Aspect Ratio**, and run the pipeline.
3. **Review Viral Moments:** JClipe transcribes the video and ranks the strongest hooks with Virality Scores. Pick a clip to open it in the **Editor**.
4. **Customize in the Editor:**
   - Choose a recommended **Caption Preset** and edit the **Keyword-Boxed Headline**.
   - Toggle **Split-Screen Retention** if you want gameplay B-roll on the bottom half (click **Randomize Segment** to switch clips).
   - Fine-tune cuts, framing, and motion graphics in real time.
5. **Render & Export Publish Pack:** Click **Render** (or select multiple clips for **Batch Render**), then download the **Publish Pack (`.zip`)** containing your MP4, cover thumbnail, and ready-to-paste titles/hashtags for Shorts, TikTok, and Reels.
6. **Track Views & Earnings:** Link your YouTube/TikTok handles in **Settings → Connected Accounts**, attach published clip URLs under **Campaigns & Ledger**, and click **Sync Views Now** to track growth, calculate earnings, and feed real data into the **AI Coach**.

---

## Privacy & Local-First Design
All videos, databases (`*.db`), `.env` keys, cookies, and rendered exports stay strictly on your local machine inside `storage/` and are ignored by Git.
