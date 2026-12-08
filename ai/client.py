"""
ai/client.py — Shared Purdue Generative AI Studio API Client & Manual Protocol Handler

Integrates Purdue RCAC GenAI Studio (OpenAI-compatible REST API):
  - Docs: https://docs.rcac.purdue.edu/services/genai/api/
  - Chat Completions: POST https://genai.rcac.purdue.edu/api/chat/completions
  - Models List:      GET  https://genai.rcac.purdue.edu/api/models
  - Auth:             Authorization: Bearer <GENAI_API_KEY>

Credentials are read strictly from environment variables or a local gitignored `.env`
file and are NEVER printed, logged, serialized, or returned in response objects.
"""

from __future__ import annotations

import json
import os
import re
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Deque, Dict, List, Optional

import time
import requests

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_BASE_URL = "https://genai.rcac.purdue.edu/api"
DEFAULT_MODEL = "gpt-oss:120b"
DEFAULT_TIMEOUT_SEC = 60
RATE_LIMIT_MAX_PER_MIN = 20
MAX_BOUNDED_RETRIES = 1
_REQUEST_TIMESTAMPS: Deque[float] = deque()

TransportFn = Callable[[str, Dict[str, str], Dict[str, Any], int], Dict[str, Any]]


@dataclass
class AIResponseEnvelope:
    """Standardized response envelope separating LIVE_API, MANUAL_PROTOCOL, TEST_MOCK, and UNAVAILABLE."""

    response_mode: str  # LIVE_API | MANUAL_PROTOCOL | TEST_MOCK | UNAVAILABLE
    status: str         # OK | MISSING_API_KEY | RATE_LIMITED | API_ERROR | TIMEOUT | PARSE_ERROR
    model: str
    endpoint: str
    raw_text: str = ""
    parsed_json: Optional[Dict[str, Any]] = None
    error_message: Optional[str] = None
    latency_sec: Optional[float] = None
    manual_prompt_bundle: Dict[str, str] = field(default_factory=dict)


def _prune_rate_window(now: Optional[float] = None) -> int:
    """Prune timestamps older than 60s and return current 1-minute request count."""
    ts = time.monotonic() if now is None else now
    while _REQUEST_TIMESTAMPS and (ts - _REQUEST_TIMESTAMPS[0]) >= 60.0:
        _REQUEST_TIMESTAMPS.popleft()
    return len(_REQUEST_TIMESTAMPS)


def get_rate_limit_status() -> Dict[str, Any]:
    """Report current client-side usage vs Purdue's 20 requests/minute ceiling."""
    used = _prune_rate_window()
    return {
        "limit_per_min": RATE_LIMIT_MAX_PER_MIN,
        "used_last_60s": used,
        "remaining_last_60s": max(0, RATE_LIMIT_MAX_PER_MIN - used),
    }


def _read_local_dotenv_key(key_name: str, env_path: Optional[Path] = None) -> Optional[str]:
    """Read a key from a local gitignored `.env` file without mutating global env."""
    p = env_path or (ROOT / ".env")
    if not p.exists():
        return None
    try:
        raw_bytes = p.read_bytes()
        encoding = "utf-16" if raw_bytes.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
        for raw_line in raw_bytes.decode(encoding, errors="replace").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == key_name:
                cleaned = v.strip().strip('"').strip("'")
                return cleaned or None
    except OSError:
        return None
    return None


def get_ai_config(env_path: Optional[Path] = None) -> Dict[str, Any]:
    """Return safe configuration metadata without exposing the actual API key string."""
    api_key = os.environ.get("GENAI_API_KEY") or _read_local_dotenv_key("GENAI_API_KEY", env_path)
    base_url = (
        os.environ.get("GENAI_BASE_URL")
        or _read_local_dotenv_key("GENAI_BASE_URL", env_path)
        or DEFAULT_BASE_URL
    ).rstrip("/")
    model = (
        os.environ.get("GENAI_MODEL")
        or _read_local_dotenv_key("GENAI_MODEL", env_path)
        or DEFAULT_MODEL
    )
    return {
        "api_key_configured": bool(api_key and api_key.strip()),
        "base_url": base_url,
        "chat_endpoint": f"{base_url}/chat/completions",
        "models_endpoint": f"{base_url}/models",
        "model": model,
    }


def _resolve_api_key(env_path: Optional[Path] = None) -> Optional[str]:
    val = os.environ.get("GENAI_API_KEY") or _read_local_dotenv_key("GENAI_API_KEY", env_path)
    return val.strip() if val and val.strip() else None


