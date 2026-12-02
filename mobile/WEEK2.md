# SV3 tuần 2 — Camera và cảnh báo

Ngày triển khai: 13/11/2026. Dựa trên commit tuần 1 `aeca8017f8160f0f92a391b5f8a0c643b2d14603` và API backend/develop `e130c588225bdd954e9bf582c59ad3152461b167` được đối chiếu trực tiếp trên GitHub.

## 1. Phạm vi đã viết

| Yêu cầu | Cách triển khai |
| --- | --- |
| Nhập RTSP | CameraForm: nhãn, URL che mặc định, kiểm tra scheme/host/độ dài, không log/lưu URL |
| PUT camera | Gửi `rtsp_url` và `label`; HTTP 202 cần state CONNECTING + request_id |
| Không coi 202 là connected | UI chờ một snapshot status MỚI; bỏ snapshot đã bắt đầu trước khi đổi nguồn |
| Xem hình có auth | CameraView/CameraPreview gọi preview.jpg bằng Bearer, tối đa khoảng 1 ảnh/giây |
| Loading/error/stale | Phân biệt đang chờ frame 503, lỗi mạng/timeout, lỗi ảnh và khóa bị từ chối 401/403 |
| Pause/resume | Đóng HTTP viewer và WS khi nền; mở lại lấy status/events; không gọi camera/stop |
| Event chung | AlertCoordinator nhận WS/FCM/REST, lọc installation và dedup tối đa 100 ID trong bộ nhớ |
| Candidate khác confirmed | Chỉ fall.confirmed mới tạo màn cảnh báo; candidate không thành alarm |
| AlertScreen | Message, camera, thời gian, nhãn thử/mock, event ID, model/reasons nếu có |
| Tắt âm và Đã xem | Stop cục bộ trước network; ack online xác nhận đúng event; offline giữ pending và cho gửi lại |
| Đồng bộ reconnect | Lấy events theo cursor số; REST replay vào lịch sử, không tự mở lại cả loạt cảnh báo |
| Parser | Schema/version/kiểu dữ liệu/thời gian; reasons/score/model optional; FCM có parser chuỗi riêng |

Âm báo vòng lặp, raw sound riêng, sound setting, persistent seen store/cursor và kiểm thử FCM đầy đủ các trạng thái OS thuộc tuần 3. Bản tuần 2 dùng AlarmControl mặc định không phát âm; nút Tắt âm đã có điểm tích hợp và phản hồi cục bộ, chưa thể dùng để nghiệm thu player thật.

## 2. Vì sao xem JPEG chậm thay vì flutter_mjpeg?

Đã thử cài `flutter_mjpeg 2.0.4`. Package yêu cầu `http >=0.13.1 <1.0.0`, không tương thích `http 1.6.0` của app. Không override/hạ http để ép build. Theo phương án dự phòng trong kế hoạch, bản này dùng `GET /api/v1/preview.jpg` có auth, tối đa khoảng 1 ảnh/giây (tải chậm hơn nếu mạng chậm).

Giao diện ghi rõ "Ảnh cập nhật chậm"; không gọi đây là live 30 FPS. Không giải mã RTSP trên điện thoại, không gửi JPEG qua WS. Cảnh báo vẫn hoạt động khi khung xem đóng.

Nếu nhóm đổi package/giải pháp MJPEG sau này, chỉ thay adapter CameraView/CameraPreview, giữ nguyên pairing, API camera, event và AI.

## 3. File mới/chỉnh chính

- `lib/widgets/camera_form.dart`: form nhập nhãn/RTSP, che URL, xóa URL khỏi form sau submit thành công.
- `lib/widgets/camera_view.dart`: widget ảnh, tạm dừng, loading/error/stale.
- `lib/services/camera_preview.dart`: HTTP client riêng cho ảnh; đóng/cancel khi dừng; không đụng API client chính.
- `lib/services/alert_coordinator.dart`: dedup, lọc installation, lịch sử phiên, local silence/read/ack pending.
- `lib/screens/alert_screen.dart`: màn chi tiết.
- `lib/app_controller.dart`: điều phối camera command, status, history và alert.
- `lib/models.dart`, `lib/services/api_client.dart`: parser và API camera/events/ack.
- `lib/main.dart`, `lib/screens/home_screen.dart`: điều hướng, camera form/view và danh sách sự kiện.
- `test/`: bổ sung unit/widget/contract test.
- `tool/contract_server.py`: harness localhost, API/auth/storage/WS thật của SV2; camera/AI/FCM giả rõ ràng.

