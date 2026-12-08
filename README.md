# ArgusMS

Đồ án Trí tuệ nhân tạo của **Nguyễn Quốc Anh, Nguyễn Hoàng Linh và Nguyễn Đoàn Đại Phong**.

ArgusMS hướng tới hệ thống giám sát và phát hiện ngã qua camera cho hộ gia đình có người cao tuổi. Backend xử lý video và AI trên máy tính; ứng dụng Android hiển thị camera, trạng thái và nhận cảnh báo.

## Trạng thái hiện tại

- **SV1 · AI** — Có YOLO pose, trích đặc trưng theo thời gian, bộ chấm điểm theo luật và máy trạng thái xác nhận ngã. Repo có manifest, nhãn và split. Lần đánh giá offline ngày 08/12/2026 dùng cùng cấu hình cho hai tập. Validation phát hiện 9/14 sự kiện ngã trên 28 clip và ghi nhận 0 cảnh báo sai. Test phát hiện 5/26 sự kiện ngã trên 53 clip, bỏ sót 21 và ghi nhận 1 cảnh báo sai. [Kết quả validation](evaluation/validation.json) · [Kết quả test](evaluation/final.json)
- **SV2 · Backend** — Có FastAPI, đọc RTSP, ghép thiết bị, status, WebSocket, preview camera và lưu sự kiện vào SQLite. Backend đã đọc được webcam laptop Windows và trả ảnh xem trước qua API. Sự kiện được chuyển sang Firebase Cloud Messaging (FCM) qua outbox.
- **SV3 · Android** — APK debug `1.3.0+4` đã được cài và mở trên máy ảo Android. App có chế độ demo dữ liệu mẫu, ghép thiết bị, xem camera và trạng thái, nhận cảnh báo, tắt âm và xác nhận đã xem. Luồng ghép và WebSocket đã được thử với backend kiểm thử. Push FCM thật và luồng RTSP → AI → Android còn cần nghiệm thu. [Bàn giao SV3 tuần 4](mobile/WEEK4.md)

## Chạy thử trên Windows

### 1. Lấy và cài app Android

APK debug sau khi build nằm ở `mobile/build/app/outputs/flutter-apk/app-debug.apk`, tính từ thư mục gốc ArgusMS. Thư mục `build/` được Git bỏ qua. Nếu vừa clone và chưa có file này, lấy APK từ người đã build hoặc tự build theo hướng dẫn bên dưới.

- **Điện thoại Android** — Chép `app-debug.apk` sang điện thoại, mở file trong trình quản lý tệp và cho phép cài ứng dụng từ nguồn đó nếu Android hỏi.
- **Máy ảo Android** — Mở **Android Studio → Device Manager** và khởi động máy ảo. Dùng ADB để cài trực tiếp file APK từ PowerShell tại thư mục gốc ArgusMS. Nếu Android SDK ở vị trí khác, lấy đường dẫn **Android SDK Location** trong SDK Manager và sửa biến `$androidSdk` trong lệnh.

```powershell
$androidSdk = Join-Path $env:LOCALAPPDATA "Android\Sdk"
$adb = Join-Path $androidSdk "platform-tools\adb.exe"
& $adb devices -l
$androidDevice = "emulator-5554"  # Thay bằng ID trong danh sách vừa in ra
& $adb -s $androidDevice install -r .\mobile\build\app\outputs\flutter-apk\app-debug.apk
& $adb -s $androidDevice shell am start -n com.student.mobile/.MainActivity
```

Mở **ArgusMS** và chọn **Xem demo dữ liệu mẫu** để xem giao diện mà chưa cần backend. Khi muốn dùng camera hoặc thử kết nối, bấm **Thoát demo** và làm theo bước 2–4.

#### Tự build APK từ mã nguồn

