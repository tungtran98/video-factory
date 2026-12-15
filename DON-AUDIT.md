# Đơn audit YouTube API Services

Mẫu đơn: https://support.google.com/youtube/contact/yt_api_form
Chọn: "I would like to request an API audit or quota extension" (YouTube API Services - Audit and Quota Extension Form).
Đăng nhập bằng paperempires2027@gmail.com trước khi mở mẫu đơn.

| Ô trong đơn | Nội dung |
|---|---|
| Name | (họ tên thật của chủ kênh) |
| Email | paperempires2027@gmail.com |
| Organization / company name | Paper Empires |
| Organization website | https://playful-chebakia-31495f.netlify.app |
| Privacy policy URL | https://playful-chebakia-31495f.netlify.app/privacy.html |
| Country | Vietnam |
| Google Cloud project number | 388299404420 |
| Google Cloud project ID | paper-empires-517310 |
| API client name | Paper Empires Uploader |
| APIs used | YouTube Data API v3, YouTube Analytics API |
| Is the API client accessible to the public? | No, internal tool used only by the channel owner |
| Number of users | 1 |
| Requested quota | Default quota is sufficient (no extension needed) |

## Use case (dán vào ô mô tả)
```
Paper Empires Uploader is a private desktop tool used only by the owner of the YouTube channel Paper Empires (@PaperEmpires2027, channel ID UC4hO8B6YZhz82wb34WOKUvA). It is not offered to any other user or channel.

What it does:
1. Uploads the channel's own original animated videos (one long video and up to three Shorts per day) with videos.insert, and sets their custom thumbnails with thumbnails.set. Videos are scheduled with status.publishAt.
2. Reads the channel's own video statistics (videos.list, channels.list with mine=true) and the channel's own YouTube Analytics reports (views, watch time, average view percentage, subscribers gained) to decide which topics to make next.
3. Uses search.list with an API key to look at public video metadata in our niche (titles and view counts) for topic research. No data is displayed to third parties.

Authentication: OAuth 2.0 installed-app flow with scopes youtube.upload, youtube.readonly and yt-analytics.readonly, granted only by the channel owner's account.

Data handling: tokens and analytics data are stored only on the owner's computer. No server, no database, no sharing, sale or transfer of YouTube data to anyone. Data can be deleted by deleting the app's data folder, and access can be revoked at myaccount.google.com/permissions. The tool complies with the YouTube API Services Terms of Service and Developer Policies.

Request: please verify this API project so that videos uploaded through videos.insert are no longer restricted to private viewing.
```

Nếu đơn yêu cầu ảnh chụp hoặc video quay màn hình luồng đăng nhập OAuth: báo lại để chuẩn bị.
