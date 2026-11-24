# FallGuard — Hệ thống Giám sát Người cao tuổi bị ngã (MVP)

## 1. Cài đặt môi trường sạch (Python 3.11)
```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.lock.txt
python -m pip install -e . --no-deps
```

## 2. Chạy nguồn RTSP giả lập (Khi chưa có Camera IP thật)
```powershell
# Terminal 1: Khởi chạy MediaMTX
.\mediamtx.exe deploy\mediamtx.yml

# Terminal 2: Phát MP4 theo tốc độ thời gian thực (-re)
ffmpeg -re -stream_loop -1 -i data/raw/demo/fall.mp4 -an -c:v libx264 -preset veryfast -tune zerolatency -pix_fmt yuv420p -f rtsp -rtsp_transport tcp rtsp://127.0.0.1:8554/fall_demo
```

## 3. Khởi động Backend (1 Worker) và Ghép thiết bị Android
Đặt file khóa Firebase Service Account **ngoài thư mục repo** (ví dụ `D:\Code\AI\firebase-adminsdk.json`).
```powershell
# Terminal 3: Khởi động FastAPI 1 worker
$env:GOOGLE_APPLICATION_CREDENTIALS="D:\Code\AI\firebase-adminsdk.json"
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000 --workers 1

# Terminal 4: Sinh link ghép cặp không tài khoản (hiệu lực 120 giây)
python -m backend.pairing create --base-url http://<IP-LAN-LAPTOP>:8000

# Thu hồi thiết bị nếu cần
python -m backend.pairing revoke --device-id <device_id>
```

## 4. Kiểm thử tự động & Công cụ đo đạc
```powershell
# Chạy toàn bộ bộ kiểm thử (Camera, Pairing, API, Alerts/Outbox, Measure E2E)
$env:PYTHONPATH="."; python -m pytest -v

# Thử gửi thông báo đẩy FCM độc lập tới 1 thiết bị
$env:PYTHONPATH="."; python scripts/test_push.py --device-id <device_id>

# Tổng hợp p50/p95 độ trễ từ file đo đạc CSV/JSONL
$env:PYTHONPATH="."; python scripts/measure_e2e.py --input evaluation/latency_samples.jsonl --output evaluation/latency_summary.json
```

## 5. Giới hạn kỹ thuật đã xác định của bản Demo P0
- Hỗ trợ 1 camera cố định góc nhìn đủ toàn thân, 1 người mục tiêu tại một thời điểm.
- Dùng mô hình pretrained `yolo11n-pose.pt` kết hợp luật thời gian và máy trạng thái xác nhận (không tự train/fine-tune).
- Demo chạy HTTP trong mạng LAN nội bộ kiểm soát; đẩy cảnh báo nền qua FCM yêu cầu cả laptop và điện thoại có Internet, không vượt chế độ DND hoặc trạng thái force-stop của Android.
