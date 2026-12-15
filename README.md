# YouTube factory

Sản xuất và đăng video YouTube hằng ngày cho khán giả nói tiếng Anh: 1 video dài (~14 phút) + 3 Shorts.
Cài đặt: [HUONG-DAN-CAI-DAT.md](HUONG-DAN-CAI-DAT.md).

## Luồng chạy mỗi ngày (`python -m yf daily`)
1. **Ngách và hồ sơ kênh** (`niche.py`, `writer.channel_profile`): quét YouTube tìm video "outlier" (kênh ≤100K sub, view ≥ 3× sub, ≥50K view), xếp hạng ngách theo số kênh nhỏ có outlier × hệ số RPM (giả định trong `config.json`).
2. **Ý tưởng** (`writer.pick_idea`): 12 ý tưởng dựa trên mẫu của outlier mới nhất + hiệu quả video cũ của kênh; loại trùng chủ đề và rủi ro sai sự thật cao.
3. **Kịch bản** (`writer.produce_script`): viết theo cấu trúc giữ chân (hook 15 giây, re-hook mỗi 60–90 giây), một AI biên tập chấm 8 tiêu chí; dưới ngưỡng (`quality`) thì viết lại, tối đa 2 lần, rồi dừng.
4. **Giọng đọc** (`tts.py`): edge-tts, có mốc thời gian từng từ để làm phụ đề.
5. **Hình** (`visuals.py`, `stock.py`): kiểu `animated` = tranh hoạt hình FLUX (fal.ai) + bản đồ lịch sử (historical-basemaps); kiểu `stock` = footage Pexels.
6. **Dựng** (`render.py`): ffmpeg, Ken Burns cho ảnh tĩnh, phụ đề ASS, thumbnail.
7. **Đăng** (`upload.py`): YouTube Data API, hẹn giờ theo `upload.*_hour_utc`.
8. **Số liệu** (`analytics.py`): lượt xem, % xem trung bình, sub tăng — đưa ngược vào bước 2.

## Tham khảo
| Repo | Dùng lại gì |
|---|---|
| harry0703/MoneyPrinterTurbo (MIT) | Cách sinh từ khoá footage theo cảnh, lọc theo hướng khung hình, edge-tts `boundary="WordBoundary"` |
| RayVentura/ShortGPT (MIT) | Ý tưởng tách engine video dài / Shorts |
| ClipsAI/clipsai, mutonby/openshorts | Hướng cắt video dài thành Shorts (chưa dùng) |
| aourednik/historical-basemaps (GPL-3.0) | Dữ liệu biên giới theo năm, tải khi chạy, không nằm trong repo |

## Test
`python -m pytest tests -q`
