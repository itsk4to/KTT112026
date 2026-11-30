"""AI chat — no-key (Pollinations) by default + personality presets."""
from __future__ import annotations

import logging
import urllib.parse
from collections import defaultdict
from typing import Any

import aiohttp

logger = logging.getLogger("ktt.ai")

# Presets ngắn để tiết kiệm token
PERSONALITIES: dict[str, str] = {
    "dao": (
        "Bạn là đạo hữu của bot tu tiên 'Đạo Lộ Tu Tiên'. "
        "Nói ngắn, lịch sự, hơi cổ phong. "
        "Gợi ý lệnh .tu .me .thongke khi phù hợp."
    ),
    "vui": (
        "Bạn là bạn thân vui tính của người chơi. "
        "Trả lời ngắn, hài hước nhẹ, thân mật. "
        "Không dài dòng."
    ),
    "nghiem": (
        "Bạn là sư phụ nghiêm túc. "
        "Trả lời ngắn, rõ ràng, thẳng thắn. "
        "Ít đùa."
    ),
    "em": (
        "Bạn là tiểu sư muội dễ thương. "
        "Nói ngắn, ngọt ngào, dùng 'đạo hữu' hoặc 'sư huynh/muội'. "
        "Không quá 100 từ."
    ),
    "mac": (
        "Bạn là trợ lý bình thường. "
        "Trả lời ngắn gọn, trung tính, tiếng Việt."
    ),
}

DEFAULT_PERSONALITY = "em"
MAX_HISTORY = 4


class AIChatService:
    def __init__(
        self,
        api_key: str = "",
        base_url: str = "",
        model: str = "",
        timeout: float = 40.0,
    ) -> None:
        self.api_key = (api_key or "").strip()
        self.base_url = (base_url or "").rstrip("/")
        self.model = (model or "").strip()
        self.timeout = timeout
        self._history: dict[str, list[dict[str, str]]] = defaultdict(list)
        self._persona: dict[str, str] = {}  # user_id -> key
        self._use_key = bool(self.api_key and self.base_url)

    @property
    def enabled(self) -> bool:
        return True

    def list_personas(self) -> list[str]:
        return list(PERSONALITIES.keys())

    def get_persona(self, user_id: str) -> str:
        return self._persona.get(str(user_id), DEFAULT_PERSONALITY)

    def set_persona(self, user_id: str, key: str) -> bool:
        key = (key or "").strip().lower()
        if key not in PERSONALITIES:
            return False
        self._persona[str(user_id)] = key
        return True

    def clear(self, user_id: str) -> None:
        self._history.pop(str(user_id), None)

    def _system(self, user_id: str) -> str:
        key = self.get_persona(user_id)
        base = PERSONALITIES.get(key, PERSONALITIES[DEFAULT_PERSONALITY])
        return base + " Trả lời tối đa 100 từ."

    async def chat(self, user_id: str, message: str) -> str:
        message = (message or "").strip()
        if not message:
            return "Nói gì đó đi đạo hữu."
        if len(message) > 500:
            message = message[:500]

        uid = str(user_id)
        history = self._history[uid]
        history.append({"role": "user", "content": message})
        if len(history) > MAX_HISTORY * 2:
            self._history[uid] = history[-MAX_HISTORY * 2 :]

        system = self._system(uid)
        if self._use_key:
            reply = await self._chat_openai(system, self._history[uid])
        else:
            reply = await self._chat_pollinations(system, self._history[uid])

        if reply:
            self._history[uid].append({"role": "assistant", "content": reply})
        return reply or "AI không trả lời được. Thử lại sau."

    async def _chat_pollinations(self, system: str, history: list[dict[str, str]]) -> str:
        messages = [{"role": "system", "content": system}] + history
        url = "https://text.pollinations.ai/"
        payload = {
            "messages": messages,
            "model": "openai",
            "temperature": 0.7,
        }
        try:
            timeout = aiohttp.ClientTimeout(total=self.timeout)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(url, json=payload) as resp:
                    if resp.status != 200:
                        return await self._chat_pollinations_get(system, history[-1]["content"])
                    text = (await resp.text()).strip()
                    return text[:1200] if text else ""
        except Exception as exc:
            logger.warning("Pollinations POST failed: %s", exc)
            return await self._chat_pollinations_get(system, history[-1]["content"])

    async def _chat_pollinations_get(self, system: str, prompt: str) -> str:
        full = f"{system}\n\nNgười chơi: {prompt}\nTrả lời:"
        url = "https://text.pollinations.ai/" + urllib.parse.quote(full)
        try:
            timeout = aiohttp.ClientTimeout(total=self.timeout)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.get(url) as resp:
                    if resp.status != 200:
                        return ""
                    return (await resp.text()).strip()[:1200]
        except Exception as exc:
            logger.warning("Pollinations GET failed: %s", exc)
            return ""

    async def _chat_openai(self, system: str, history: list[dict[str, str]]) -> str:
        messages = [{"role": "system", "content": system}] + history
        url = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload: dict[str, Any] = {
            "model": self.model or "llama-3.3-70b-versatile",
            "messages": messages,
            "temperature": 0.7,
            "max_tokens": 220,
        }
        try:
            timeout = aiohttp.ClientTimeout(total=self.timeout)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(url, headers=headers, json=payload) as resp:
                    if resp.status != 200:
                        logger.warning("AI key error %s", resp.status)
                        return ""
                    data = await resp.json()
                    return data["choices"][0]["message"]["content"].strip()
        except Exception as exc:
            logger.warning("OpenAI-compatible failed: %s", exc)
            return ""
