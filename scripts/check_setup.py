"""Phase 1 Dependency, Database & Gemini API Verification Script."""

import importlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
VENV_PYTHON = ROOT_DIR / ".venv" / "Scripts" / "python.exe"

if Path(sys.executable).resolve() != VENV_PYTHON.resolve() and VENV_PYTHON.exists():
    print(f"[INFO] Re-launching with project virtualenv: {VENV_PYTHON}")
    env = os.environ.copy()
    env["PATH"] = f"{VENV_PYTHON.parent}{os.pathsep}{env.get('PATH', '')}"
    raise SystemExit(subprocess.run([str(VENV_PYTHON), __file__, *sys.argv[1:]], env=env).returncode)

sys.path.insert(0, str(BACKEND_DIR))

REQUIRED_MODULES = [
    "fastapi",
    "uvicorn",
    "sqlalchemy",
    "pydantic_settings",
    "google.genai",
    "yt_dlp",
    "faster_whisper",
    "cv2",
    "mediapipe",
    "pypdf",
    "apscheduler",
    "feedparser",
]


def check_binary(name: str, args: list[str]) -> bool:
    path = shutil.which(name)
    if not path:
        venv_bin = Path(sys.executable).parent / (f"{name}.exe" if os.name == "nt" else name)
        if venv_bin.exists():
            path = str(venv_bin)
    if not path:
        print(f"[FAIL] {name} not found in PATH")
        return False
    try:
        res = subprocess.run([path, *args], capture_output=True, text=True, timeout=10)
        first_line = (res.stdout or res.stderr).strip().splitlines()[0]
        print(f"[ OK ] {name}: {first_line}")
        return True
    except Exception as exc:
        print(f"[FAIL] {name} check error: {exc}")
        return False


def check_python_modules() -> bool:
    all_ok = True
    for mod in REQUIRED_MODULES:
        try:
            importlib.import_module(mod)
            print(f"[ OK ] python module: {mod}")
        except Exception as exc:
            print(f"[FAIL] python module {mod}: {exc}")
            all_ok = False
    return all_ok


def check_database() -> bool:
    try:
        from app.config import ensure_directories
        from app.database import init_db, SessionLocal
        from sqlalchemy import text

        ensure_directories()
        init_db()
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
        print("[ OK ] SQLite schema initialized and queryable")
        return True
    except Exception as exc:
        print(f"[FAIL] SQLite database check: {exc}")
        return False


def check_gemini_api() -> bool:
    try:
        from app.config import get_settings
        from app.services.gemini_client import generate_text

        settings = get_settings()
        if not settings.gemini_api_key:
            print("[FAIL] GEMINI_API_KEY is missing in .env")
            return False

        reply = generate_text("Reply with exactly the single word: READY", use_pro=False)
        print(f"[ OK ] Gemini API ({settings.gemini_flash_model}) responded: {reply!r}")
        return True
    except Exception as exc:
        print(f"[FAIL] Gemini API check: {exc}")
        return False


def main() -> int:
    print("=== JClipe Phase 1 Setup Verification ===")
    results = [
        check_binary("ffmpeg", ["-version"]),
        check_binary("yt-dlp", ["--version"]),
        check_python_modules(),
        check_database(),
        check_gemini_api(),
    ]
    print("==========================================")
    if all(results):
        print("ALL CHECKS PASSED.")
        return 0
    print("ONE OR MORE CHECKS FAILED.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
