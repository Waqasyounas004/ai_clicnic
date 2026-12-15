"""LLM client: Groq first, OpenRouter/Gemini as backup, both through the openai SDK.

Settings come from env vars (backend/.env locally, Project Settings on Vercel):
AI_API_KEY, AI_BASE_URL, AI_MODEL, AI_BACKUP_API_KEY, AI_BACKUP_BASE_URL, AI_BACKUP_MODEL.
Every failure is printed to stderr (class, status, message) so it shows up in Vercel's logs.
"""
import os
import sys
from pathlib import Path

from openai import OpenAI

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parents[2] / ".env")   # backend/.env; missing file is fine
except ImportError:
    pass

TIMEOUT = 20


def _env(name: str) -> str:
    """Env value without stray whitespace or surrounding quotes."""
    return os.environ.get(name, "").strip().strip('"').strip("'").strip()


PROVIDERS = [
    {"name": "primary", "api_key": _env("AI_API_KEY"), "base_url": _env("AI_BASE_URL"), "model": _env("AI_MODEL")},
    {"name": "backup", "api_key": _env("AI_BACKUP_API_KEY"), "base_url": _env("AI_BACKUP_BASE_URL"),
     "model": _env("AI_BACKUP_MODEL")},
]


def _say(msg: str) -> None:
    print(f"[llm] {msg}", file=sys.stderr, flush=True)


for _p in PROVIDERS:
    if _p["api_key"] and not _p["model"]:
        _say(f"{_p['name']}: API key is set but the model env var is empty")
if not any(p["api_key"] for p in PROVIDERS):
    _say("no AI provider configured: AI_API_KEY and AI_BACKUP_API_KEY are both empty")


class AIDown(Exception):
    """Both providers failed or none is configured."""


def _describe(e: Exception) -> str:
    status = getattr(e, "status_code", None)
    return f"{type(e).__name__}{f' {status}' if status else ''}: {str(e)[:400]}"


def _is_tool_use_failed(e: Exception) -> bool:
    """Groq 400: the model wrote a malformed tool call. Usually works on a second try."""
    return getattr(e, "status_code", None) == 400 and "tool_use_failed" in str(e)


def call_llm(messages, tools):
    """Try primary, then backup. Returns the raw ChatCompletion response; raises AIDown if all fail."""
    reasons = []
    for p in PROVIDERS:
        if not p["api_key"]:
            reasons.append(f"{p['name']}: no API key")
            continue
        # max_retries=0: fail over quickly instead of the SDK retrying a dead provider
        client = OpenAI(api_key=p["api_key"], base_url=p["base_url"] or None, max_retries=0)
        kwargs = {"model": p["model"], "messages": messages, "timeout": TIMEOUT}
        if tools:
            kwargs.update(tools=tools, tool_choice="auto")
        for attempt in (1, 2):
            try:
                return client.chat.completions.create(**kwargs)
            except Exception as e:  # noqa: BLE001 - any provider failure: log it, maybe retry, then next provider
                _say(f"{p['name']} ({p['model']}) attempt {attempt} failed: {_describe(e)}")
                if attempt == 1 and _is_tool_use_failed(e):
                    continue          # one retry on the same provider
                reasons.append(f"{p['name']}: {_describe(e)}")
                break
    raise AIDown("; ".join(reasons))
