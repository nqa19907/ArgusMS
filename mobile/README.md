# ArgusMS — Flutter Android client

Bản hiện tại: **SV3 tuần 2**, version `1.1.0+2`. Hướng dẫn sử dụng và bàn giao: [WEEK2.md](WEEK2.md).

## Đã có

- Tuần 1: ghép thiết bị, secure storage, status, WebSocket và FCM setup.
- Tuần 2: form RTSP, chờ status sau HTTP 202, khung JPEG có auth cập nhật tối đa khoảng 1 ảnh/giây, AlertCoordinator/AlertScreen, tắt âm cục bộ, ack và đồng bộ lịch sử khi nối lại.
- Chế độ demo luôn gắn nhãn; không coi mock/fixture là bằng chứng AI thật.

## Chạy Android

Trong thư mục `mobile`, với emulator Google Play ARM64 đang mở:

```bash
flutter pub get
flutter analyze
flutter test
flutter run -d emulator-5554
```

Thay ID bằng thiết bị thực tế từ `flutter devices`. `applicationId` vẫn là `com.student.mobile`; Firebase client config vẫn thuộc project mà nhóm đã chọn. Không thay API key hoặc applicationId chỉ để chạy bản tuần 2.

## Đọc tiếp

- [Bàn giao tuần 2, API, kiểm tra camera và cảnh báo](WEEK2.md).
- [Hướng dẫn nền tuần 1 được lưu lại](WEEK1.md).
- SV3 commit/push phần app và bàn giao; SV2 chịu trách nhiệm review/tích hợp/merge.

App không chạy AI. RTSP chỉ gửi đến backend. Đóng viewer hoặc đưa app vào nền chỉ dừng tải ảnh/WS trên app; không dừng camera/AI ở backend.
