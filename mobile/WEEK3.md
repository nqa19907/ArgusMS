# ArgusMS Android · Bàn giao SV3 tuần 3

## Thử luồng cảnh báo

1. Cài APK debug và ghép thiết bị với backend. Android hỏi quyền thông báo lúc đăng ký sau khi ghép. Trong mục **Thông báo**, dùng **Mở cài đặt thông báo Android** để kiểm tra hoặc bật lại quyền.
2. Mở app và bấm **Yêu cầu backend gửi thử**. Một sự kiện đến từ cả WS và FCM chỉ mở một cảnh báo và phát âm tối đa 10 giây. **Tắt âm thanh** dừng âm ngay. **Đã xem** dừng âm và gửi ack. Nếu mất mạng, màn cảnh báo cho gửi lại xác nhận.
3. Đưa app xuống nền, khóa màn hình hoặc đóng app thông thường, rồi nhờ SV2 gửi sự kiện thử đã lưu trên backend. Chạm thông báo để mở đúng sự kiện. App lấy thêm chi tiết bằng API events đã xác thực và mở lại lịch sử theo cursor.
4. Tắt **Âm thanh cảnh báo**. Âm trong app tắt ngay. Đợi dòng xác nhận backend đã lưu trước khi thử thông báo nền. Khi cập nhật thất bại, màn theo dõi báo đang chờ đồng bộ và có thể đăng ký lại.

Có thể thử âm, tắt âm và xác nhận cục bộ trong **Demo dữ liệu mẫu**. Để kiểm tra ack qua API, dùng sự kiện đã lưu từ `POST /api/v1/notifications/test`. Android quản lý âm khi app ở nền và quyền hiển thị thông báo. Hãy kiểm tra riêng khóa màn hình, app đã đóng, quyền bị từ chối và chế độ Không làm phiền. [Hướng dẫn nhận FCM trong Flutter](https://firebase.google.com/docs/cloud-messaging/flutter/receive-messages)

## Hợp đồng với SV2

| Phần | Hợp đồng |
| --- | --- |
| Đăng ký push | `PUT /api/v1/devices/{id}/push` gửi `push_kind: "fcm"`, token và `sound_enabled` của đúng thiết bị. App cập nhật khi đổi token, đổi tùy chọn âm thanh và mở lại. |
| Thông báo nền có âm | Sender chọn `fall_alerts_v2` với resource `fall_alarm`. |
| Thông báo nền im lặng | Sender chọn `fall_silent_v1` khi `sound_enabled` là `false`. |
| Payload | `schema_version`, `type`, `event_id` và `installation_id` xác định sự kiện. `camera_id`, `confirmed_at` và `is_test` cho phép hiện cảnh báo ngay. App tra sự kiện qua REST khi cần chi tiết. |
| Lịch sử | App lưu tối đa 100 sự kiện cùng cursor theo thiết bị đã ghép. Mở lại tải phần còn thiếu. Hủy ghép xóa dữ liệu cảnh báo cục bộ của thiết bị đó. |

Các bản Android cũ đã tạo `fall_alerts_v1` với âm mặc định. Android giữ thiết lập của kênh đã tạo, nên sender và bản tuần 3 dùng ID mới `fall_alerts_v2` cho âm WAV. Khi app tuần 3 ghép với backend cũ, kênh `fall_alerts_v1` vẫn nhận thông báo bằng âm mặc định. Thay đổi sender nằm trong một commit riêng để SV2 dễ đối chiếu khi merge. [Tài liệu kênh thông báo Android](https://developer.android.com/develop/ui/compose/notifications/channels)

## Kiểm tra

Chạy các lệnh sau trong thư mục `mobile`.

```bash
flutter pub get
flutter analyze
flutter test
flutter build apk --debug
```

Để kiểm tra API, quyền truy cập, WebSocket và ack với backend thử, chạy `python -m mobile.tool.contract_server` từ gốc ArgusMS. Sau đó chạy lệnh dưới đây trong thư mục `mobile`.

```bash
flutter test test/backend_contract_test.dart test/week2_contract_test.dart --dart-define=ARGUS_CONTRACT_TEST=true
```

Backend thử chạy localhost, dùng SQLite tạm và dữ liệu giả lập cho camera, AI, FCM. Nghiệm thu delivery FCM và sự kiện từ AI qua RTSP cần cấu hình Firebase phía backend và một thiết bị nhận riêng của nhóm.

Kết quả ngày 30/11/2026

- `flutter analyze` không báo lỗi. 47 bài test Flutter đạt, gồm hai bài chạy với backend thử.
- APK debug và release build thành công. Bản release giữ âm WAV và biểu tượng thông báo.
- Máy ảo Android đã tạo đúng kênh có âm và kênh im lặng. Khi từ chối quyền thông báo, app vẫn ghép và nhận sự kiện thử qua WebSocket. Âm foreground dừng khi bấm **Tắt âm thanh**, và backend ghi ack khi bấm **Đã xem**.
- FCM thật khi app chạy nền, khóa màn hình hoặc đã đóng, cùng luồng AI qua RTSP thật, còn chờ nghiệm thu với cấu hình của nhóm.

## Đưa lên GitHub

Chạy lệnh dưới đây từ gốc repo ArgusMS.

```bash
git push -u origin sv3/week3-alerts
```

Nhánh bao gồm mốc mã nguồn Flutter tuần 2 hiện tại, phần Flutter tuần 3 và phần đổi kênh phía FCM sender. Khi nhóm chưa merge các tuần trước, dùng `sv3/flutter-app` làm base để xem cả tuần 2 và 3. Nếu đã có nhánh tuần 2 với cùng commit nền, đổi base sang nhánh đó để review phần tuần 3.
