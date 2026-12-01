"""Environment-backed application settings. No secrets are stored in source."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping


def _positive_int(env: Mapping[str, str], key: str, default: int, *, allow_zero: bool = False) -> int:
    raw = env.get(key, str(default)).strip()
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return default
    minimum = 0 if allow_zero else 1
    return value if value >= minimum else default


def _bool(env: Mapping[str, str], key: str, default: bool) -> bool:
    raw = env.get(key)
    if raw is None:
        return default
    value = raw.strip().lower()
    if value in {"1", "true", "yes", "on"}:
        return True
    if value in {"0", "false", "no", "off"}:
        return False
    return default



def _parse_id_list(raw: str) -> tuple[int, ...]:
    """Comma-separated Discord user IDs for /admin tutien."""
    out: list[int] = []
    for part in (raw or "").replace(" ", "").split(","):
        if not part:
            continue
        try:
            out.append(int(part))
        except ValueError:
            continue
    return tuple(out)


def _resolve_database_path(env: Mapping[str, str]) -> str:
    """Prefer explicit env; on Railway Volume use /data so redeploys never wipe players."""
    explicit = (env.get("KTT_DATABASE_PATH") or "").strip()
    if explicit:
        return explicit
    if Path("/data").is_dir():
        return "/data/ktt112026.db"
    return "data/ktt112026.db"


@dataclass(frozen=True, slots=True)
class Settings:
    discord_token: str
    command_prefix: str = "."
    voice_channel_id: int = 0
    voice_self_deaf: bool = True
    voice_keepalive_seconds: int = 45
    max_music_queue: int = 100
    max_tts_chars: int = 500
    log_level: str = "INFO"
    sync_commands_on_start: bool = True
    database_path: str = "data/ktt112026.db"
    admin_ids: tuple[int, ...] = ()
    ai_api_key: str = ""
    ai_base_url: str = "https://api.groq.com/openai/v1"
    ai_model: str = "llama-3.3-70b-versatile"
    ai_provider: str = "groq"
    ai_channel_ids: tuple[int, ...] = ()

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        source = os.environ if env is None else env
        prefix = source.get("KTT_COMMAND_PREFIX", ".").strip() or "."
        log_level = source.get("KTT_LOG_LEVEL", "INFO").strip().upper() or "INFO"
        if log_level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            log_level = "INFO"
        from ktt112026.ai.aiconfig import PRESETS

        ai_provider = (source.get("AI_PROVIDER", "") or "groq").strip().lower()
        preset_url, preset_model = PRESETS.get(ai_provider, PRESETS["groq"])
        ai_base = (source.get("AI_BASE_URL", "") or "").strip().rstrip("/") or preset_url
        ai_model = (source.get("AI_MODEL", "") or "").strip() or preset_model
        return cls(
            discord_token=source.get("DISCORD_TOKEN", "").strip(),
            command_prefix=prefix,
            voice_channel_id=_positive_int(source, "KTT_VOICE_CHANNEL_ID", 0, allow_zero=True),
            voice_self_deaf=_bool(source, "KTT_VOICE_SELF_DEAF", True),
            voice_keepalive_seconds=_positive_int(source, "KTT_VOICE_KEEPALIVE_SECONDS", 45),
            max_music_queue=_positive_int(source, "KTT_MAX_MUSIC_QUEUE", 100),
            max_tts_chars=_positive_int(source, "KTT_MAX_TTS_CHARS", 500),
            log_level=log_level,
            sync_commands_on_start=_bool(source, "KTT_SYNC_COMMANDS_ON_START", True),
            database_path=_resolve_database_path(source),
            admin_ids=_parse_id_list(source.get("KTT_ADMIN_IDS", "")),
            ai_api_key=source.get("AI_API_KEY", "").strip(),
            ai_base_url=ai_base,
            ai_model=ai_model,
            ai_provider=ai_provider,
            ai_channel_ids=_parse_id_list(source.get("AI_CHANNEL_IDS", "")),
        )
