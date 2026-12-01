"""Trí nhớ theo kênh + giới hạn tốc độ (bảo vệ hạn mức của gói miễn phí)."""
from __future__ import annotations

import re
import time
from collections import defaultdict, deque


class ChatMemory:
    def __init__(self, max_messages: int = 10, max_chars: int = 6000) -> None:
        self.max_messages = max_messages
        self.max_chars = max_chars
        self._h: dict[int, deque[dict[str, str]]] = defaultdict(deque)

    def add(self, channel_id: int, role: str, content: str) -> None:
        if self.max_messages <= 0:
            return
        h = self._h[channel_id]
        h.append({"role": role, "content": content})
        while len(h) > self.max_messages or sum(len(m["content"]) for m in h) > self.max_chars:
            if len(h) <= 1:
                break
            h.popleft()
        while h and h[0]["role"] != "user":  # luôn bắt đầu bằng lượt của người dùng
            h.popleft()

    def history(self, channel_id: int) -> list[dict[str, str]]:
        return [dict(m) for m in self._h.get(channel_id, ())]

    def reset(self, channel_id: int) -> None:
        self._h.pop(channel_id, None)


class RateGuard:
    """Cooldown giữa hai câu + giới hạn số câu mỗi ngày cho từng người."""

    def __init__(self, cooldown: float, daily_limit: int) -> None:
        self.cooldown = cooldown
        self.daily_limit = daily_limit
        self._last: dict[int, float] = {}
        self._day: dict[int, tuple[int, int]] = {}  # user -> (ngày, số lần)

    def acquire(self, user_id: int, now: float | None = None) -> str | None:
        """None = cho phép (và ghi nhận). Chuỗi = lý do từ chối."""
        now = time.time() if now is None else now
        wait = self.cooldown - (now - self._last.get(user_id, -1e12))
        if wait > 0:
            return f"⏳ Chậm lại một chút, thử lại sau {wait:.0f}s nhé."
        day = int(now // 86400)
        d, n = self._day.get(user_id, (day, 0))
        if d != day:
            d, n = day, 0
        if n >= self.daily_limit:
            return f"📵 Bạn đã dùng hết {self.daily_limit} câu hỏi AI hôm nay, mai quay lại nhé."
        self._last[user_id] = now
        self._day[user_id] = (d, n + 1)
        return None


_MENTION_RE = re.compile(r"@(everyone|here)", re.IGNORECASE)


def sanitize(text: str) -> str:
    """Chặn ping @everyone/@here do AI tạo ra."""
    return _MENTION_RE.sub(lambda m: "@\u200b" + m.group(1), text)


def chunk(text: str, limit: int = 1900) -> list[str]:
    """Cắt theo giới hạn 2000 ký tự của Discord, ưu tiên ngắt ở xuống dòng/khoảng trắng."""
    text = text.strip()
    out: list[str] = []
    while len(text) > limit:
        cut = text.rfind("\n", 0, limit)
        if cut < limit // 2:
            cut = text.rfind(" ", 0, limit)
        if cut < limit // 2:
            cut = limit
        out.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    if text:
        out.append(text)
    return out