Cài Flutter SDK và thêm thư mục `bin` vào `PATH`. Mở lại terminal sau khi đổi `PATH`. Trong **Android Studio → SDK Manager**, cài **Android SDK Platform 37**, **Android SDK Command-line Tools (latest)**, **Platform-Tools** và **Build-Tools**. Dùng máy ảo có Google Play nếu muốn thử FCM. [Hướng dẫn cấu hình Android của Flutter](https://docs.flutter.dev/platform-integration/android/setup)

Mở PowerShell tại thư mục gốc ArgusMS. Lệnh `Push-Location .\mobile` chuyển vào thư mục dự án Flutter chứa `pubspec.yaml` để chạy `flutter pub get` và `flutter build apk --debug`. Lệnh `Pop-Location` đưa bạn về thư mục gốc sau khi build.

```powershell
flutter doctor --android-licenses
flutter doctor -v
Push-Location .\mobile
flutter pub get
flutter build apk --debug
Pop-Location
```

Khi phát triển app, có thể chạy `flutter devices` rồi `flutter run -d <ID-thiết-bị>` từ thư mục `mobile/`. [Hướng dẫn app Android](mobile/README.md)

### 2. Chạy backend FastAPI

Mở PowerShell tại thư mục gốc ArgusMS. Nếu chưa có môi trường Python của dự án, cài Python 3.11, kiểm tra bằng `py -3.11 --version`, rồi tạo `.venv` và cài backend một lần.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
```

Dùng lệnh dưới đây để thử ghép, status, WebSocket và cảnh báo mẫu với AI mock. Chế độ này chạy được khi chưa có camera và weights. Nếu đã có môi trường backend ở đường dẫn khác, dùng Python của môi trường đó cho các lệnh bên dưới.

```powershell
$env:AI_CONFIG_PATH = "mobile/tool/ai_week1.yaml"
.\.venv\Scripts\python.exe -B -X utf8 -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Giữ terminal backend mở. Từ Windows, mở `http://127.0.0.1:8000/health` để kiểm tra phản hồi `{"status":"alive","schema_version":1}`. Nếu dùng điện thoại thật, chạy backend với `--host 0.0.0.0` để điện thoại trong cùng mạng LAN truy cập được. Dùng `Ctrl+C` trong terminal backend để dừng hoặc đổi chế độ.

### 3. Ghép app với backend

Mở PowerShell thứ hai tại thư mục gốc ArgusMS. Chạy lệnh sau nếu backend và máy ảo Android chạy trên cùng máy Windows.

```powershell
.\.venv\Scripts\python.exe -B -X utf8 -m backend.pairing create --base-url http://10.0.2.2:8000
```

Với điện thoại thật, thay `10.0.2.2` bằng IPv4 của máy chạy backend trong kết quả `ipconfig`, ví dụ `192.168.1.20`. Kết nối hai thiết bị vào cùng mạng LAN và mở `/health` bằng Chrome trên thiết bị Android để kiểm tra địa chỉ trước khi ghép. Dùng cùng `APP_CONFIG_PATH` nếu backend và lệnh ghép sử dụng file cấu hình riêng. Cấu hình mặc định dùng `runtime/fallguard.db`.

Dán toàn bộ link `fallguard://pair?...` vào app, chọn **Kiểm tra backend**, rồi chọn **Ghép thiết bị**. Mỗi mã dùng một lần và mặc định hết hạn sau 120 giây. Màn hình chính sẽ hiện Device ID, status và trạng thái WebSocket. Chọn **Yêu cầu backend gửi thử** để kiểm tra app nhận sự kiện có nhãn **THÔNG BÁO THỬ**.

### 4. Dùng webcam laptop hoặc camera RTSP

Để dùng AI thật, đặt weights ở `models/yolo11n-pose.pt` và đối chiếu SHA-256 với cấu hình AI. Nếu thiếu file, lấy `yolo11n-pose.pt` từ release `v8.3.0`. [Cấu hình AI](configs/ai.yaml) · [Ultralytics assets](https://github.com/ultralytics/assets/releases/tag/v8.3.0)

Nếu môi trường mới chỉ cài backend, cài thêm các thư viện suy luận bằng lệnh bên dưới. [Danh sách phiên bản](requirements.txt)

```powershell
.\.venv\Scripts\python.exe -m pip install "ultralytics==8.4.199" "lap==0.5.13"
Get-FileHash .\models\yolo11n-pose.pt -Algorithm SHA256
```

#### Webcam tích hợp trên laptop

Dừng backend đang chạy bằng `Ctrl+C`. Tại thư mục gốc ArgusMS, chạy đoạn PowerShell sau để backend mở webcam mặc định có chỉ số `0`. Cấu hình nguồn camera chỉ có hiệu lực trong lần chạy này.

```powershell
$env:AI_CONFIG_PATH = "configs/ai.yaml"
@'
import uvicorn
from backend.main import app

app.state.app_settings.camera_source = "webcam"
app.state.app_settings.rtsp_url = "0"
uvicorn.run(app, host="127.0.0.1", port=8000)
'@ | .\.venv\Scripts\python.exe -B -X utf8 -
```

Nếu dùng điện thoại thật, đổi `host` trong lệnh trên thành `"0.0.0.0"`. Trong app đã ghép, mở **Hình camera → Mở khung xem** và để trống ô URL RTSP. Bạn có thể dùng lại phiên ghép nếu địa chỉ backend và SQLite vẫn giữ nguyên.

#### Camera RTSP

Khởi động backend với AI thật. Nếu dùng điện thoại thật, đổi `--host` thành `0.0.0.0`.

```powershell
$env:AI_CONFIG_PATH = "configs/ai.yaml"
.\.venv\Scripts\python.exe -B -X utf8 -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Trong app đã ghép, vào **Cấu hình camera**, nhập URL `rtsp://…` hoặc `rtsps://…` của camera rồi bật **Mở khung xem**. [Quy trình kiểm tra camera và cảnh báo](mobile/WEEK2.md)

### 5. Kiểm tra push FCM thật

Đặt biến `GOOGLE_APPLICATION_CREDENTIALS` trỏ tới file Firebase Admin của nhóm trong terminal backend rồi khởi động lại backend. Trong app, chọn **Bật / đăng ký lại thông báo**, cấp quyền và chờ backend xác nhận đã lưu endpoint. Gửi thử khi app đang mở và kiểm tra bộ đếm **FCM đã nhận khi app mở**.

Nhấn **Home** trên Android để đưa app xuống nền. Trong terminal thứ hai, khai báo cùng biến `GOOGLE_APPLICATION_CREDENTIALS`, rồi gửi lại bằng Device ID hiển thị trong app.

```powershell
.\.venv\Scripts\python.exe -B -X utf8 -m scripts.test_push --device-id dev-THAY_BANG_ID_TREN_APP
```

`Outcome: accepted` xác nhận FCM đã nhận yêu cầu gửi. Để xác nhận push tới thiết bị, quan sát thông báo hệ thống và chạm vào đó để kiểm tra app mở đúng sự kiện. [Quy trình kiểm tra FCM tuần 1](mobile/WEEK1.md#7-kiểm-tra-fcm)

## Chạy thử AI

Để xem khung người và các điểm khớp trên video, chạy lệnh sau từ thư mục gốc của repo. Thay đường dẫn bằng video trên máy.

```powershell
.\.venv\Scripts\python.exe scripts/ai_smoke.py --source "D:\video\clip.mp4" --mode pose
```

Để lưu video đã vẽ khung và điểm khớp, thêm `--output runtime/pose-preview.mp4`.

## Phạm vi MVP

- Một camera RTSP, một vùng theo dõi và một người mục tiêu tại một thời điểm.
- Backend đọc video, trích xuất pose, phân tích chuyển động theo thời gian và xác nhận sự kiện nghi ngã.
- App Android ghép với backend bằng khóa thiết bị, không yêu cầu tài khoản người dùng.
- Xem camera qua preview JPEG, nhận trạng thái/sự kiện qua WebSocket và push qua FCM. Backend cũng cung cấp endpoint MJPEG.
- Có xử lý chống cảnh báo lặp, âm thanh và xác nhận đã xem cảnh báo.
- Demo trong mạng LAN; iOS, desktop, nhiều camera và truy cập camera từ Internet nằm ngoài MVP.

YOLO pose cung cấp vị trí cơ thể và các điểm khớp. Việc xác định ngã cần thêm đặc trưng chuyển động, lịch sử quan sát và máy trạng thái xác nhận.

## Kiến trúc

```text
Camera RTSP hoặc webcam → Backend: đọc frame → YOLO pose → phân tích chuỗi → xác nhận ngã

Backend → HTTP (status, preview JPEG) + WebSocket → App Flutter Android
Backend → lưu sự kiện + outbox → FCM → App Flutter Android
```

Backend phải hoạt động trong suốt thời gian giám sát. Khi máy backend tắt hoặc sleep, hệ thống ngừng phân tích video. Khi mất Internet nhưng LAN còn hoạt động, xử lý AI và kết nối nội bộ có thể tiếp tục; push qua FCM phụ thuộc Internet.

| Thành phần | Công nghệ dự kiến |
| --- | --- |
| Backend | Python 3.11, FastAPI, Uvicorn một worker |
| Đọc camera | OpenCV với FFmpeg cho RTSP và thiết bị video của Windows cho webcam |
| Pose | YOLO11n-pose làm baseline; YOLO11m-pose để thử nghiệm |
| Suy luận pose | PyTorch hoặc OpenVINO, chọn sau khi đo trên máy backend |
| Nhánh AI B | Pose pretrained kết hợp luật theo thời gian; baseline chính |
| Nhánh AI A | Pose đóng băng kết hợp TCN nhỏ tự huấn luyện |
| Lưu trữ | SQLite, outbox cho thông báo |
| Ứng dụng | Flutter/Dart, Android |
| Thông báo | Firebase Cloud Messaging |

## Cấu trúc thư mục

```text
ArgusMS/
├── README.md
├── .gitignore
├── .env.example                  # Biến môi trường mẫu, không chứa secret
├── pyproject.toml                # Cấu hình package Python và test
├── requirements.txt
├── requirements.lock.txt         # Dependency khóa sau khi kiểm chứng
├── docs/
│   ├── AI_Midterm_Project.md
│   ├── plan.md
│   └── ai-usage/                 # Nhật ký sử dụng AI
├── configs/
│   ├── app.yaml                  # Cấu hình backend
│   └── ai.yaml                   # Model, thiết bị suy luận, ngưỡng
├── backend/
│   ├── main.py                   # Khởi tạo FastAPI và vòng đời dịch vụ
│   ├── config.py
│   ├── contracts.py              # Kiểu dữ liệu dùng chung
│   ├── pipeline.py               # Điều phối camera → AI → sự kiện
│   ├── auth.py
│   ├── pairing.py
│   ├── storage.py
│   ├── schema.sql
│   ├── camera/
│   │   ├── reader.py             # Đọc RTSP/video/webcam
│   │   └── latest.py             # Bộ đệm frame mới nhất
│   ├── ai/
│   │   ├── interface.py
│   │   ├── factory.py
│   │   ├── mock.py               # AI giả để thử tích hợp
│   │   ├── pose.py               # Chạy model pose
│   │   ├── buffer.py
│   │   ├── features.py
│   │   ├── pretrained.py         # Nhánh B: luật theo thời gian
│   │   └── state_machine.py      # Xác nhận ngã, phục hồi, chống lặp
│   ├── api/
│   │   ├── routes.py
│   │   ├── ws.py
│   │   └── stream.py             # MJPEG
│   └── alerts/
│       ├── events.py
│       ├── outbox.py
│       └── fcm.py
├── models/                       # Weights và model đã export
│   ├── yolo11n-pose.pt
│   ├── yolo11m-pose.pt
│   ├── yolo11n-pose_openvino_model/
│   └── yolo11m-pose_openvino_model/
├── data/
│   ├── raw/                      # Video nguồn
│   ├── manifests/                # Danh sách và nguồn dữ liệu
│   ├── labels/                   # Nhãn khoảng thời gian ngã
│   ├── splits.json               # Train/validation/test
│   └── features/                 # Đặc trưng đã trích xuất
├── evaluation/                   # Ca kiểm thử và kết quả đo
├── scripts/
│   ├── ai_smoke.py
│   ├── test_push.py
│   └── measure_e2e.py
├── tests/                        # Test Python
├── deploy/
│   └── mediamtx.yml              # Cấu hình RTSP thử nghiệm
├── runtime/                      # SQLite và log khi chạy
└── mobile/
    ├── pubspec.yaml
    ├── pubspec.lock
    ├── lib/
    │   ├── main.dart
    │   ├── config.dart
    │   ├── models.dart           # DTO Dart, không phải model AI
    │   ├── services/             # HTTP, WS, FCM, lưu khóa, âm thanh
    │   ├── screens/              # Ghép thiết bị, trang chủ, cảnh báo
    │   └── widgets/
    ├── assets/audio/
    ├── android/
    ├── test/
    └── integration_test/
```

## Tổ chức code và model

- `backend/ai/` chứa code pose, đặc trưng và phát hiện ngã; không phụ thuộc route API hay Firebase.
- `backend/pipeline.py` điều phối các bước xử lý. Route API không chứa thuật toán phân loại ngã và không chạy inference chặn event loop.
- `backend/alerts/` nhận sự kiện đã xác nhận để lưu và gửi thông báo; không mở thêm luồng đọc camera.
- `evaluation/` chứa công cụ chuẩn bị manifest, trích đặc trưng và đánh giá offline.
- `models/` chứa weights và model đã export. Đường dẫn trong `configs/ai.yaml` tính từ thư mục gốc repo.
- `mobile/` phụ trách giao diện, kết nối và thông báo; AI chạy tại backend.

File `.pt` là model PyTorch, đồng thời là nguồn để export. Mỗi thư mục OpenVINO chứa `.xml`, `.bin` và `metadata.yaml`; giữ nguyên bộ file khi di chuyển. Khi triển khai, chọn artifact tương ứng với runtime sử dụng.

## Quy ước dữ liệu và kiểm chứng

- Không commit secrets, URL RTSP chứa mật khẩu, dữ liệu video lớn, cache đặc trưng, weights/model export, runtime DB/log và sản phẩm build; các mục này đã được khai báo trong `.gitignore`.
- Giữ hướng dẫn tải/export, nguồn, giấy phép và checksum thích hợp để tái tạo artifact. Với file đã được Git theo dõi, thêm `.gitignore` không tự loại file khỏi lịch sử hay index.
- Khóa phiên bản thư viện sau khi kiểm tra import, đọc frame và chạy suy luận thành công. Không xem các lệnh cài đặt trong kế hoạch là một môi trường đã kiểm chứng.
- Test Python cần bao phủ lỗi camera/reconnect, chuỗi pose bị gián đoạn, chống cảnh báo lặp, ghép thiết bị và hợp đồng API. Dùng fake/mock cho các test không cần phần cứng thật.
- Push, âm thanh và vòng đời app cần kiểm tra trên điện thoại Android thật. Các chỉ tiêu hiệu năng trong kế hoạch là mục tiêu thử nghiệm, chưa phải kết quả đạt được.
- Ghi nhật ký sử dụng AI theo yêu cầu học phần: lưu prompt/phản hồi, đánh giá, quyết định sử dụng và cách kiểm chứng; không tạo lịch sử giả.

## Dữ liệu và đánh giá AI

Để chạy thử trên một video, xem [Chạy thử AI](#chạy-thử-ai). Khi cần đánh giá lại, chuẩn bị video nguồn theo [danh sách clip](data/manifests/clips.csv). Repo lưu [nhãn theo thời gian](data/labels/intervals.csv) và [cách chia tập validation/test](data/splits.json).

Xem [kết quả validation](evaluation/validation.json), [kết quả test](evaluation/final.json) hoặc [hướng dẫn bổ sung clip đánh giá](docs/plan.md#hướng-dẫn-bổ-sung-clip-đánh-giá).

## Tài liệu

- [Kế hoạch phát triển hệ thống](docs/plan.md): kiến trúc, API, pipeline AI, phân công, kiểm thử và tiêu chí MVP.
- [Bàn giao SV3](mobile/README.md): cấu hình app, các mốc tuần 1–4 và kiểm thử Android.
- [Đề bài học phần](docs/AI_Midterm_Project.md): sản phẩm cần nộp và yêu cầu AI Usage Log.
