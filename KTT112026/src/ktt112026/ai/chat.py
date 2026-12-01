"""AI chat — local game answers + optional external AI."""
from __future__ import annotations

import logging
import os
import unicodedata
import urllib.parse
from dataclasses import replace

from ktt112026.ai.aiconfig import AIConfig
from ktt112026.ai.client import AIError, ChatClient
from ktt112026.ai.guards import ChatMemory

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
    "Giữ vai thật tự nhiên; chỉ khi ai đó hỏi nghiêm túc 'bạn có phải AI/bot không' thì thành thật thừa nhận (vẫn giọng sư muội). "
    "Không yêu cầu hay lưu mật khẩu, mã thẻ, token. Không ping @everyone/@here. "
    "Trả lời 1-3 câu, tối đa 90 từ."
)

BUSY = "Sư muội hiện đang bế quan."
DUNNO = "Hmm này tiểu sư muội không biết ạ."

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


def _norm(text: str) -> str:
    """Bỏ dấu, thường hoá, chỉ giữ chữ-số; các từ cách nhau một khoảng trắng."""
    t = unicodedata.normalize("NFD", (text or "").lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn").replace("đ", "d")
    return " ".join("".join(c if c.isalnum() else " " for c in t).split())


# Từ khoá quá ngắn/đa nghĩa: chỉ coi là câu hỏi game khi câu ngắn hoặc có dấu hiệu đang hỏi cách làm.
_GENERIC = {"tu", "ma", "me", "mua", "chon", "quay", "pet", "tien", "dao", "the"}
_CUES = (" lenh ", " cach ", " lam sao ", " the nao ", " huong dan ", " dung ", " o dau ", " sao ", " gi ")


def _local_answer(message: str) -> str | None:
    """Trả lời lệnh game bằng từ khoá. So khớp theo TỪ nguyên vẹn (không còn dính 'game'→'me', 'tuyệt'→'tu')."""
    words = _norm(message)
    text = f" {words} "
    n_words = len(words.split())
    cue = any(c in text for c in _CUES)
    for keys, answer in _LOCAL:
        for k in keys:
            nk = _norm(k)
            if f" {nk} " not in text:
                continue
            if nk in _GENERIC and n_words > 3 and not cue:
                continue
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
        env: dict | None = None,
        post=None,
    ) -> None:
        cfg = AIConfig.from_env(env if env is not None else os.environ)
        self.cfg = replace(
            cfg,
            api_key=(api_key or cfg.api_key).strip(),
            base_url=(base_url or cfg.base_url).strip().rstrip("/"),
            model=(model or cfg.model).strip(),
            timeout=timeout or cfg.timeout,
        )
        self.timeout = self.cfg.timeout
        self.client = ChatClient(self.cfg, post=post)
        self.memory = ChatMemory(max_messages=max(2, self.cfg.history), max_chars=4000)
        self._use_key = self.cfg.enabled

    # tương thích mã cũ
    @property
    def api_key(self) -> str:
        return self.cfg.api_key

    def clear(self, user_id: str) -> None:
        self.memory.reset(int(user_id))

    def _system(self) -> str:
        return self.cfg.system_prompt or (PERSONALITY + "\nThông tin game:\n" + GAME_GUIDE)

    def status(self) -> str:
        """Tóm tắt cấu hình cho admin — KHÔNG bao giờ in key."""
        return (
            f"nhà cung cấp: `{self.cfg.provider or '?'}` · model: `{self.cfg.model}`\n"
            f"endpoint: `{self.cfg.base_url}`\n"
            f"key: {'✅ đã đặt' if self.cfg.api_key else '❌ chưa đặt (đang dùng AI miễn phí không key, kém ổn định)'}"
        )

    async def diagnose(self) -> str:
        """Gọi thử một câu để admin biết key/model có chạy không."""
        if not self._use_key:
            return "❌ Chưa đặt `AI_API_KEY` — bot chỉ dùng AI miễn phí không key (không ổn định)."
        try:
            text = await self.client.complete([{"role": "user", "content": "Trả lời đúng một chữ: OK"}])
            return f"✅ AI hoạt động. Phản hồi thử: {text[:60]}"
        except AIError as exc:
            return f"❌ {exc.user_message}"

    async def chat(self, user_id: str, message: str) -> str:
        message = (message or "").strip()
        if not message:
            return "Nói gì đó đi đạo hữu."
        message = message[: self.cfg.max_input_chars]

        # Câu hỏi lệnh game (rõ ràng) trả lời cục bộ — không tốn lượt AI
        local = _local_answer(message)
        if local:
            return local

        uid = int(user_id)
        messages = (
            [{"role": "system", "content": self._system()}]
            + self.memory.history(uid)
            + [{"role": "user", "content": message}]
        )
        reply = ""
        if self._use_key:
            try:
                reply = await self.client.complete(messages)
            except AIError as exc:
                logger.warning("AI key path failed: %s", exc.user_message)
                if exc.public:
                    return exc.user_message
        if not reply:
            reply = await self._chat_free(messages[0]["content"], messages[1:])
        if not reply:
            return BUSY

        self.memory.add(uid, "user", message)
        self.memory.add(uid, "assistant", reply)
        if _is_dunno(reply):
            return DUNNO
        return reply

    async def _chat_free(self, system: str, history: list[dict[str, str]]) -> str:
        """AI miễn phí không cần key (Pollinations). Mọi lỗi → trả '' để dùng câu dự phòng."""
        import aiohttp  # import trễ: chỉ cần khi không có key

        prompt = history[-1]["content"]
        timeout = aiohttp.ClientTimeout(total=self.timeout)
        try:
            url = "https://text.pollinations.ai/openai/chat/completions"
            payload = {"model": "openai", "messages": [{"role": "system", "content": system}] + history}
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(url, json=payload) as resp:
                    if resp.status == 200:
                        data = await resp.json(content_type=None)
                        text = data["choices"][0]["message"]["content"].strip()
                        if text:
                            return text[:800]
        except Exception as exc:  # noqa: BLE001
            logger.warning("free openai failed: %s", type(exc).__name__)
        try:
            full = f"{system}\n\nNgười chơi: {prompt}\nTrả lời ngắn:"
            url = "https://text.pollinations.ai/" + urllib.parse.quote(full[:800])
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.get(url) as resp:
                    if resp.status == 200:
                        text = (await resp.text()).strip()
                        if text and "error" not in text.lower()[:40] and len(text) > 5:
                            return text[:800]
        except Exception as exc:  # noqa: BLE001
            logger.warning("free GET failed: %s", type(exc).__name__)
        return ""