Không sửa backend hoặc thuật toán AI của SV1/SV2. Không đổi Firebase project, API key, applicationId hoặc notification channel.

## 4. Tự thử giao diện trước khi có backend

1. Mở emulator. Chạy app như README.
2. Chọn **Xem demo dữ liệu mẫu**.
3. Xem trạng thái camera/AI và form RTSP. Demo không tải ảnh thật.
4. Có thể nhập URL mẫu `rtsp://camera.invalid:554/demo`, bấm Kết nối camera; app mô phỏng CONNECTING. Bấm Đổi trạng thái mẫu để chuyển tình huống.
5. Bấm Tạo sự kiện mẫu; app mở AlertScreen có nhãn THÔNG BÁO THỬ.
6. Bấm Tắt âm thanh; sau đó Đã xem. Demo chỉ đánh dấu cục bộ, không gửi backend.
7. Về trang theo dõi; mở lại event từ Sự kiện gần đây. Thoát demo để ghép thật.

Demo/harness không phải kết quả nhận diện ngã thật.

## 5. Thử với backend SV2

Giữ môi trường Python backend của SV2. Từ gốc repo, server cần một worker và listen LAN:

```bash
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000 --workers 1
```

Nếu dùng mock để kiểm tra kết nối, giữ nhãn mock rõ ràng; khi nghiệm thu AI thật phải dùng detector/config do SV1 bàn giao, không dựa riêng vào ai.mode nếu model_id vẫn là mock.

### Hai địa chỉ khác nhau

| Bạn nhập ở đâu? | Địa chỉ gì? |
| --- | --- |
| Link ghép backend | Laptop chạy FastAPI: 10.0.2.2 nếu cùng host emulator, hoặc IP LAN của laptop SV2 |
| URL RTSP trong form | Camera hoặc MediaMTX mà chính máy BACKEND truy cập được |

Ví dụ camera có URL dạng `rtsp://user:password@192.168.1.50:554/stream1` — đây là ví dụ, không phải thông tin thật. Nếu tài khoản/mật khẩu có `@`, `#`, dấu cách, mã hóa URL đúng (`%40`, `%23`, `%20`). App từ chối khoảng trắng thô và fragment để tránh URL bị hiểu sai. Không commit URL thật.

1. Ghép app với backend bằng link mới nếu cần (xem WEEK1.md).
2. Home hiển thị status và WS. Camera STOPPED khi chưa có nguồn là hợp lệ.
3. Nhập nhãn và URL RTSP, bấm Kết nối camera.
4. Chờ HTTP 202 rồi chờ status CONNECTED/ERROR. 202 chưa có nghĩa camera đã mở được.
5. Khi CONNECTED, khung xem tự tải JPEG. Không có người trong khung vẫn được xem hình; AI sẵn sàng là kiểm tra riêng.
6. Tắt công tắc Mở khung xem: ảnh ngừng tải, backend tiếp tục đọc camera/AI. Không có POST camera/stop tự động.
7. Đưa app vào nền hoặc mở AlertScreen: viewer được đóng. Về Home/resume: lấy status/events mới và mở tối đa một viewer/WS.
8. Dừng backend rồi mở lại cùng DB: kiểm lỗi mạng và reconnect. Thử sai URL/mất camera để phân biệt camera lỗi với backend offline.

Backend hiện tại có route stream.mjpeg và preview.jpg. Bản này chỉ gọi preview.jpg; backend không cần thay route.

## 6. Thử event và ack

- WS gửi `fall.confirmed` theo schema gốc backend; app mở chi tiết nếu chưa nhận ID đó.
- Gửi cùng ID nhiều lần/qua FCM: không tạo thêm một cảnh báo mới.
- Sai installation: bỏ qua.
- Candidate/đang nghi ngờ: không trở thành confirmed ở điện thoại.
- Đã xem: app đánh dấu đọc/tắt âm cục bộ ngay, sau đó POST ack.
- Mất mạng: giữ trạng thái chưa đồng bộ; có nút Gửi lại xác nhận đã xem. Không giả báo backend đã nhận.
- Ack không có nghĩa người được theo dõi đã hồi phục, không reset AI state machine.
- Backend restart/reconnect: REST events theo cursor số, các event bù vào lịch sử không tự bật lại màn cảnh báo.
- Khi app khởi động lại, lịch sử được lấy từ backend; cursor/seen store hiện chỉ trong phiên. Backend hiện giữ tối đa 100 events.