def extract_json_payload(raw_text: str) -> Optional[Dict[str, Any]]:
    """Extract a JSON object cleanly from raw text or fenced ```json markdown."""
    if not raw_text or not raw_text.strip():
        return None
    text = raw_text.strip()
    try:
        obj = json.loads(text)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        pass

    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL | re.IGNORECASE)
    if fence_match:
        try:
            obj = json.loads(fence_match.group(1))
            return obj if isinstance(obj, dict) else None
        except json.JSONDecodeError:
            pass

    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        try:
            obj = json.loads(text[start : end + 1])
            return obj if isinstance(obj, dict) else None
        except json.JSONDecodeError:
            return None
    return None


def build_manual_prompt_bundle(system_prompt: str, user_prompt: str) -> Dict[str, str]:
    """Provide copy-pasteable prompts for manual execution inside Purdue GenAI Studio Web UI."""
    combined = (
        f"=== SYSTEM INSTRUCTIONS ===\n{system_prompt.strip()}\n\n"
        f"=== USER ANALYSIS REQUEST & ENGINE DATA ===\n{user_prompt.strip()}"
    )
    return {
        "system_prompt": system_prompt.strip(),
        "user_prompt": user_prompt.strip(),
        "combined_prompt": combined,
        "instructions": (
            "1. Open Purdue GenAI Studio (https://genai.rcac.purdue.edu).\n"
            "2. Copy the Combined Prompt below and run it using model gpt-oss:120b (or another hosted model).\n"
            "3. Paste the exact JSON reply into the Manual Protocol JSON Box to run automated validation."
        ),
    }


def fetch_available_models(timeout_sec: int = 15, env_path: Optional[Path] = None) -> Dict[str, Any]:
    """Query GET /api/models on Purdue GenAI Studio when a key is present."""
    cfg = get_ai_config(env_path)
    api_key = _resolve_api_key(env_path)
    if not api_key:
        return {"ok": False, "status": "MISSING_API_KEY", "models": [], "error": "GENAI_API_KEY is not configured."}
    try:
        resp = requests.get(
            cfg["models_endpoint"],
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=timeout_sec,
        )
        resp.raise_for_status()
        data = resp.json()
        models = [m.get("id") for m in data.get("data", []) if isinstance(m, dict) and m.get("id")]
        return {"ok": True, "status": "OK", "models": models, "error": None}
    except requests.Timeout:
        return {"ok": False, "status": "TIMEOUT", "models": [], "error": f"Request timed out after {timeout_sec}s."}
    except requests.RequestException as exc:
        return {"ok": False, "status": "API_ERROR", "models": [], "error": str(exc)}


