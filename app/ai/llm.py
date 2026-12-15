"""LLM client: Groq first, OpenRouter/Gemini as backup, both through the openai SDK."""
import logging
import os

from openai import OpenAI

log = logging.getLogger(__name__)

_KEYS = ["AI_API_KEY", "AI_BASE_URL", "AI_MODEL",
         "AI_BACKUP_API_KEY", "AI_BACKUP_BASE_URL", "AI_BACKUP_MODEL"]


def _load_settings() -> dict:
    """Read from app.config if it exists (module constants or a `settings` object), else .env/os.environ."""
    cfg = {}
    try:
        from app import config
        src = getattr(config, "settings", config)
        cfg = {k: getattr(src, k, None) or getattr(config, k, None) for k in _KEYS}
    except ImportError:
        pass
    if not all(cfg.get(k) for k in _KEYS):
        try:
            from dotenv import load_dotenv
            load_dotenv()
        except ImportError:
            pass
        for k in _KEYS:
            cfg[k] = cfg.get(k) or os.environ.get(k, "")
    return cfg


_cfg = _load_settings()

PROVIDERS = [
    {"name": "primary", "api_key": _cfg["AI_API_KEY"], "base_url": _cfg["AI_BASE_URL"], "model": _cfg["AI_MODEL"]},
    {"name": "backup", "api_key": _cfg["AI_BACKUP_API_KEY"], "base_url": _cfg["AI_BACKUP_BASE_URL"], "model": _cfg["AI_BACKUP_MODEL"]},
]


class AIDown(Exception):
    """Both providers failed or none is configured."""


def call_llm(messages, tools):
    """Try primary, then backup. Returns the raw ChatCompletion response."""
    for p in PROVIDERS:
        if not p["api_key"]:
            continue
        try:
            # max_retries=0: fail over to the backup at once instead of retrying a dead provider
            client = OpenAI(api_key=p["api_key"], base_url=p["base_url"] or None, max_retries=0)
            kwargs = {"model": p["model"], "messages": messages, "timeout": 20}
            if tools:
                kwargs.update(tools=tools, tool_choice="auto")
            return client.chat.completions.create(**kwargs)
        except Exception as e:  # noqa: BLE001 - any provider failure means try the next one
            log.warning("LLM provider %s failed: %s: %s", p["name"], type(e).__name__, e)
    raise AIDown()
