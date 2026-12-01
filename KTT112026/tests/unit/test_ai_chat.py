"""AI chat: trả lời cục bộ theo từ nguyên vẹn, client OpenAI-compatible, giới hạn tốc độ, cấu hình."""
import asyncio

from ktt112026.ai.aiconfig import AIConfig
from ktt112026.ai.chat import AIChatService, BUSY, _local_answer
from ktt112026.ai.client import AIError, ChatClient
from ktt112026.ai.guards import ChatMemory, RateGuard, chunk, sanitize
from ktt112026.config import Settings

KEY = "sk-SECRET-123"


def run(coro):
    return asyncio.run(coro)


def _cfg(**k):
    base = dict(api_key=KEY, base_url="https://api.example/v1", model="m", timeout=5.0)
    base.update(k)
    return AIConfig(**base)


def _post(status=200, content="Xin chào đạo hữu!", calls=None, exc=None):
    async def post(url, headers, payload, timeout):
        if calls is not None:
            calls.append({"url": url, "headers": headers, "payload": payload})
        if exc:
            raise exc
        if status != 200:
            return status, {"error": {"message": "provider says no"}}
        return 200, {"choices": [{"message": {"content": content}}]}
    return post


def _svc(**post_kw):
    calls = post_kw.setdefault("calls", [])
    svc = AIChatService(api_key=KEY, base_url="https://api.example/v1", model="m", env={}, post=_post(**post_kw))
    return svc, calls


# ---------- trả lời lệnh game cục bộ ----------
def test_casual_chat_is_not_hijacked_by_substrings():
    # trước đây: "game"→"me", "tuyệt"→"tu", "mà"→"ma" → trả nhầm hướng dẫn lệnh
    for msg in ["game này hay quá", "tuyệt vời", "mệt quá đi mà", "bạn thích ăn gì",
                "hôm nay tôi mua đồ ăn rất nhiều ở chợ thật vui"]:
        assert _local_answer(msg) is None, msg


def test_game_questions_still_answered_locally():
    assert "`.taothe`" in _local_answer("tạo nhân vật thế nào")
    assert "`.tu`" in _local_answer("làm sao để tu luyện")
    assert "`.shop`" in _local_answer("shop bán gì")
    assert "`.dp`" in _local_answer("độ kiếp là gì")
    assert "`.diemdanh`" in _local_answer("điểm danh")


def test_local_answer_skips_ai_call():
    svc, calls = _svc()
    assert "`.shop`" in run(svc.chat("1", "shop"))
    assert calls == []


# ---------- client ----------
def test_client_success_sends_bearer_and_strips_think():
    calls = []
    c = ChatClient(_cfg(), post=_post(content="<think>nghĩ...</think>Chào bạn", calls=calls))
    assert run(c.complete([{"role": "user", "content": "hi"}])) == "Chào bạn"
    assert calls[0]["url"] == "https://api.example/v1/chat/completions"
    assert calls[0]["headers"]["Authorization"] == f"Bearer {KEY}"
    assert calls[0]["payload"]["model"] == "m"


def _err(post):
    try:
        run(ChatClient(_cfg(), post=post).complete([{"role": "user", "content": "x"}]))
    except AIError as exc:
        return exc
    raise AssertionError("expected AIError")


def test_client_error_mapping_and_visibility():
    e = _err(_post(status=401)); assert not e.public and "AI_API_KEY" in e.user_message
    e = _err(_post(status=404)); assert not e.public and "AI_MODEL" in e.user_message
    e = _err(_post(status=429)); assert e.public and "quá tải" in e.user_message
    e = _err(_post(status=503)); assert e.public
    e = _err(_post(exc=asyncio.TimeoutError())); assert e.public and "quá lâu" in e.user_message
    e = _err(_post(exc=ConnectionError("boom"))); assert e.public
    e = _err(_post(content="   ")); assert "chưa nghĩ ra" in e.user_message
    for status in (401, 404, 429, 503):
        assert KEY not in _err(_post(status=status)).user_message  # token không bao giờ lộ ra cho người dùng


def test_client_requires_config():
    try:
        run(ChatClient(AIConfig()).complete([]))
    except AIError as exc:
        assert not exc.public
    else:
        raise AssertionError


