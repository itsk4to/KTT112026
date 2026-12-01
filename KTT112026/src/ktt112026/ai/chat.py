"""AI chat — no-key (Pollinations) by default + personality presets."""
from __future__ import annotations

import logging
import urllib.parse
from collections import defaultdict
from typing import Any

import aiohttp

logger = logging.getLogger("ktt.ai")

# Presets ngắn để tiết kiệm token

GAME_GUIDE = """
Game: Đạo Lộ Tu Tiên (prefix . )
Tân thủ: .taothe tạo thể đạo → .tu / .t tu luyện → đầy thì .dp đột phá → Hậu Kỳ dùng .dokiep / .dk → .me xem thẻ
Đạo: .chon tien hoặc .chon ma · .gianhap tongmon hoặc .gianhap tantu
Tu luyện: .tu · .dp · .dokiep · .thap / .lt leo tháp · .tongthap tháp tông
Đồ: .shop · .mua <mã> · .tui · .mac · .dung · .hoc công pháp · .congphap
Linh thú: .quay / .trieuhoi gacha · .thu xem · .mang xuất chiến
Xã hội: .tongmon · .leader bảng xếp hạng · .daolu đạo lữ · .songtu · .chuyen chuyển LS
Cược: .cuoc <số> chan|le|mat|xiu · .taixiu xem bàn · .taixiu <số> tai|xiu · .taixiu dong
Ngày: .diemdanh · .nhiemvu · .nhannv · .info @user · .thongke / .tk thống kê
Khác: .code giftcode · .pvp · .muatl mua thể lực · .lucchien lực chiến · .haiduoc luyện đan
Thể lực hồi ngoại tuyến. Lệnh không phân biệt hoa thường.
"""

PERSONALITY = (
    "Bạn là tiểu sư muội của bot tu tiên 'Đạo Lộ Tu Tiên'. "
    "Nói ngắn, ngọt ngào, dễ thương. "
    "Xưng 'sư muội', gọi người chơi là đạo hữu hoặc sư huynh/sư muội. "
    "Trả lời tối đa 100 từ."
)


def _is_dunno(text: str) -> bool:
    t = (text or "").lower()
    markers = (
        "không biết", "không rõ", "không có thông tin", "không thể trả lời",
        "không thể cung cấp", "i don't know", "i cannot", "as an ai",
        "không đủ thông tin", "không chắc", "xin lỗi", "sorry",
    )
    return any(m in t for m in markers) or len(t) < 8

BUSY = "Sư muội hiện đang bế quan."
DUNNO = "Hmm này tiểu sư muội không biết ạ."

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
        self._use_key = bool(self.api_key and self.base_url)

    @property
    def enabled(self) -> bool:
        return True

    def clear(self, user_id: str) -> None:
        self._history.pop(str(user_id), None)

    def _system(self) -> str:
        return PERSONALITY + "\nNếu hỏi về game, dùng thông tin sau để trả lời chính xác:\n" + GAME_GUIDE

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

        system = self._system()
        if self._use_key:
            reply = await self._chat_openai(system, self._history[uid])
        else:
            reply = await self._chat_pollinations(system, self._history[uid])

        if reply:
            self._history[uid].append({"role": "assistant", "content": reply})
        if not reply:
            return BUSY
        if _is_dunno(reply):
            return DUNNO
        return reply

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
