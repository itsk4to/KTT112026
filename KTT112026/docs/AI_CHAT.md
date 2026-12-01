# AI chat

## Bật AI bằng key miễn phí
1. Tạo API key ở một nhà cung cấp có gói miễn phí (Groq, Google AI Studio/Gemini, OpenRouter…).
2. Railway → **Variables**: đặt `AI_API_KEY=<key>` và `AI_PROVIDER=groq` (hoặc `gemini` / `openrouter`).
   Muốn dùng nhà cung cấp khác có API kiểu OpenAI: đặt `AI_BASE_URL` và `AI_MODEL`.
3. Redeploy rồi gõ **`.aitest`** (cần `KTT_ADMIN_IDS`) — bot báo key/model có chạy không, không bao giờ in key.

> Tên model miễn phí và hạn mức do nhà cung cấp quyết định và hay thay đổi: nếu `.aitest` báo model không tồn tại, đổi `AI_MODEL`.
> Không gửi key vào chat/commit lên GitHub; nếu lỡ lộ, tạo key mới và xoá key cũ.

## Cách bot trò chuyện
- `@bot <câu>`, trả lời tin nhắn của bot, hoặc `.ai <câu>`; `.ai xoa` xoá trí nhớ.
- `AI_CHANNEL_IDS=<id kênh>`: bot tự trả lời mọi tin nhắn (không bắt đầu bằng prefix) trong kênh đó.
- Câu hỏi lệnh game rõ ràng (VD "làm sao để tu luyện") trả lời ngay bằng từ khoá, không tốn lượt AI; mọi câu khác đi qua AI.
- Bảo vệ hạn mức: cooldown mỗi người (`AI_COOLDOWN`), tối đa `AI_DAILY_LIMIT` câu/người/ngày, tối đa 3 yêu cầu AI cùng lúc.
- Không ping `@everyone/@here` dù AI viết ra; tin dài tự chia nhỏ.
- Key sai/hết hạn: người dùng vẫn trò chuyện được bằng AI miễn phí không key (nếu còn chạy), lỗi cụ thể chỉ hiện ở `.aitest`.
- Lỗi 429 (hết lượt miễn phí) hiện cho người dùng: "AI đang quá tải…".
