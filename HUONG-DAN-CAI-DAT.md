# Cài đặt một lần (khoảng 30 phút)

Sau khi xong các bước dưới, máy tự sản xuất và đăng video mỗi ngày (`chay-hang-ngay.bat`, lịch Windows lúc 05:00).
Kiểm tra bước nào đã xong: `python -X utf8 -m yf check`.

## 1. Kênh YouTube
1. Tạo kênh mới trên một tài khoản Google riêng. Tên kênh: chọn trong `data/channel.json` → `channel_name_options`.
2. Xác minh số điện thoại tại https://www.youtube.com/verify. Bắt buộc để đặt thumbnail tuỳ chỉnh và đăng video dài hơn 15 phút.

## 2. Google Cloud (quyền đăng video và đọc số liệu)
1. https://console.cloud.google.com → tạo project mới.
2. APIs & Services → Library → bật **YouTube Data API v3** và **YouTube Analytics API**.
3. Google Auth Platform (OAuth consent screen): loại **External**; thêm email kênh vào Test users.
4. Audience → **Publish app** (chuyển sang In production). Nếu để Testing, token đăng nhập hết hạn sau 7 ngày và lịch chạy sẽ dừng.
5. Clients → Create client → **Desktop app** → tải JSON, lưu thành `secrets/client_secret.json`.
6. Chạy `python -X utf8 -m yf login`, đăng nhập bằng tài khoản của kênh. Màn hình "Google hasn't verified this app" → Advanced → Continue.

## 3. Đơn audit YouTube API (để video tự lên công khai)
Project chưa audit thì mọi video đăng qua API bị khoá ở chế độ Private.
Gửi đơn tại https://support.google.com/youtube/contact/yt_api_form ("YouTube API Services - Audit and Quota Extension"). Nội dung gợi ý:
- Use case: internal tool that uploads videos produced by the channel owner to the owner's own channel and reads the owner's own analytics. Single user, no third-party accounts.
- API clients: one desktop application, OAuth installed-app flow.
- Data handling: no data shared with third parties; analytics stored locally to plan future videos.

Trong lúc chờ duyệt, video vẫn được tải lên (Private); vào YouTube Studio đổi sang Public nếu muốn.

## 4. Tranh hoạt hình (fal.ai)
1. https://fal.ai → tạo tài khoản → Billing nạp 5–10 US$ (FLUX schnell khoảng 0,003 US$/ảnh; một video ~70–90 ảnh).
2. Keys → tạo key → ghi vào `.env`: `FAL_KEY=...`

## 5. Claude chạy không cần đăng nhập lại
Chạy `claude setup-token`, chép token vào `.env`: `CLAUDE_CODE_OAUTH_TOKEN=...`

## 6. Tuỳ chọn
- `PEXELS_API_KEY` (https://www.pexels.com/api/): chỉ cần khi đổi `style.kind` sang `stock`.
- `YOUTUBE_API_KEY`: chỉ để quét ngách bằng key riêng; không có thì dùng đăng nhập ở bước 2.
- Nhạc nền: chép file `.mp3` được phép dùng (ví dụ YouTube Audio Library) vào `assets/music/`.

## 7. Bật lịch chạy hằng ngày
```
powershell -ExecutionPolicy Bypass -File cai-lich-chay.ps1 -Time 05:00
```

## Lệnh
| Lệnh | Việc |
|---|---|
| `python -X utf8 -m yf check` | Xem bước cài đặt nào còn thiếu |
| `python -X utf8 -m yf scan` | Quét và xếp hạng các ngách trong `config.json` (báo cáo ở `data/niches/`) |
| `python -X utf8 -m yf profile` | Tạo lại hồ sơ kênh cho ngách đang chọn |
| `python -X utf8 -m yf daily --no-upload` | Sản xuất video hôm nay, không đăng |
| `python -X utf8 -m yf daily` | Sản xuất và đăng (lịch Windows chạy lệnh này) |
| `python -X utf8 -m yf analytics` | Cập nhật số liệu kênh |

Kết quả mỗi ngày: `data/runs/<ngày>/` (`long.mp4`, `short1-3.mp4`, `thumb.jpg`, `run.json`). Nhật ký: `data/logs/`.
Chạy lại lệnh `daily` trong cùng ngày sẽ tiếp tục từ bước đang dở.
