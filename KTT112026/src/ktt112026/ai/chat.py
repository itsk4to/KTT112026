"""AI chat — local game answers + optional external AI."""
from __future__ import annotations

import logging
import re
import urllib.parse
from collections import defaultdict
from typing import Any

import aiohttp

logger = logging.getLogger("ktt.ai")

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
    "Bạn đang nhập vai tiểu sư muội trong thế giới tu tiên 'Đạo Lộ Tu Tiên'. "
    "Luôn ở trong vai: xưng 'sư muội', gọi người đối thoại là đạo hữu hoặc sư huynh. "
    "Giọng ngọt, nhẹ, hơi e thẹn, có cảm xúc. "
    "Trò chuyện tự nhiên như đang nói chuyện thật, không liệt kê máy móc. "
    "Nếu hỏi về game thì trả lời trong vai, kèm lệnh đúng. "
    "Không phá vai, không nói mình là AI. "
    "Trả lời 1-3 câu, tối đa 90 từ."
)

BUSY = "Sư muội hiện đang bế quan."
DUNNO = "Hmm này tiểu sư muội không biết ạ."
MAX_HISTORY = 4

# Keyword → câu trả lời game (không cần AI ngoài)
_LOCAL: list[tuple[tuple[str, ...], str]] = [
    (("taothe", "tạo", "bắt đầu", "tân thủ", "mới chơi"),
     "Sư muội chỉ đạo hữu: gõ `.taothe` để tạo thể đạo, rồi `.tu` để bắt đầu tu luyện nha."),
    (("tu", "tu luyện", "tuluyen"),
     "Muốn tu luyện thì gõ `.tu` hoặc `.tu 5`. Thanh đầy rồi thì `.dp` đột phá nhé đạo hữu."),
    (("dokiep", "độ kiếp", "dot pha", "đột phá"),
     "Đột phá tiểu kỳ dùng `.dp`. Đến Hậu Kỳ thì dùng `.dokiep` hoặc `.dk`."),
    (("shop", "mua", "cửa hàng"),
     "Cửa hàng: `.shop` xem đồ, `.mua <mã>` để mua. Xem túi bằng `.tui`."),
    (("thap", "tháp", "leo tháp"),
     "Leo tháp: `.thap` hoặc `.lt`. Tháp tông môn là `.tongthap`."),
    (("taixiu", "tài xỉu", "cược", "cuoc"),
     "Cá cược: `.cuoc <số> chan|le|mat|xiu`. Tài Xỉu: `.taixiu` xem bàn, `.taixiu 500 tai` đặt, `.taixiu dong` đóng."),
    (("thongke", "thống kê", "stats"),
     "Xem thống kê: `.thongke` hoặc `.tk`. Xem người khác: `.thongke @user`."),
    (("diemdanh", "điểm danh", "daily"),
     "Điểm danh mỗi ngày bằng `.diemdanh` nha đạo hữu."),
    (("tongmon", "tông môn", "sect"),
     "Tông môn: `.tongmon`. Gia nhập: `.gianhap tongmon` hoặc `.gianhap tantu`."),
    (("chon", "tiên", "ma", "đạo"),
     "Chọn đạo: `.chon tien` hoặc `.chon ma`."),
    (("quay", "gacha", "linh thú", "pet"),
     "Linh thú: `.quay` hoặc `.trieuhoi` để quay, `.thu` xem, `.mang` xuất chiến."),
    (("help", "hướng dẫn", "lệnh", "lenh"),
     "Sư muội kể ngắn thôi: `.taothe` rồi `.tu`, đầy thì `.dp` hoặc `.dokiep`. Cần đồ thì `.shop`, leo tháp `.thap`, xem bản thân `.thongke`."),
    (("me", "thẻ", "profile"),
     "Xem thẻ của mình: `.me`. Xem người khác: `.info @user`."),
]


def _local_answer(message: str) -> str | None:
    t = message.lower()
    for keys, answer in _LOCAL:
        if any(k in t for k in keys):
            return answer
    return None


def _is_dunno(text: str) -> bool:
    t = (text or "").lower()
    markers = (
        "i don't know",
        "i cannot",
        "as an ai",
        "không có thông tin",
        "không thể trả lời",
    )
    return any(m in t for m in markers)


class AIChatService:
    def __init__(
        self,
        api_key: str = "",
        base_url: str = "",
        model: str = "",
        timeout: float = 25.0,
    ) -> None:
        self.api_key = (api_key or "").strip()
        self.base_url = (base_url or "").rstrip("/")
        self.model = (model or "").strip()
        self.timeout = timeout
        self._history: dict[str, list[dict[str, str]]] = defaultdict(list)
        self._use_key = bool(self.api_key and self.base_url)

    def clear(self, user_id: str) -> None:
        self._history.pop(str(user_id), None)

    def _system(self) -> str:
        return PERSONALITY + "\nThông tin game:\n" + GAME_GUIDE

    async def chat(self, user_id: str, message: str) -> str:
        message = (message or "").strip()
        if not message:
            return "Nói gì đó đi đạo hữu."
        if len(message) > 400:
            message = message[:400]

        # Game questions always answered locally — không phụ thuộc AI ngoài
        local = _local_answer(message)
        if local:
            return local

        uid = str(user_id)
        history = self._history[uid]
        history.append({"role": "user", "content": message})
        if len(history) > MAX_HISTORY * 2:
            self._history[uid] = history[-MAX_HISTORY * 2 :]

        system = self._system()
        if self._use_key:
            reply = await self._chat_openai(system, self._history[uid])
        else:
            reply = await self._chat_free(system, self._history[uid])

        if not reply:
            # Không gọi được AI ngoài → vẫn trả lời nhẹ, không kẹt bế quan với câu game
            return "Sư muội nghe đạo hữu rồi, nhưng ngoài chuyện game thì sư muội đang bế quan một chút."

        self._history[uid].append({"role": "assistant", "content": reply})
        if _is_dunno(reply):
            return DUNNO
        return reply

    async def _chat_free(self, system: str, history: list[dict[str, str]]) -> str:
        """Try a few free endpoints. Any failure falls through."""
        prompt = history[-1]["content"]
        # 1) classic GET
        try:
            full = f"{system}\n\nNgười chơi: {prompt}\nTrả lời ngắn:"
            url = "https://text.pollinations.ai/" + urllib.parse.quote(full[:800])
            timeout = aiohttp.ClientTimeout(total=self.timeout)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.get(url) as resp:
                    if resp.status == 200:
                        text = (await resp.text()).strip()
                        if text and "error" not in text.lower()[:40] and len(text) > 5:
                            return text[:800]
        except Exception as exc:
            logger.warning("free GET failed: %s", exc)

        # 2) openai-compatible classic
        try:
            url = "https://text.pollinations.ai/openai/chat/completions"
            payload = {
                "model": "openai",
                "messages": [{"role": "system", "content": system}] + history,
            }
            timeout = aiohttp.ClientTimeout(total=self.timeout)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(url, json=payload) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        text = data["choices"][0]["message"]["content"].strip()
                        if text:
                            return text[:800]
        except Exception as exc:
            logger.warning("free openai failed: %s", exc)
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
            "max_tokens": 180,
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
