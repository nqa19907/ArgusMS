# ArgusMS — Flutter Android client

Bản hiện tại là **SV3 tuần 4**, phiên bản `1.3.0+4`. [Hướng dẫn cài APK và kiểm thử](WEEK4.md)

## Đã có

- Tuần 1: ghép thiết bị, secure storage, status, WebSocket và FCM setup.
- Tuần 2: form RTSP, chờ status sau HTTP 202, khung JPEG có auth cập nhật tối đa khoảng 1 ảnh/giây, AlertCoordinator/AlertScreen, tắt âm cục bộ, ack và đồng bộ lịch sử khi nối lại.
- Tuần 3: đồng bộ WS/FCM/REST theo sự kiện, lưu lịch sử và cursor qua lần mở lại, phát âm báo foreground tối đa 10 giây, mở đúng sự kiện khi chạm push và đồng bộ tùy chọn âm thanh với backend.
- Tuần 4 ổn định WebSocket và ghép lại sau khi khóa bị thu hồi, bổ sung chỉ dẫn khi mất kết nối LAN và kiểm thử luồng Android với hai backend.
- Chế độ demo luôn gắn nhãn; không coi mock/fixture là bằng chứng AI thật.

## Chạy Android

Trong thư mục `mobile`, với emulator Google Play ARM64 đang mở:

```bash
flutter pub get
flutter analyze
flutter test
flutter run -d emulator-5554
```

Thay ID bằng thiết bị thực tế từ `flutter devices`. Cấu hình Firebase Android của nhóm dành cho `applicationId` `com.student.mobile`.

## Đọc tiếp

- [Bàn giao tuần 3 và hợp đồng FCM](WEEK3.md).
- [Bàn giao tuần 2, API, kiểm tra camera và cảnh báo](WEEK2.md).
- [Hướng dẫn nền tuần 1 được lưu lại](WEEK1.md).
- SV3 commit/push phần app và bàn giao; SV2 chịu trách nhiệm review/tích hợp/merge.

App không chạy AI. RTSP chỉ gửi đến backend. Đóng viewer hoặc đưa app vào nền chỉ dừng tải ảnh/WS trên app; không dừng camera/AI ở backend.
