import 'dart:async';
import 'dart:typed_data';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;

import '../models.dart';

/// Authorized JPEG fallback (about 1 FPS). Owns a separate cancellable HTTP
/// client, never affects the backend reader/AI or the API client's requests.
class CameraPreview extends ChangeNotifier {
  CameraPreview({
    http.Client Function()? clientFactory,
    this.interval = const Duration(seconds: 1),
    this.timeout = const Duration(seconds: 5),
    this.onUnauthorized,
  }) : _clientFactory = clientFactory ?? http.Client.new;
  final http.Client Function() _clientFactory;
  final Duration interval;
  final Duration timeout;
  final VoidCallback? onUnauthorized;
  http.Client? _client;
  Timer? _timer;
  int _generation = 0;
  bool _disposed = false;
  bool active = false;
  bool loading = false;
  Uint8List? frame;
  DateTime? receivedAt;
  String? message;
  PairingSession? _session;

  void start(PairingSession session) {
    if (_disposed) return;
    if (active &&
        _session?.server == session.server &&
        _session?.deviceId == session.deviceId &&
        _session?.deviceSecret == session.deviceSecret) {
      return;
    }
    final changedSession =
        _session?.server != session.server ||
        _session?.deviceId != session.deviceId ||
        _session?.deviceSecret != session.deviceSecret;
    stop();
    _session = session;
    if (changedSession) {
      frame = null;
      receivedAt = null;
    }
    active = true;
    message = null;
    unawaited(_load(_generation));
  }

  void stop() {
    _generation++;
    active = false;
    loading = false;
    _timer?.cancel();
    _timer = null;
    _client?.close();
    _client = null;
  }

  Future<void> _load(int generation) async {
    if (_disposed || !active || generation != _generation) return;
    final session = _session!;
    final client = _clientFactory();
    _client = client;
    loading = true;
    _notify();
    try {
      final result = await (() async {
        final request = http.Request(
          'GET',
          session.server.resolve('/api/v1/preview.jpg'),
        );
        request.headers['Authorization'] = 'Bearer ${session.deviceSecret}';
        request.headers['Accept'] = 'image/jpeg';
        request.headers['Cache-Control'] = 'no-cache';
        final response = await client.send(request);
        if (response.statusCode != 200) {
          return (response.statusCode, Uint8List(0));
        }
        if (!(response.headers['content-type'] ?? '').toLowerCase().startsWith(
          'image/jpeg',
        )) {
          throw const FormatException();
        }
        final bytes = BytesBuilder(copy: false);
        await for (final chunk in response.stream) {
          if (bytes.length + chunk.length > 8 * 1024 * 1024) {
            throw const FormatException();
          }
          bytes.add(chunk);
        }
        return (200, bytes.takeBytes());
      })().timeout(timeout);
      if (_disposed || generation != _generation || !active) return;
      switch (result.$1) {
        case 200:
          final bytes = result.$2;
          if (bytes.length < 4 ||
              bytes[0] != 0xff ||
              bytes[1] != 0xd8 ||
              bytes[bytes.length - 2] != 0xff ||
              bytes.last != 0xd9) {
            throw const FormatException();
          }
          frame = bytes;
          receivedAt = DateTime.now();
          message = null;
        case 401:
        case 403:
          message = 'Khóa xem camera bị từ chối.';
          stop();
          onUnauthorized?.call();
        case 503:
          message = 'Backend chưa có khung hình camera. Đang chờ…';
        default:
          message = 'Không tải được ảnh (HTTP ${result.$1}).';
      }
    } on TimeoutException {
      if (generation == _generation) {
        message = 'Tải ảnh quá thời gian; đang thử lại.';
      }
    } on FormatException {
      if (generation == _generation) message = 'Backend trả ảnh không hợp lệ.';
    } catch (_) {
      if (generation == _generation) {
        message = 'Mất kết nối tải ảnh; đang thử lại.';
      }
    } finally {
      client.close();
      if (identical(_client, client)) _client = null;
      if (!_disposed && generation == _generation && active) {
        loading = false;
        _notify();
        _timer = Timer(interval, () => unawaited(_load(generation)));
      } else if (!_disposed) {
        _notify();
      }
    }
  }

  void _notify() {
    if (!_disposed) notifyListeners();
  }

  @override
  void dispose() {
    stop();
    _disposed = true;
    super.dispose();
  }
}

/// Backend frame age is a measurement at status time, not proof that no newer
/// camera frame arrived since then. Do not extrapolate it on a healthy stream.
bool previewIsStale({
  required DateTime now,
  DateTime? receivedAt,
  int? backendFrameAgeMs,
  DateTime? statusReceivedAt,
}) {
  return (receivedAt != null && now.difference(receivedAt).inSeconds >= 3) ||
      (backendFrameAgeMs != null && backendFrameAgeMs >= 3000) ||
      (statusReceivedAt != null &&
          now.difference(statusReceivedAt).inSeconds >= 10);
}