Để gửi event thử, dùng nút thử push tuần 1 hoặc script SV2. Test FCM trực tiếp bằng script có thể không lưu event trong event store; ack event đó có thể trả 404. Muốn test ack, dùng POST /api/v1/notifications/test hoặc event AI đã được backend lưu.

## 7. Contract dùng để bàn giao

| Route | App chờ gì? |
| --- | --- |
| PUT /api/v1/camera | Body rtsp_url/label; 202 schema_version=1, state=CONNECTING, request_id |
| GET /api/v1/status | camera.id/state/last_frame_age_ms; ai.state/mode/model_id/processed_fps; installation đúng |
| GET /api/v1/preview.jpg | Bearer; 200 image/jpeg; 503 chưa có frame; 401/403 về ghép lại |
| GET /api/v1/events?after=N&limit=50 | events có cursor tăng, next_cursor số; mọi event đúng installation |
| POST /api/v1/events/{id}/ack | 200 acknowledged=true, đúng event_id; có thể gọi lại |
| WS /api/v1/ws | Bearer handshake; fall.confirmed; camera.status/ai.status kích snapshot REST |

Status ai hỗ trợ LOADING/WARMUP/READY/DEGRADED/ERROR; camera hỗ trợ STOPPED/CONNECTING/CONNECTED/RECONNECTING/ERROR. Backend mới cần đổi schema/enum thì SV2 và SV3 chốt cùng nhau; không tự đổi tên bên app.

Backend tham chiếu hiện chưa đưa trạng thái diễn biến SUSPECTED/NO_PERSON vào snapshot status. App hiển thị đúng các trường backend đang cung cấp và không tự suy ra candidate từ READY hoặc từ ảnh camera. Khi SV2 xuất trạng thái diễn biến, cần bàn giao JSON mẫu để thêm parser/nhãn “Đang xác minh” trong cùng lần đổi contract; không nhét SUSPECTED vào ai.state hiện có và không biến candidate thành fall.confirmed.

## 8. Kiểm tra tự động

Trong mobile:

```bash
flutter analyze
flutter test
flutter build apk --debug
```

Test thường bỏ qua hai bài contract khi chưa bật harness. Để chạy chúng, từ gốc repo với môi trường có dependency backend:

```bash
python -m mobile.tool.contract_server
```

Terminal khác, tại mobile:

```bash
flutter test test/backend_contract_test.dart test/week2_contract_test.dart --dart-define=ARGUS_CONTRACT_TEST=true
```

Harness chỉ listen localhost 18761; dùng SQLite tạm, ảnh JPEG có watermark TEST và fake camera/AI/FCM. Hai bài test dùng route/auth/storage/WS của SV2 thật, nhưng không chứng minh RTSP, pretrained inference hoặc delivery FCM. Dừng harness bằng Control+C sau khi thử.

## 9. Checklist thực tế cần SV3 + SV2 xác nhận

- [ ] Camera thật/MediaMTX RTSP → backend → ảnh trên emulator/Android.
- [ ] URL sai, camera ngắt, backend tắt hiển thị khác nhau.
- [ ] 202 không hiển thị như CONNECTED trước status mới.
- [ ] Đóng viewer hoặc app vào nền không dừng AI backend.
- [ ] Resume không nhân socket/request ảnh; ảnh cũ được cảnh báo.
- [ ] Một event lặp ba lần chỉ một màn cảnh báo; sai installation bị bỏ.
- [ ] Candidate không thành confirmed trên app.
- [ ] Đã xem online: backend lưu ack; offline: UI local và pending trung thực.
- [ ] Video pretrained thật qua RTSP tạo event thật → app, không dùng demo/test để đánh dấu mục này.
- [ ] Push smoke tuần 1 vẫn chạy trên thiết bị, chạm mở đúng event.

Chỉ đánh dấu sau khi thao tác thật. Lúc kiểm tra tự động không có emulator trong adb devices, nên không ghi các mục thiết bị/RTSP/AI thật là PASS.

