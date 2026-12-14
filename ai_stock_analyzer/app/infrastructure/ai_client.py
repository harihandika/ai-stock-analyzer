"""Anthropic failures are failures, never synthetic investment recommendations."""

import json
import re

import httpx
from anthropic import (
    APIError,
    APITimeoutError,
    AsyncAnthropic,
    AuthenticationError,
    NotFoundError,
    PermissionDeniedError,
)

from app.core.config import settings
from app.core.errors import AnalysisError


def ai_identity():
    models = {"gemini": settings.GEMINI_MODEL, "openai": settings.OPENAI_MODEL}
    return settings.AI_PROVIDER, models.get(settings.AI_PROVIDER, settings.AI_MODEL_OPERATIONAL)


# Kesalahan konfigurasi tidak sembuh dengan dicoba ulang: status < 500 membuat job langsung
# gagal dengan pesan yang menyebut apa yang harus diperbaiki, bukan "tidak dapat dihubungi".
CONFIG_ERROR_STATUS = 424


def _auth_failed(key_name):
    return AnalysisError(
        "AI_AUTH_FAILED",
        f"Kunci API AI ditolak provider. Periksa {key_name} di file .env lalu mulai ulang "
        "backend dan worker.",
        status=CONFIG_ERROR_STATUS,
    )


def _model_not_found(setting_name, model):
    return AnalysisError(
        "AI_MODEL_NOT_FOUND",
        f"Model AI '{model}' tidak tersedia untuk kunci API ini. Periksa {setting_name} di .env.",
        status=CONFIG_ERROR_STATUS,
    )


def ai_configured():
    if settings.AI_PROVIDER == "openai":
        return bool(settings.OPENAI_API_KEY and settings.OPENAI_MODEL)
    return bool(
        settings.GEMINI_API_KEY if settings.AI_PROVIDER == "gemini" else settings.ANTHROPIC_API_KEY
    )


def _strip_code_fence(raw: str) -> str:
    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    return raw


def _openai_endpoint() -> str:
    base = settings.OPENAI_BASE_URL.strip().rstrip("/")
    parsed = httpx.URL(base)
    local = parsed.host in ("localhost", "127.0.0.1", "::1")
    # Kunci API dikirim di header; jangan pernah lewat http biasa kecuali ke mesin sendiri.
    if parsed.scheme != "https" and not (parsed.scheme == "http" and local):
        raise AnalysisError(
            "AI_NOT_CONFIGURED", "OPENAI_BASE_URL harus memakai https://.", status=CONFIG_ERROR_STATUS
        )
    return base + "/chat/completions"


async def call_openai_compatible(system_prompt: str, user_prompt: str) -> dict:
    if not settings.OPENAI_API_KEY or not settings.OPENAI_MODEL:
        raise AnalysisError(
            "AI_NOT_CONFIGURED",
            "Isi OPENAI_API_KEY dan OPENAI_MODEL di .env untuk AI_PROVIDER=openai.",
            status=CONFIG_ERROR_STATUS,
        )
    url = _openai_endpoint()
    try:
        async with httpx.AsyncClient(timeout=60, follow_redirects=False) as client:
            response = await client.post(
                url,
                headers={"Authorization": "Bearer " + settings.OPENAI_API_KEY},
                json={
                    "model": settings.OPENAI_MODEL,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    # Model penalaran terbaru menolak temperature; prompt sudah meminta JSON.
                    "response_format": {"type": "json_object"},
                },
            )
        if response.status_code == 429:
            raise AnalysisError(
                "AI_RATE_LIMITED", "Batas provider AI tercapai; coba lagi nanti.", status=503
            )
        if response.status_code in (401, 403):
            raise _auth_failed("OPENAI_API_KEY")
        if response.status_code == 404:
            raise _model_not_found("OPENAI_MODEL", settings.OPENAI_MODEL)
        response.raise_for_status()
        payload = response.json()
        choice = payload["choices"][0]
        if choice.get("finish_reason") != "stop":
            raise ValueError("Incomplete or refused response")
        result = json.loads(_strip_code_fence(choice["message"]["content"] or ""))
        if not isinstance(result, dict):
            raise ValueError("Expected object")
        result["tokens_used"] = (payload.get("usage") or {}).get("total_tokens", 0)
        result["_model_name"] = payload.get("model") or settings.OPENAI_MODEL
        return result
    except httpx.TimeoutException as exc:
        raise AnalysisError("AI_TIMEOUT", "Provider AI melewati batas waktu.", status=504) from exc
    except httpx.HTTPError as exc:
        raise AnalysisError("AI_PROVIDER_ERROR", "Provider AI tidak dapat dihubungi.") from exc
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise AnalysisError(
            "AI_INVALID_RESPONSE", "Respons AI tidak lengkap atau tidak valid."
        ) from exc