# ---------- service ----------
def test_chat_uses_ai_and_remembers_history():
    svc, calls = _svc(content="Sư muội khỏe ạ")
    assert run(svc.chat("7", "hôm nay bạn khỏe không")) == "Sư muội khỏe ạ"
    run(svc.chat("7", "kể chuyện vui đi"))
    msgs = calls[1]["payload"]["messages"]
    assert msgs[0]["role"] == "system" and "Đạo Lộ Tu Tiên" in msgs[0]["content"]
    assert [m["role"] for m in msgs[1:]] == ["user", "assistant", "user"]
    svc.clear("7")
    run(svc.chat("7", "chào"))
    assert len(calls[2]["payload"]["messages"]) == 2  # system + câu mới: lịch sử đã xoá


def test_public_error_shown_config_error_falls_back():
    svc, _ = _svc(status=429)
    assert "quá tải" in run(svc.chat("1", "bạn khỏe không"))
    svc, _ = _svc(status=401)

    async def no_free(system, history):
        return ""
    svc._chat_free = no_free  # AI miễn phí cũng không có → câu dự phòng, không lộ lỗi cấu hình
    assert run(svc.chat("1", "bạn khỏe không")) == BUSY

    async def free(system, history):
        return "Trả lời từ AI miễn phí"
    svc._chat_free = free  # key sai → vẫn trò chuyện được bằng AI miễn phí
    assert run(svc.chat("1", "bạn khỏe không")) == "Trả lời từ AI miễn phí"


def test_status_and_diagnose_never_leak_key():
    svc, _ = _svc()
    assert KEY not in svc.status() and "đã đặt" in svc.status()
    assert "✅" in run(svc.diagnose())
    bad, _ = _svc(status=401)
    out = run(bad.diagnose())
    assert out.startswith("❌") and KEY not in out
    nokey = AIChatService(env={})
    assert "chưa đặt" in nokey.status() and run(nokey.diagnose()).startswith("❌")


# ---------- guards ----------
def test_memory_trims_and_starts_with_user():
    m = ChatMemory(max_messages=4, max_chars=1000)
    for i in range(5):
        m.add(1, "user", f"u{i}"); m.add(1, "assistant", f"a{i}")
    h = m.history(1)
    assert len(h) <= 4 and h[0]["role"] == "user" and h[-1]["content"] == "a4"
    m.reset(1)
    assert m.history(1) == []


def test_rate_guard_cooldown_and_daily_cap():
    g = RateGuard(cooldown=5, daily_limit=2)
    assert g.acquire(1, now=1000.0) is None
    assert "Chậm lại" in g.acquire(1, now=1002.0)
    assert g.acquire(1, now=1006.0) is None
    assert "hết 2 câu" in g.acquire(1, now=1012.0)
    assert g.acquire(2, now=1012.0) is None  # người khác không bị ảnh hưởng
    assert g.acquire(1, now=1000.0 + 86400) is None  # sang ngày mới


def test_sanitize_and_chunk():
    assert "@everyone" not in sanitize("hi @everyone và @HERE") and "everyone" in sanitize("@everyone")
    parts = chunk("a " * 2000, 1900)
    assert len(parts) >= 2 and all(len(p) <= 1900 for p in parts)
    assert chunk("ngắn") == ["ngắn"]


# ---------- cấu hình ----------
def test_config_presets_and_enabled():
    c = AIConfig.from_env({"AI_API_KEY": KEY, "AI_PROVIDER": "gemini"})
    assert c.enabled and "generativelanguage" in c.base_url
    assert not AIConfig.from_env({"AI_PROVIDER": "groq"}).enabled  # thiếu key
    c = AIConfig.from_env({"AI_API_KEY": KEY, "AI_BASE_URL": "https://x/v1/", "AI_MODEL": "mm", "AI_MAX_TOKENS": "999999"})
    assert c.base_url == "https://x/v1" and c.model == "mm" and c.max_tokens == 300  # ngoài khoảng → mặc định


def test_settings_reads_ai_env():
    s = Settings.from_env({"DISCORD_TOKEN": "t", "AI_PROVIDER": "openrouter", "AI_CHANNEL_IDS": "10, 20,x"})
    assert "openrouter.ai" in s.ai_base_url and s.ai_channel_ids == (10, 20)
    d = Settings.from_env({"DISCORD_TOKEN": "t"})
    assert d.ai_base_url.startswith("https://api.groq.com") and d.ai_model == "llama-3.3-70b-versatile"