## 10. Bàn giao nhánh cho SV2 (SV3 không merge)

Nhánh tuần 1 đã được push là `sv3/flutter-app`. Tại thời điểm chuẩn bị tuần 2, develop vẫn ở e130c58 và chưa chứa commit tuần 1. Vì vậy nhánh tuần 2 `sv3/week2-camera-alerts` được tạo từ commit tuần 1 aeca801, giữ nguyên code đã bàn giao.

Sau khi tự chạy app và review, tại gốc ArgusMS:

```bash
git status
git branch --show-current
git add mobile docs/ai-usage/sv3-week2-2026-11-13.md
git diff --cached --stat
git diff --cached --check
git commit -m "feat(mobile): add week-two camera preview and alert workflow"
git push -u origin sv3/week2-camera-alerts
```

Nếu tuần 1 CHƯA merge, PR tuần 2 có thể đặt base `sv3/flutter-app`, compare `sv3/week2-camera-alerts` để SV2 chỉ review phần mới. Khi tuần 1 đã merge, SV2 quyết định chuyển base sang develop và xử lý lịch sử/conflict theo cách nhóm merge tuần 1. Không tự rebase/merge/force-push thay SV2.

SV3 bàn giao source, hướng dẫn và kết quả kiểm tra; SV2 review/tích hợp/merge. Nếu phát hiện lỗi app khi tích hợp, SV3 sửa phần app. Không cần SV3 sửa thuật toán hoặc vận hành credential backend.

## 11. Bắt đầu sử dụng và học phần mới

Code đã được đặt trong repo ở nhánh `sv3/week2-camera-alerts`; không cần tạo lại app, Firebase project hoặc emulator. Mở emulator đang dùng, sau đó chạy:

```bash
cd /Users/wicckyy/Documents/ArgusMS/mobile
flutter pub get
flutter devices
flutter run -d emulator-5554
```

Nếu flutter devices hiện ID khác thì thay emulator-5554 bằng ID đó. Thử demo theo mục 4 trước; demo không yêu cầu khởi động Python. Để thấy ảnh thật, cần ghép backend và có nguồn RTSP như mục 5. URL camera phải truy cập được từ máy backend; điện thoại chỉ gọi HTTP của backend.

Học theo thứ tự dưới đây, mỗi bước mở file và thử một hành vi tương ứng:

| Kiến thức | File nên đọc | Bạn cần giải thích và tự thử được |
| --- | --- | --- |
| Form, controller, async | lib/widgets/camera_form.dart | TextEditingController giữ nội dung đang nhập; Form kiểm tra trước submit; await chờ gửi xong; mật khẩu ẩn và URL được xóa sau khi backend nhận |
| HTTP và trạng thái | lib/services/api_client.dart; lib/app_controller.dart | PUT là lệnh đổi camera; 202 chỉ xác nhận đã nhận lệnh; GET status mới quyết định camera có hình hay lỗi |
| Ảnh qua HTTP có quyền | lib/services/camera_preview.dart; lib/widgets/camera_view.dart | Bearer là khóa thiết bị; ảnh do backend trả; tắt viewer đóng kết nối tải ảnh, không dừng inference |
| JSON thành model Dart | lib/models.dart; test/week2_api_test.dart | Kiểm schema, kiểu dữ liệu, thời gian; trường optional có thể thiếu/null; dữ liệu sai bị từ chối có thông báo |
| Một sự kiện từ nhiều kênh | lib/services/alert_coordinator.dart; test/alert_coordinator_test.dart | WS/FCM/REST có thể mang cùng event_id; lưu một lần và bỏ sai installation; replay lịch sử không mở hàng loạt popup |
| Trạng thái cục bộ và backend | lib/screens/alert_screen.dart | Tắt âm/đã xem phản hồi ngay trên app; chỉ ghi backend đã nhận sau ack thành công; offline vẫn cho đánh dấu và gửi lại |
| Lifecycle và reconnect | lib/main.dart; lib/app_controller.dart | Vào nền dừng viewer/WS; resume lấy status/events lại; không tạo nhiều socket và không gọi stop camera |

Bạn chưa cần học tự giải mã RTSP, chạy model AI trên Android hay viết Firebase Admin trong Flutter để hoàn thành phần SV3 tuần 2.