async def call_analysis_model(system_prompt: str, user_prompt: str) -> dict:
    if settings.AI_PROVIDER == "anthropic":
        return await call_claude_sonnet(system_prompt, user_prompt)
    if settings.AI_PROVIDER == "openai":
        return await call_openai_compatible(system_prompt, user_prompt)
    from app.domain.schemas.analysis import ModelAnalysis

    if not settings.GEMINI_API_KEY:
        raise AnalysisError("AI_NOT_CONFIGURED", "Layanan AI belum dikonfigurasi.", status=503)
    if not re.fullmatch(r"[a-zA-Z0-9_.-]+", settings.GEMINI_MODEL):
        raise AnalysisError("AI_NOT_CONFIGURED", "Nama model AI tidak valid.", status=503)
    schema = ModelAnalysis.model_json_schema()
    schema["properties"].pop("tokens_used", None)
    try:
        async with httpx.AsyncClient(timeout=60, follow_redirects=False) as client:
            response = await client.post(
                "https://generativelanguage.googleapis.com/v1beta/models/"
                + settings.GEMINI_MODEL
                + ":generateContent",
                headers={"x-goog-api-key": settings.GEMINI_API_KEY},
                json={
                    "systemInstruction": {"parts": [{"text": system_prompt}]},
                    "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                    "generationConfig": {
                        "temperature": 0.1,
                        "maxOutputTokens": 4096,
                        "responseMimeType": "application/json",
                        "responseJsonSchema": schema,
                    },
                },
            )
            if response.status_code == 429:
                raise AnalysisError(
                    "AI_RATE_LIMITED", "Batas provider AI tercapai; coba lagi nanti.", status=503
                )
            if response.status_code in (401, 403):
                raise _auth_failed("GEMINI_API_KEY")
            if response.status_code == 404:
                raise _model_not_found("GEMINI_MODEL", settings.GEMINI_MODEL)
            response.raise_for_status()
            payload = response.json()
        candidate = payload["candidates"][0]
        if candidate.get("finishReason") != "STOP":
            raise ValueError("Incomplete or refused response")
        raw = "".join(
            p.get("text", "") for p in candidate["content"]["parts"] if not p.get("thought")
        )
        result = json.loads(raw)
        if not isinstance(result, dict):
            raise ValueError("Expected object")
        result["tokens_used"] = payload.get("usageMetadata", {}).get("totalTokenCount", 0)
        result["_model_name"] = payload.get("modelVersion", settings.GEMINI_MODEL)
        return result
    except httpx.TimeoutException as exc:
        raise AnalysisError("AI_TIMEOUT", "Provider AI melewati batas waktu.", status=504) from exc
    except httpx.HTTPError as exc:
        raise AnalysisError("AI_PROVIDER_ERROR", "Provider AI tidak dapat dihubungi.") from exc
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise AnalysisError(
            "AI_INVALID_RESPONSE", "Respons AI tidak lengkap atau tidak valid."
        ) from exc


async def call_claude_sonnet(system_prompt: str, user_prompt: str) -> dict:
    if not settings.ANTHROPIC_API_KEY or settings.ANTHROPIC_API_KEY == "mock-key-for-testing":
        raise AnalysisError("AI_NOT_CONFIGURED", "Layanan AI belum dikonfigurasi.", status=503)
    try:
        async with AsyncAnthropic(
            api_key=settings.ANTHROPIC_API_KEY, timeout=60, max_retries=0
        ) as client:
            response = await client.messages.create(
                model=settings.AI_MODEL_OPERATIONAL,
                max_tokens=2048,
                system=system_prompt,
                messages=[{"role": "user", "content": user_prompt}],
                temperature=0.1,
            )
        if response.stop_reason != "end_turn":
            raise ValueError("Incomplete or refused response")
        raw = "".join(block.text for block in response.content if block.type == "text").strip()
        if raw.startswith("\u0060\u0060\u0060"):
            raw = raw.split("\n", 1)[1].rsplit("\u0060\u0060\u0060", 1)[0].strip()
        result = json.loads(raw)
        if not isinstance(result, dict):
            raise ValueError("Expected object")
        result["tokens_used"] = response.usage.input_tokens + response.usage.output_tokens
        return result
    except APITimeoutError as exc:
        raise AnalysisError(
            "AI_TIMEOUT", "Layanan AI melewati batas waktu. Silakan coba lagi.", status=504
        ) from exc
    except (AuthenticationError, PermissionDeniedError) as exc:
        raise _auth_failed("ANTHROPIC_API_KEY") from exc
    except NotFoundError as exc:
        raise _model_not_found("AI_MODEL_OPERATIONAL", settings.AI_MODEL_OPERATIONAL) from exc
    except APIError as exc:
        raise AnalysisError(
            "AI_PROVIDER_ERROR", "Layanan AI tidak dapat dihubungi. Silakan coba lagi."
        ) from exc
    except (ValueError, TypeError, IndexError) as exc:
        raise AnalysisError(
            "AI_INVALID_RESPONSE", "Respons AI tidak valid; hasil terakhir dipertahankan."
        ) from exc
