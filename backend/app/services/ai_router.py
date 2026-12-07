"""Resilient AI Router with automatic Gemini Pro -> Flash -> Key Rotation -> OpenRouter failover."""

import json
import re
from typing import Any

import httpx
from google import genai
from google.genai import types

from app.config import get_settings
from app.services.job_logger import log_current_job


def _is_retryable_error(exc: Exception) -> bool:
    msg = str(exc).upper()
    markers = ("503", "429", "500", "502", "504", "404", "UNAVAILABLE", "RESOURCE_EXHAUSTED", "TIMEOUT", "OVERLOADED")
    return any(m in msg for m in markers)


def _extract_json_payload(raw_text: str) -> Any:
    """Parse JSON even if wrapped in markdown ```json fences or extra prose."""
    text = (raw_text or "").strip()
    if not text:
        raise ValueError("Empty response from AI provider")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text, re.IGNORECASE)
    if fence_match:
        return json.loads(fence_match.group(1).strip())

    obj_start = text.find("{")
    obj_end = text.rfind("}")
    if obj_start != -1 and obj_end > obj_start:
        return json.loads(text[obj_start : obj_end + 1])

    arr_start = text.find("[")
    arr_end = text.rfind("]")
    if arr_start != -1 and arr_end > arr_start:
        return json.loads(text[arr_start : arr_end + 1])

    raise ValueError(f"Could not extract valid JSON from response: {text[:250]}")


class AIRouter:
    """Unified LLM router with multi-key Gemini failover and OpenRouter fallback."""

    @staticmethod
    def _call_gemini(api_key: str, model: str, prompt: str, json_mode: bool, temperature: float) -> str:
        client = genai.Client(api_key=api_key)
        cfg = types.GenerateContentConfig(
            temperature=temperature,
            response_mime_type="application/json" if json_mode else None,
        )
        response = client.models.generate_content(model=model, contents=prompt, config=cfg)
        return (response.text or "").strip()

    @staticmethod
    def _call_openrouter(prompt: str, json_mode: bool, temperature: float) -> str:
        settings = get_settings()
        if not settings.openrouter_api_key.strip():
            raise RuntimeError("OPENROUTER_API_KEY is not configured for fallback.")

        model = settings.openrouter_text_model or "openrouter/free"
        system_msg = (
            "Return ONLY valid JSON with no markdown or extra commentary."
            if json_mode
            else "You are a helpful AI assistant."
        )
        payload: dict[str, Any] = {
            "model": model,
            "temperature": temperature,
            "messages": [
                {"role": "system", "content": system_msg},
                {"role": "user", "content": prompt},
            ],
        }
        resp = httpx.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {settings.openrouter_api_key.strip()}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=90.0,
        )
        resp.raise_for_status()
        data = resp.json()
        return (data["choices"][0]["message"]["content"] or "").strip()

    def generate(self, prompt: str, use_pro: bool = False, json_mode: bool = False, temperature: float = 0.3) -> str:
        settings = get_settings()
        keys = settings.get_gemini_keys()
        primary_model = settings.gemini_pro_model if use_pro else settings.gemini_flash_model
        flash_model = settings.gemini_flash_model

        last_error: Exception | None = None

        for idx, key in enumerate(keys, start=1):
            models_to_try = [primary_model]
            if use_pro and flash_model != primary_model:
                models_to_try.append(flash_model)

            for model in models_to_try:
                try:
                    out = self._call_gemini(key, model, prompt, json_mode=json_mode, temperature=temperature)
                    if json_mode:
                        _extract_json_payload(out)
                    print(f"[AIRouter] Succeeded with Gemini '{model}' (key #{idx})", flush=True)
                    log_current_job(f"AI Router succeeded with Gemini '{model}' (key #{idx})")
                    return out
                except Exception as exc:
                    last_error = exc
                    print(
                        f"[AIRouter] Gemini '{model}' (key #{idx}) failed: {exc}",
                        flush=True,
                    )
                    log_current_job(f"Gemini '{model}' (key #{idx}) failed: {exc}", level="warn")
                    if not _is_retryable_error(exc):
                        break

        # Final fallback: OpenRouter
        if settings.openrouter_api_key.strip():
            try:
                print(
                    f"[AIRouter] All Gemini attempts failed; failing over to OpenRouter ({settings.openrouter_text_model})",
                    flush=True,
                )
                out = self._call_openrouter(prompt, json_mode=json_mode, temperature=temperature)
                if json_mode:
                    _extract_json_payload(out)
                print(f"[AIRouter] Succeeded with OpenRouter ({settings.openrouter_text_model})", flush=True)
                log_current_job(f"AI Router succeeded with OpenRouter ({settings.openrouter_text_model})")
                return out
            except Exception as exc:
                last_error = exc
                print(f"[AIRouter] OpenRouter fallback failed: {exc}", flush=True)

        raise RuntimeError(f"All AI providers failed. Last error: {last_error}")

    def generate_json(self, prompt: str, use_pro: bool = False, temperature: float = 0.3) -> Any:
        raw = self.generate(prompt, use_pro=use_pro, json_mode=True, temperature=temperature)
        return _extract_json_payload(raw)

    def generate_vision_json(
        self,
        prompt: str,
        image_bytes: bytes,
        mime_type: str = "image/jpeg",
        temperature: float = 0.3,
    ) -> Any:
        """Multimodal Vision JSON extraction with Gemini key rotation -> OpenRouter Vision failover."""
        import base64

        settings = get_settings()
        keys = settings.get_gemini_keys()
        model = settings.gemini_flash_model
        last_error: Exception | None = None

        for idx, key in enumerate(keys, start=1):
            try:
                client = genai.Client(api_key=key)
                part = types.Part.from_bytes(data=image_bytes, mime_type=mime_type)
                cfg = types.GenerateContentConfig(
                    temperature=temperature,
                    response_mime_type="application/json",
                )
                resp = client.models.generate_content(model=model, contents=[part, prompt], config=cfg)
                parsed = _extract_json_payload((resp.text or "").strip())
                print(f"[AIRouter] Vision succeeded with Gemini '{model}' (key #{idx})", flush=True)
                return parsed
            except Exception as exc:
                last_error = exc
                print(f"[AIRouter] Vision Gemini '{model}' (key #{idx}) failed: {exc}", flush=True)
                if not _is_retryable_error(exc):
                    break

        if settings.openrouter_api_key.strip():
            try:
                b64 = base64.b64encode(image_bytes).decode("ascii")
                or_model = settings.openrouter_vision_model or "openrouter/free"
                payload = {
                    "model": or_model,
                    "temperature": temperature,
                    "messages": [
                        {"role": "system", "content": "Return ONLY valid JSON with no markdown."},
                        {
                            "role": "user",
                            "content": [
                                {"type": "text", "text": prompt},
                                {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{b64}"}},
                            ],
                        },
                    ],
                }
                resp = httpx.post(
                    "https://openrouter.ai/api/v1/chat/completions",
                    headers={
                        "Authorization": f"Bearer {settings.openrouter_api_key.strip()}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                    timeout=90.0,
                )
                resp.raise_for_status()
                raw = (resp.json()["choices"][0]["message"]["content"] or "").strip()
                parsed = _extract_json_payload(raw)
                print(f"[AIRouter] Vision succeeded with OpenRouter ({or_model})", flush=True)
                return parsed
            except Exception as exc:
                last_error = exc
                print(f"[AIRouter] Vision OpenRouter fallback failed: {exc}", flush=True)

        raise RuntimeError(f"All Vision AI providers failed. Last error: {last_error}")


ai_router = AIRouter()
