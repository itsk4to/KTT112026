"""Cấu hình AI chat — đọc từ biến môi trường (không bao giờ ghi token vào code)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

# Mọi nhà cung cấp có endpoint kiểu OpenAI (/chat/completions) đều dùng được.
# Tên model miễn phí thay đổi theo thời gian — hãy kiểm tra trang của nhà cung cấp, đổi bằng AI_MODEL.
PRESETS: dict[str, tuple[str, str]] = {
    "groq": ("https://api.groq.com/openai/v1", "llama-3.3-70b-versatile"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "gemini-2.0-flash"),
    "openrouter": ("https://openrouter.ai/api/v1", "meta-llama/llama-3.3-70b-instruct:free"),
}

def _num(env: Mapping[str, str], key: str, default: float, lo: float, hi: float) -> float:
    try:
        v = float((env.get(key) or "").strip())
    except ValueError:
        return default
    return v if lo <= v <= hi else default


@dataclass(frozen=True, slots=True)
class AIConfig:
    api_key: str = ""
    base_url: str = ""
    model: str = ""
    system_prompt: str = ""  # đặt AI_SYSTEM_PROMPT để thay hẳn persona mặc định
    max_tokens: int = 300
    temperature: float = 0.7
    history: int = 10          # số tin nhắn nhớ mỗi kênh
    cooldown: float = 4.0      # giây giữa hai câu hỏi của một người
    daily_limit: int = 100     # số câu / người / ngày (bảo vệ hạn mức miễn phí)
    timeout: float = 30.0
    max_input_chars: int = 1500
    provider: str = ""

    @property
    def enabled(self) -> bool:
        return bool(self.api_key and self.base_url and self.model)

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "AIConfig":
        provider = (env.get("AI_PROVIDER") or "groq").strip().lower()
        p_url, p_model = PRESETS.get(provider, ("", ""))
        base = (env.get("AI_BASE_URL") or p_url).strip().rstrip("/")
        model = (env.get("AI_MODEL") or p_model).strip()
        return cls(
            api_key=(env.get("AI_API_KEY") or "").strip(),
            base_url=base,
            model=model,
            system_prompt=(env.get("AI_SYSTEM_PROMPT") or "").strip(),
            max_tokens=int(_num(env, "AI_MAX_TOKENS", 300, 16, 4000)),
            temperature=_num(env, "AI_TEMPERATURE", 0.7, 0.0, 2.0),
            history=int(_num(env, "AI_HISTORY", 10, 0, 40)),
            cooldown=_num(env, "AI_COOLDOWN", 4.0, 0.0, 600.0),
            daily_limit=int(_num(env, "AI_DAILY_LIMIT", 100, 1, 100000)),
            timeout=_num(env, "AI_TIMEOUT", 30.0, 5.0, 120.0),
            provider=provider,
        )
