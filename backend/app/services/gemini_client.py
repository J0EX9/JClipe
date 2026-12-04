"""Central Google Gemini SDK client wrapper."""

from google import genai

from app.config import get_settings


def get_gemini_client() -> genai.Client:
    """Return a configured google-genai Client using GEMINI_API_KEY from .env."""
    settings = get_settings()
    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY is not set in .env")
    return genai.Client(api_key=settings.gemini_api_key)


def generate_text(prompt: str, use_pro: bool = False) -> str:
    """Run a lightweight text generation call against Gemini Flash or Pro."""
    settings = get_settings()
    model = settings.gemini_pro_model if use_pro else settings.gemini_flash_model
    client = get_gemini_client()
    response = client.models.generate_content(model=model, contents=prompt)
    return (response.text or "").strip()
