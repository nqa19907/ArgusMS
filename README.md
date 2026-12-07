# ArgusMS

Đồ án Trí tuệ nhân tạo của **Nguyễn Quốc Anh, Nguyễn Hoàng Linh và Nguyễn Đoàn Đại Phong**.

ArgusMS hướng tới hệ thống giám sát và phát hiện ngã qua camera cho hộ gia đình có người cao tuổi. Backend xử lý video và AI trên máy tính; ứng dụng Android hiển thị camera, trạng thái và nhận cảnh báo.

## Trạng thái hiện tại

- **SV1 · AI** — Có YOLO pose, trích đặc trưng theo thời gian, bộ chấm điểm theo luật và máy trạng thái xác nhận ngã. Repo có manifest, nhãn và split. Lần đánh giá offline trên 16 clip thuộc tập test phát hiện 3/9 sự kiện ngã, bỏ sót 6 và ghi nhận 0 cảnh báo sai. Lần đo dùng `cooldown_seconds: 60`, còn cấu hình hiện tại đặt `10`. [Kết quả validation](evaluation/validation.json) · [Kết quả test](evaluation/final.json)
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

## Tài liệu

- [Kế hoạch phát triển hệ thống](docs/plan.md): kiến trúc, API, pipeline AI, phân công, kiểm thử và tiêu chí MVP.
- [Bàn giao SV1 tuần 1](#bàn-giao-sv1--tuần-1): lệnh smoke, tích hợp mock, kiểm thử và giới hạn hiện tại.
- [Bàn giao SV3](mobile/README.md): cấu hình app, các mốc tuần 1–4 và kiểm thử Android.
- [Đề bài học phần](docs/AI_Midterm_Project.md): sản phẩm cần nộp và yêu cầu AI Usage Log.

Các lệnh chạy phần SV1 tuần 1 và quy trình chuẩn bị dữ liệu ở bên dưới.

## Bàn giao SV1 — tuần 1

Phạm vi theo `docs/plan.md` mục 6.1.1. Code được bổ sung cho interface,
mock, buffer, factory, smoke và chuẩn bị dữ liệu. PoseEstimator đã có được
dùng lại, không load lại model theo từng frame.

### Chạy nhanh

Từ thư mục gốc repo, dùng môi trường AI có NumPy, OpenCV, Ultralytics và PyYAML. Thay đường dẫn video bằng clip thử trên máy:

```powershell
.\.venv\Scripts\python.exe scripts/ai_smoke.py --source "D:\video\clip.mp4" --mode pose
.\.venv\Scripts\python.exe scripts/ai_smoke.py --source "D:\video\clip.mp4" --mode mock --no-preview
```

Phiên bản trực tiếp đã dùng trong lần smoke tuần 1: NumPy 2.4.6, OpenCV 5.0.0.93,
Ultralytics 8.4.199, PyYAML 6.0.3, torch 2.15.0, torchvision 0.29.2,
lap 0.5.13. Đây chưa phải lockfile hoặc kiểm chứng cài mới Python 3.11.

`--no-preview` chạy không cửa sổ; `--output runtime/pose-preview.mp4` lưu
video vẽ box/khớp. Thư mục ảnh cần `--fps` đã xác minh hoặc `--timestamps`.
File video mặc định dùng frame index/FPS trong metadata (giả định CFR).
`--max-frames` giới hạn smoke, bỏ tham số này để chạy tới hết clip.
Các bộ đếm gồm frame, empty, thời gian inference trung bình và processing FPS.

### Tích hợp cho SV2

```python
from backend.ai.factory import create_detector, load_settings

settings = load_settings()
detector = create_detector({**settings, "mode": "mock"})
try:
    update = detector.process(packet)  # packet: backend.contracts.FramePacket
    payload = update.to_dict()         # JSON-safe, schema_version=1, is_test=True
finally:
    detector.close()
```

Mock mặc định luân phiên ba trường hợp: không người, một người đứng, pose
thiếu khớp. Gọi lại frame mới nhất trả nguyên update cũ; đổi camera/session
khởi động lại fixture. Có thể truyền fixture candidate tùy chỉnh khi cần
test trạng thái nghi ngờ. Mock đánh dấu output bằng `is_test=True`.

`create_detector()` hỗ trợ `mode: mock` và `mode: pretrained`. Chế độ
`pretrained` dùng weights và ngưỡng trong `configs/ai.yaml` để phân tích
diễn biến ngã theo thời gian. `create_pose_estimator()` và smoke `--mode pose`
chạy pose độc lập để kiểm tra box và điểm khớp.

`PoseBuffer.add(packet, poses)` trả true khi nhận tick mới; gọi
`window(track_id)` lấy lịch sử bounded, ready/valid_fraction. Timestamp
runtime là monotonic nhận frame; offline là thời gian nguồn. Không đếm lại
frame trùng, không nội suy khớp, không nối qua gap hợp lệ >0.3 giây, không
dùng track ID chưa được gán. Mỗi detector/buffer thuộc một inference worker.

### Dữ liệu và giới hạn bàn giao

Xem phần dữ liệu SV1 tuần 1 bên dưới để nhập metadata, khóa split,
gán nhãn và trích cache. Repo lưu metadata và kết quả đo offline.
Video nguồn, model và cache được chuẩn bị cục bộ theo từng máy.

### Kết quả kiểm chứng ngày 09/11/2026

- 16 test unittest đạt, gồm test PoseEstimator đã có, continuity/sampling,
  JSON mock, split chống leakage, timestamp nguồn, cache resume/invalidation
  và so sánh feature offline với cùng buffer/hàm dùng cho runtime.
- YOLO11n-pose thật chạy hết 12 frame clip đen: 0 detection; clip lặp ảnh
  bus.jpg có sẵn trong package: 36 detection qua 12 frame, 3 track.
  Clip lặp ảnh chỉ kiểm tra đường I/O và tracker, không đo chất lượng ngã.
- Đã kiểm tra pilot cache với model thật, shape `[36,54]`, timestamp 0–1.1
  giây, nhãn toàn `unknown`, feature hữu hạn; lượt chạy lại bỏ qua cache khớp.
  Các artifact smoke đã được xoá theo yêu cầu, không đưa vào tập đánh giá.
- Chưa nghiệm thu clip ngã thật 30–60 giây, RTSP/camera/Android hoặc scorer
  tuần 2; chưa có số liệu chất lượng nhận diện ngã.

## Dữ liệu SV1 tuần 1

Repo lưu [manifest](data/manifests/clips.csv), [nhãn khoảng thời gian](data/labels/intervals.csv),
[split](data/splits.json) và [danh sách ca đánh giá](evaluation/cases.csv).
Chuẩn bị video hoặc sequence tương ứng trên máy trước khi trích lại cache.
Quy trình dưới đây dùng để tái tạo hoặc bổ sung dữ liệu có chủ ý.

### 1. Chuẩn bị nguồn và manifest

Đặt video hoặc thư mục RGB trong `data/raw/` (đã gitignore). Nguồn URFD:
https://fenix.ur.edu.pl/~mkepski/ds/uf.html . Trang nguồn cung cấp RGB, dữ liệu
đồng bộ và điều kiện CC BY-NC-SA 4.0 dành cho học thuật phi thương mại. Giữ
thông tin trích dẫn theo nguồn. Không suy đoán FPS từ tên dataset.

Tạo file JSON metadata cục bộ gồm một danh sách record theo schema sau;
các giá trị minh họa phải được thay bằng clip có thật:

```json
[
  {
    "clip_id": "recording01-cam0",
    "path": "data/raw/recording01-cam0",
    "group_id": "recording01",
    "recording_id": "recording01",
    "subject_id": "unknown",
    "camera_id": "cam0",
    "fps": null,
    "timestamps_path": "data/raw/recording01-cam0-timestamps.csv",
    "source": "URL nguồn hoặc mô tả clip tự quay có sự đồng ý",
    "license": "Điều kiện sử dụng đã xác minh"
  }
]
```

- Có ít nhất hai group để chia validation/test. Cùng recording/sự kiện ở hai
  góc camera phải cùng `recording_id` và `group_id`. Clip cắt từ cùng recording
  cũng giữ nguyên nhóm. Khi đã biết danh tính và muốn chia theo subject, dùng
  cùng group cho mọi recording của subject đó. `unknown` chỉ dùng cho subject
  chưa biết; không dùng làm group.
- Thư mục ảnh được đọc theo thứ tự số tự nhiên, không phải thứ tự từ điển.
  `timestamps_path` là CSV `frame_id,time_s`, index **0 đến N-1**, thời gian
  nguồn tính bằng giây, hữu hạn, không âm và tăng nghiêm ngặt. Chuẩn hóa dữ
  liệu đồng bộ của nguồn về CSV này, chọn đúng camera; không đưa trực tiếp
  CSV URFD chưa chuyển schema vào chương trình.
- Nếu nguồn là CFR đã xác minh, đặt `fps` dương và bỏ `timestamps_path`.
  Timestamp khi đó là `frame_index / fps`. Nguồn VFR hoặc ảnh có frame mất
  cần timestamp thật; không ép thành CFR để tính vận tốc.
- Mọi đường dẫn trong manifest tính từ root repo. ID clip chỉ gồm chữ ASCII,
  số, dấu chấm, gạch nối và gạch dưới, dùng làm tên cache an toàn.

```powershell
.\.venv\Scripts\python.exe -m evaluation.manifest --metadata local-clips.json
```

Lệnh kiểm tra đường dẫn/FPS khai báo, chống trùng ID/đường dẫn, tạo `clips.csv`
và split theo group với seed 42. Lần chạy sau giữ split đã có và từ chối dữ
liệu không khớp; không tự chia lại tập test. Khi cần bổ sung corpus, xem xét
thay đổi manifest/split có chủ ý trước khi tuning. Các nhóm không giao nhau
không tự bảo đảm cân bằng loại hoạt động; cần soát lại thành phần tập.

### 2. Gán nhãn sau khi xem video

Điền `data/labels/intervals.csv`: `clip_id,onset_s,impact_s,end_s,label`.
Khoảng thời gian theo quy ước `[onset_s,end_s)`:

- `fall`: onset bắt đầu diễn biến ngã, impact lúc chạm đất, end kết thúc
  đoạn sự kiện đã đánh dấu; cần `onset <= impact <= end`.
- `adl`, `hard_negative`, `lying`, `occlusion`: onset là đầu đoạn đã soát,
  end là cuối đoạn; impact để trống.
- Khoảng ngoài nhãn giữ `unknown`. Không gán toàn clip có ngã thành positive,
  và không mặc định phần chưa xem là negative. Các khoảng không chồng nhau.

Điền `evaluation/cases.csv` bằng clip thật, split từ `splits.json`, kỳ vọng và
khoảng thời gian tương ứng. Cần phủ ngã, ADL, nằm sẵn, che khuất; chỉ chọn
ngưỡng bằng validation. Chưa có clip thì giữ bảng chưa có dòng dữ liệu.

### 3. Trích xuất và đọc cache

```powershell
.\.venv\Scripts\python.exe -m evaluation.extract --clip-id recording01-cam0
```

Chạy không có `--clip-id` để trích tất cả. Model chỉ được load một lần cho
cả lượt chạy, tracker/buffer reset giữa clip. Cache trong `data/features/`
được bỏ qua nếu nội dung nguồn/model, config, nhãn và phiên bản feature còn
khớp. Đổi bất kỳ thành phần nào sẽ trích lại; `--overwrite` buộc trích lại.
File được ghi nguyên tử để lượt bị ngắt không tạo cache hoàn tất giả.

Schema `.npz` (đọc với `np.load(path, allow_pickle=False)`):

| Key | Shape / ý nghĩa |
| --- | --- |
| `features`, `validity` | `[T,54]` float32 / bool |
| `timestamps`, `frame_ids` | `[T]` thời gian nguồn / index nguồn |
| `track_ids`, `segment_ids` | `[T]` ID theo clip; segment mới sau gap dài |
| `labels` | `[T]` nhãn hoặc `unknown` |
| `keypoints`, `valid_keypoints` | `[T,17,3]` pixel COCO17 / `[T,17]` mask |
| `bboxes`, `image_heights` | `[T,4]` xyxy / `[T]` chiều cao ảnh |
| `window_ready`, `window_start` | `[T]` chất lượng đủ cửa sổ / đầu cửa sổ |
| `metadata_json` | Unicode JSON scalar: hash nguồn/model, config, provenance |

T là số quan sát `(tick,track)`, không phải số frame gốc. Nhiều track có thể
cùng timestamp; từng track/segment tăng theo thời gian. Frame không có track
có `track_id=-1` và mask false; không bỏ mất dấu vết khoảng trống.

Mỗi hàng có 54 đặc trưng. `features[t]` là **hàng cuối của cửa sổ nhân quả
kết thúc tại t**. Khi cần dựng lại toàn cửa sổ, dùng raw pose, buffer và
`normalize_window()` trong `evaluation/extract.py`. Phép chuẩn hóa dùng chung
với pipeline nằm trong `backend/ai/features.py`. Xem `feature_version` trong
`metadata_json` trước khi dùng lại cache.

Clip kiểm thử tổng hợp trong `runtime/` chỉ dùng kiểm tra I/O và timestamp,
không đưa vào manifest/split đánh giá AI.
