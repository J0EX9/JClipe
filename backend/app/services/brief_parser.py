"""Campaign brief parser for .txt and .pdf attachments."""

import shutil
import uuid
from pathlib import Path
from typing import Tuple

from fastapi import UploadFile
from pypdf import PdfReader

from app.config import get_settings

ALLOWED_BRIEF_EXTENSIONS = {".txt", ".pdf"}


def extract_brief_text(file_path: Path) -> str:
    """Read text content from a .txt or .pdf brief file."""
    ext = file_path.suffix.lower()
    if ext == ".txt":
        return file_path.read_text(encoding="utf-8", errors="replace").strip()
    if ext == ".pdf":
        reader = PdfReader(str(file_path))
        pages = [page.extract_text() or "" for page in reader.pages]
        return "\n".join(pages).strip()
    raise ValueError(f"Unsupported brief format '{ext}'. Allowed: .txt, .pdf")


def save_and_parse_brief(upload: UploadFile) -> Tuple[Path, str]:
    """Save uploaded brief to ./storage/briefs and return (path, extracted_text)."""
    settings = get_settings()
    briefs_dir = settings.storage_dir / "briefs"
    briefs_dir.mkdir(parents=True, exist_ok=True)

    ext = Path(upload.filename or "brief.txt").suffix.lower()
    if ext not in ALLOWED_BRIEF_EXTENSIONS:
        raise ValueError(f"Unsupported brief format '{ext}'. Allowed: {sorted(ALLOWED_BRIEF_EXTENSIONS)}")

    dest_path = briefs_dir / f"{uuid.uuid4().hex}{ext}"
    with dest_path.open("wb") as out:
        shutil.copyfileobj(upload.file, out)

    text = extract_brief_text(dest_path)
    return dest_path, text
