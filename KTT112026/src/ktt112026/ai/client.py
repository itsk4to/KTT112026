"""Client gọi API chat kiểu OpenAI (Groq / Gemini / OpenRouter / ...). Dùng aiohttp (đã đi kèm discord.py)."""
from __future__ import annotations

import asyncio
import logging
import re
from typing import Any, Awaitable, Callable

from .aiconfig import AIConfig

logger = logging.getLogger(__name__)

PostFn = Callable[[str, dict[str, str], dict[str, Any], float], Awaitable[tuple[int, Any]]]
_THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)


class AIError(Exception):
    """Lỗi có sẵn câu tiếng Việt để hiện cho người dùng (không chứa token)."""

    def __init__(self, user_message: str, *, public: bool = True) -> None:
        super().__init__(user_message)
        self.user_message = user_message
        self.public = public  # False = lỗi cấu hình (key/model): chỉ admin cần biết


async def _default_post(url: str, headers: dict[str, str], payload: dict[str, Any], timeout: float) -> tuple[int, Any]:
    import aiohttp

    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout)) as session:
        async with session.post(url, headers=headers, json=payload) as resp:
            try:
                data = await resp.json(content_type=None)
            except Exception:  # noqa: BLE001 - body không phải JSON
                data = {"error": {"message": (await resp.text())[:200]}}
            return resp.status, data


def _provider_message(data: Any) -> str:
    try:
        err = data["error"] if isinstance(data, dict) else None
        if isinstance(err, dict):
            return str(err.get("message", ""))[:200]
        if isinstance(err, str):
            return err[:200]
    except Exception:  # noqa: BLE001
        pass
    return ""


class ChatClient:
    def __init__(self, cfg: AIConfig, post: PostFn | None = None) -> None:
        self.cfg = cfg
        self._post = post or _default_post

    async def complete(self, messages: list[dict[str, str]]) -> str:
        cfg = self.cfg
        if not cfg.enabled:
            raise AIError("AI chưa được cấu hình (thiếu AI_API_KEY).", public=False)
        payload = {
            "model": cfg.model,
            "messages": messages,
            "max_tokens": cfg.max_tokens,
            "temperature": cfg.temperature,
        }
        headers = {"Authorization": f"Bearer {cfg.api_key}", "Content-Type": "application/json"}
        try:
            status, data = await self._post(f"{cfg.base_url}/chat/completions", headers, payload, cfg.timeout)
        except asyncio.TimeoutError:
            raise AIError("⏳ AI phản hồi quá lâu, thử lại sau nhé.") from None
        except Exception as exc:  # noqa: BLE001 - lỗi mạng; không log headers (có token)
            logger.warning("AI network error: %s", type(exc).__name__)
            raise AIError("🔌 Không kết nối được tới dịch vụ AI, thử lại sau nhé.") from None

        if status != 200:
            logger.warning("AI provider HTTP %s: %s", status, _provider_message(data))
            if status in (401, 403):
                raise AIError("🔑 Key AI không hợp lệ hoặc đã hết hạn — kiểm tra `AI_API_KEY`.", public=False)
            if status == 404:
                raise AIError("🤖 Model AI không tồn tại — kiểm tra `AI_MODEL` / `AI_BASE_URL`.", public=False)
            if status == 429:
                raise AIError("🚦 AI đang quá tải hoặc hết lượt miễn phí, thử lại sau ít phút nhé.")
            if status >= 500:
                raise AIError("🛠️ Dịch vụ AI đang gặp sự cố, thử lại sau nhé.")
            raise AIError("⚠️ AI không xử lý được yêu cầu này.")
        try:
            text = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise AIError("⚠️ AI trả về dữ liệu không hợp lệ.") from None
        text = _THINK_RE.sub("", text or "").strip()
        if not text:
            raise AIError("🤔 AI chưa nghĩ ra câu trả lời, bạn hỏi lại giúp mình nhé.")
        return text
