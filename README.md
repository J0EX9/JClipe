# JClipe — Local-First AI Clipping & Business OS

**JClipe** is a 100% local-first AI video clipping studio, non-destructive multi-track timeline editor, and clipping business OS powered by **Google Gemini (`google-genai`)**, **FastAPI**, **SQLite**, **Deepgram / whisper.cpp (Vulkan GPU) / Groq / faster-whisper**, **MediaPipe**, **FFmpeg**, and **React + TypeScript + Tailwind CSS**.

## Features

- **Multi-Provider Transcription:** Choose per-video or `auto` failover across **Deepgram (`nova-3`)**, **whisper.cpp** (Vulkan GPU + Silero VAD), **Groq Whisper**, and local **faster-whisper** CPU fallback.
- **Audio-Only YouTube Pipeline & Time-Window Slicing:**
  - Fetches YouTube metadata + lightweight audio only during analysis (no full-video download), with optional **Start clipping from** (`MM:SS` / `HH:MM:SS`) and **Window Length** slicing (`10m` / `20m` / `30m` / `Full video`).
  - Previews unrendered YouTube clips via interactive YouTube IFrame Embed or lightweight 360p live framing preview (`GET /api/projects/{id}/framing-preview`).
  - Downloads only the padded clip segment (`yt-dlp --download-sections`) on clip export/render.
- **23-Preset Caption Studio & Arabic/RTL Support:**
  - 23 styled presets (`Beast Mode`, `Bubble Pop`, `Heavyweight`, `Karaoke`, `Neon Punch`, etc.) with live 9:16 preview, `Middle / Lower / Bottom` positioning, `Glow`, `AI emojis`, and Top Headlines (`Native` / `Bold Bar`).
  - Automatic Arabic/RTL detection switching to `Cairo` (`rtl_em_ratio`) and `storage/fonts/` (`fontsdir`) support in FFmpeg ASS rendering.
- **6 Framing Modes (1080×1920 Hardware-Accelerated Export):**
  - `Smart framing`, `Face track`, `Blurred backdrop`, `Letterbox`, `Variety pack`, and `Split-screen gameplay` (looping clips from `storage/assets/gameplay/`).
- **Live Pipeline Observability & Control:**
  - Real-time SSE progress stepper and live log console (`GET /api/jobs/{id}/events`), immediate subprocess cancellation (`taskkill` / tree kill) with guaranteed queue slot recovery, and safe project deletion (`DELETE /api/projects/{id}`).
- **Non-Destructive Timeline Editor & Business OS:**
  - Trim, split, customize overlays, music ducking, SFX, retention B-roll, client campaigns, earnings ledger (`jclipe_earnings_ledger.csv`), Auto-Pilot Watchlists, and Discord webhook alerts.

## Prerequisites

- **Python 3.11+** and [`uv`](https://docs.astral.sh/uv/) (recommended) or `pip`
- **Node.js 18+** & `npm`
- **FFmpeg** & **ffprobe** (available on `PATH`)

## Setup

1. **Clone the repository and configure environment variables:**
   ```powershell
   copy .env.example .env
   ```
   Open `.env` and add your `GEMINI_API_KEY` (and optional keys such as `DEEPGRAM_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `DISCORD_WEBHOOK_URL`, etc.).

2. **Create the Python virtual environment and install backend dependencies:**
   ```powershell
   uv venv .venv
   uv pip install --python .venv\Scripts\python.exe -r backend\requirements.txt
   .venv\Scripts\playwright.exe install chromium
   ```
   *(Or using standard `python -m venv .venv` and `.venv\Scripts\pip.exe install -r backend\requirements.txt`.)*

3. **Install frontend dependencies:**
   ```powershell
   cd frontend
   npm install
   cd ..
   ```

4. **Optional Local Storage Folders:**
   - `storage/whisper_vulkan/` — `whisper-cli.exe` (Vulkan GPU build)
   - `storage/models/` — GGML Whisper & Silero VAD models (e.g. `ggml-large-v3-turbo-q5_0.bin`, `ggml-silero-v6.2.0.bin`)
   - `storage/fonts/` — Custom `.ttf`/`.otf` fonts (e.g. `Cairo`, `Montserrat`, `Anton`) for FFmpeg `ass` `fontsdir`
   - `storage/assets/gameplay/` — Looping `.mp4`/`.mov` gameplay clips for `Split-screen gameplay` framing
   - `assets/music/`, `assets/sfx/`, `assets/retention/` — Royalty-free audio and B-roll assets

5. **Verify your setup & run tests:**
   ```powershell
   .venv\Scripts\python.exe scripts\check_setup.py
   .venv\Scripts\python.exe -m pytest backend\tests\test_smoke.py -v
   ```

## Running JClipe

### One-Click Launcher (Windows)

```powershell
.\start_jclipe.bat
```
Starts the FastAPI backend (`http://127.0.0.1:8000`), launches the Vite frontend (`http://localhost:5173`), and opens JClipe OS in your browser.

### Manual Development Mode

- **Backend:**
  ```powershell
  .venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --reload --port 8000
  ```
- **Frontend:**
  ```powershell
  cd frontend
  npm run dev
  ```

## Local Assets & Data Privacy

All user uploads, renders, models, cookies, `.env`, and SQLite databases (`*.db`) stay strictly local and are excluded from git via `.gitignore`.
