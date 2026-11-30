# SV3 tuần 4 — ArgusMS Android

Bản `1.3.0+4` dựa trên commit tuần 3 `ab63546`.

## Chạy lại kiểm thử

Trong `mobile`, chạy `flutter pub get`, `flutter analyze` và `flutter test`.

Đã kiểm với Flutter `3.47.9`. `flutter analyze` qua và cả 49 bài Flutter qua khi bật backend thử cho hai bài kiểm hợp đồng HTTP/WS. [Lệnh chạy hai bài contract](WEEK3.md#kiểm-tra)

Để chạy luồng Android, mở hai backend thử nghiệm từ gốc repo trong hai cửa sổ terminal riêng. Mỗi tiến trình dùng SQLite tạm và một installation riêng. Camera và AI dùng dữ liệu mẫu, FCM được mô phỏng. HTTP, WebSocket, ghép và ack dùng các route thật của backend.

```bash
python -m uvicorn mobile.tool.contract_server:app --host 127.0.0.1 --port 18764
```

```bash
python -m uvicorn mobile.tool.contract_server:app --host 127.0.0.1 --port 18765
```

Trong `mobile`, thay `emulator-5554` bằng ID thiết bị thử nghiệm từ `adb devices`.

```bash
adb -s emulator-5554 reverse tcp:18764 tcp:18764
adb -s emulator-5554 reverse tcp:18765 tcp:18765
flutter test -d emulator-5554 --dart-define=ARGUS_ANDROID_FLOW=true integration_test/flow_test.dart
```

Luồng này kiểm ghép, trạng thái camera sau khi gửi RTSP mẫu, cảnh báo qua WebSocket, tắt âm trên màn hình, lưu ack ở server, đồng bộ khi quay lại app và đổi sang installation khác. Sau khi hủy ghép, khóa cũ bị từ chối và push mô phỏng từ installation cũ bị bỏ qua.

Luồng trên đã chạy qua trên máy ảo Android API 37 với hai backend thử nghiệm.

## APK để cài thử

Từ `mobile`, chạy `flutter build apk --debug` sau khi chạy xong integration test. Hai lệnh cùng ghi vào thư mục build, nên dùng APK sinh từ lệnh build cuối. Cài `build/app/outputs/flutter-apk/app-debug.apk` bằng `adb install` hoặc chép APK sang điện thoại Android dùng thử.

App lấy địa chỉ backend từ link ghép. Trên điện thoại thật, dùng IP LAN của máy chạy backend và kết nối vào cùng mạng. Trên máy ảo Android cùng máy với backend, có thể dùng `10.0.2.2`. HTTP chỉ bật trong bản debug. Thông tin Firebase Admin nằm trên máy chạy backend.

## Checklist khi ghép cùng SV1 và SV2

Ghi model máy, phiên bản Android, commit, `event_id` và kết quả quan sát được vào checklist chương 11 của kế hoạch. [Checklist nhóm](../docs/plan.md#113-checklist-nghiệm-thu-gắn-module-người-ngày-và-pass)

| Ca | Quan sát cần ghi |
| --- | --- |
| T01, T03, T05 · camera và AI | Cài sạch, ghép link mới, mở RTSP thật. Kiểm hình, trạng thái camera và AI, mất kết nối rồi hồi phục. Đo từ mốc ngã trên video thử đến cảnh báo mở app và đến push nền. |
| T11 · app đang mở | Cùng `event_id` đi qua WS và FCM chỉ mở một cảnh báo và phát một lần. Tắt âm dừng ngay. Thử Đã xem khi backend tạm mất mạng rồi gửi lại. |
| T12 · Home và khóa màn hình | Thử riêng hai trạng thái. Kiểm thông báo hệ thống, kênh âm thanh và mở đúng event khi chạm. |
| T13 · process bị tắt | Thử tắt process bình thường và force-stop trong Settings riêng. Ghi kết quả trên máy thử và kiểm đồng bộ khi mở app lại. |
| T14 · quyền và âm thanh | Từ chối quyền, đổi quyền trong Settings rồi quay lại app. Kiểm lần lượt sound off, âm lượng 0 và DND. Kiểm app báo trạng thái chờ nếu setting âm thanh chưa lưu được lên backend. |
| T15, T17 · đổi mạng và restart | Rời Wi-Fi LAN, kiểm thông báo kết nối trên app, rồi trở lại LAN. Kiểm status và lịch sử sau khi nối lại. Thử restart backend và đổi endpoint thông báo. |

Khi thử push nền, SV2 có thể chạy `python -m scripts.test_push --device-id MA_DEVICE_THU`. Sau khi kiểm kênh bằng sự kiện thử, dùng video thử của nhóm để đo luồng RTSP → AI → sự kiện → Android và xác nhận hồi phục.

Dùng nút **Yêu cầu backend gửi thử** hoặc sự kiện RTSP đã lưu khi kiểm lịch sử và ack.
