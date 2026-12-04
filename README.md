# JClipe — Local-First AI Clipping & Business OS

**JClipe** is a 100% local-first AI video clipping studio, non-destructive multi-track timeline editor, and clipping business OS powered by **Google Gemini (`google-genai`)**, **FastAPI**, **SQLite**, **faster-whisper**, **MediaPipe**, **Playwright**, **FFmpeg**, and **React + TypeScript + Tailwind CSS**.

## Features

- **Studio & AI Clipping Pipeline:** Ingest local videos or URLs (`yt-dlp`), transcribe with Groq Whisper or local `faster-whisper`, detect viral moments with Gemini (with optional OpenRouter fallback), and auto-reframe vertical/square/landscape clips with MediaPipe face tracking.
- **Non-Destructive Timeline Editor:** Trim, split, customize animated captions, overlays, hooks, music ducking, SFX, and retention B-roll (e.g. Minecraft, Subway Surfers, GTA, satisfying clips).
- **Style Packs & Finishing Presets:** Reusable visual styles, caption presets, and hardware-accelerated FFmpeg rendering.
- **Business OS (Campaigns & Ledger):** Track client campaigns, deliverables, payouts, and export earnings ledgers (`jclipe_earnings_ledger.csv`).
- **Auto-Pilot Watchlists:** Monitor creator channels/RSS feeds on a schedule and automatically queue new clipping jobs.
- **AI Coach & Notifications:** Performance insights, Discord webhook alerts, and local SQLite backup/storage management.

## Prerequisites

- **Python 3.11+** and [`uv`](https://docs.astral.sh/uv/) (recommended) or `pip`
- **Node.js 18+** & `npm`
- **FFmpeg** (available on `PATH`)

## Setup

1. **Clone the repository and configure environment variables:**
   ```powershell
   copy .env.example .env
   ```
   Open `.env` and add your `GEMINI_API_KEY` (and any optional keys such as `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `DISCORD_WEBHOOK_URL`, etc.).

2. **Create the Python virtual environment and install backend dependencies:**
   Using `uv`:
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

4. **Verify your setup:**
   ```powershell
   .venv\Scripts\python.exe scripts\check_setup.py
   ```

## Running JClipe

### One-Click Launcher (Windows)

Double-click or run:
```powershell
.\start_jclipe.bat
```
This starts the FastAPI backend (`http://127.0.0.1:8000`), launches the Vite frontend (`http://localhost:5173`), and opens JClipe OS in your default browser.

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

- All user uploads, renders, models, cookies, `.env`, and SQLite databases (`jclipe.db`) stay strictly local and are excluded from git via `.gitignore`.
- Drop optional royalty-free background music, SFX, or retention gameplay clips into `assets/music/`, `assets/sfx/`, and `assets/retention/`.