def call_genai_chat(
    system_prompt: str,
    user_prompt: str,
    model: Optional[str] = None,
    timeout_sec: int = DEFAULT_TIMEOUT_SEC,
    temperature: float = 0.1,
    env_path: Optional[Path] = None,
    transport_fn: Optional[TransportFn] = None,
) -> AIResponseEnvelope:
    """
    Execute a non-streaming structured JSON completion call via Purdue GenAI Studio.
    Degrades cleanly with a manual prompt bundle when GENAI_API_KEY is absent or the API fails.
    """
    cfg = get_ai_config(env_path)
    chosen_model = model or cfg["model"]
    manual_bundle = build_manual_prompt_bundle(system_prompt, user_prompt)

    # Explicit mocked test transport path (never mislabeled as LIVE_API)
    if transport_fn is not None:
        payload = {
            "model": chosen_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "stream": False,
            "temperature": temperature,
        }
        try:
            data = transport_fn(cfg["chat_endpoint"], {"Content-Type": "application/json"}, payload, timeout_sec)
            content = data["choices"][0]["message"]["content"]
            parsed = extract_json_payload(content)
            return AIResponseEnvelope(
                response_mode="TEST_MOCK",
                status="OK" if parsed is not None else "PARSE_ERROR",
                model=chosen_model,
                endpoint=cfg["chat_endpoint"],
                raw_text=content,
                parsed_json=parsed,
                error_message=None if parsed is not None else "Mock response did not contain valid JSON.",
                manual_prompt_bundle=manual_bundle,
            )
        except Exception as exc:
            return AIResponseEnvelope(
                response_mode="TEST_MOCK",
                status="TIMEOUT" if isinstance(exc, TimeoutError) else "API_ERROR",
                model=chosen_model,
                endpoint=cfg["chat_endpoint"],
                error_message=str(exc),
                manual_prompt_bundle=manual_bundle,
            )

    api_key = _resolve_api_key(env_path)
    if not api_key:
        return AIResponseEnvelope(
            response_mode="UNAVAILABLE",
            status="MISSING_API_KEY",
            model=chosen_model,
            endpoint=cfg["chat_endpoint"],
            error_message=(
                "GENAI_API_KEY is not set locally. Configure `.env` (gitignored) or environment variable "
                "GENAI_API_KEY, or use the Manual AI Protocol fallback."
            ),
            manual_prompt_bundle=manual_bundle,
        )

    # Respect Purdue 20 req/min limit before dispatching live HTTP request
    if _prune_rate_window() >= RATE_LIMIT_MAX_PER_MIN:
        return AIResponseEnvelope(
            response_mode="UNAVAILABLE",
            status="RATE_LIMITED",
            model=chosen_model,
            endpoint=cfg["chat_endpoint"],
            error_message=(
                f"Client-side rate limit reached ({RATE_LIMIT_MAX_PER_MIN} requests/minute per Purdue GenAI policy). "
                "Wait briefly before sending another request or use Manual AI Protocol."
            ),
            manual_prompt_bundle=manual_bundle,
        )

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": chosen_model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "stream": False,
        "temperature": temperature,
    }

    last_err = ""
    for attempt in range(MAX_BOUNDED_RETRIES + 1):
        try:
            _REQUEST_TIMESTAMPS.append(time.monotonic())
            resp = requests.post(cfg["chat_endpoint"], headers=headers, json=payload, timeout=timeout_sec)
            if resp.status_code == 429:
                retry_hdr = resp.headers.get("Retry-After", "2")
                wait_s = min(3.0, float(retry_hdr) if retry_hdr.replace(".", "", 1).isdigit() else 2.0)
                if attempt < MAX_BOUNDED_RETRIES:
                    time.sleep(wait_s)
                    continue
                return AIResponseEnvelope(
                    response_mode="UNAVAILABLE",
                    status="RATE_LIMITED",
                    model=chosen_model,
                    endpoint=cfg["chat_endpoint"],
                    error_message="Purdue GenAI Studio returned HTTP 429 (20 req/min rate limit exceeded).",
                    manual_prompt_bundle=manual_bundle,
                )
            if resp.status_code in (502, 503, 504) and attempt < MAX_BOUNDED_RETRIES:
                time.sleep(min(2.0, 1.0 + attempt))
                continue
            resp.raise_for_status()
            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            parsed = extract_json_payload(content)
            return AIResponseEnvelope(
                response_mode="LIVE_API",
                status="OK" if parsed is not None else "PARSE_ERROR",
                model=chosen_model,
                endpoint=cfg["chat_endpoint"],
                raw_text=content,
                parsed_json=parsed,
                error_message=None if parsed is not None else "API reply could not be parsed as structured JSON.",
                latency_sec=round(resp.elapsed.total_seconds(), 3) if getattr(resp, "elapsed", None) else None,
                manual_prompt_bundle=manual_bundle,
            )
        except requests.Timeout:
            last_err = f"Purdue GenAI Studio request timed out after {timeout_sec}s."
            if attempt < MAX_BOUNDED_RETRIES:
                continue
            return AIResponseEnvelope(
                response_mode="UNAVAILABLE",
                status="TIMEOUT",
                model=chosen_model,
                endpoint=cfg["chat_endpoint"],
                error_message=last_err,
                manual_prompt_bundle=manual_bundle,
            )
        except (requests.RequestException, KeyError, IndexError, ValueError) as exc:
            last_err = f"Purdue GenAI Studio API call failed: {exc}"
            break

    return AIResponseEnvelope(
        response_mode="UNAVAILABLE",
        status="API_ERROR",
        model=chosen_model,
        endpoint=cfg["chat_endpoint"],
        error_message=last_err or "Purdue GenAI Studio API call failed.",
        manual_prompt_bundle=manual_bundle,
    )


def ingest_manual_protocol_response(
    raw_text: str,
    model_label: str = "manual-web-ui",
    manual_prompt_bundle: Optional[Dict[str, str]] = None,
) -> AIResponseEnvelope:
    """Wrap a user-pasted JSON response from Purdue GenAI Studio UI under MANUAL_PROTOCOL mode."""
    cfg = get_ai_config()
    parsed = extract_json_payload(raw_text)
    return AIResponseEnvelope(
        response_mode="MANUAL_PROTOCOL",
        status="OK" if parsed is not None else "PARSE_ERROR",
        model=model_label,
        endpoint=cfg["chat_endpoint"],
        raw_text=raw_text,
        parsed_json=parsed,
        error_message=None if parsed is not None else "Pasted manual response is not valid JSON.",
        manual_prompt_bundle=manual_prompt_bundle or {},
    )
