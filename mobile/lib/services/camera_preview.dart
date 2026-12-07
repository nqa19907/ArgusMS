import 'dart:async';
import 'dart:convert';
import 'dart:math' as math;
import 'dart:typed_data';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;

import '../models.dart';

/// Receives camera frames over a dedicated, cancellable MJPEG connection.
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
  Completer<void>? _abort;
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
    _abort?.complete();
    _abort = null;
    _client?.close();
    _client = null;
  }

  Future<void> _load(int generation) async {
    if (_disposed || !active || generation != _generation) return;
    final session = _session!;
    final client = _clientFactory();
    final abort = Completer<void>();
    _client = client;
    _abort = abort;
    loading = true;
    _notify();
    try {
      final request = http.AbortableRequest(
        'GET',
        session.server.resolve('/api/v1/stream.mjpeg'),
        abortTrigger: abort.future,
      );
      request.headers['Authorization'] = 'Bearer ${session.deviceSecret}';
      request.headers['Accept'] = 'multipart/x-mixed-replace';
      request.headers['Cache-Control'] = 'no-cache';
      final response = await client.send(request).timeout(timeout);
      if (_disposed || generation != _generation || !active) return;
      switch (response.statusCode) {
        case 200:
          final contentType = response.headers['content-type'] ?? '';
          if (contentType.toLowerCase().split(';').first.trim() !=
              'multipart/x-mixed-replace') {
            throw const FormatException();
          }
          final boundary = RegExp(
            r';\s*boundary\s*=\s*(?:"([^"]+)"|([^;\s]+))',
            caseSensitive: false,
          ).firstMatch(contentType);
          final marker = boundary?.group(1) ?? boundary?.group(2);
          if (marker == null) throw const FormatException();
          await for (final bytes in _frames(
            response.stream.timeout(timeout),
            marker,
          )) {
            if (_disposed || generation != _generation || !active) return;
            frame = bytes;
            receivedAt = DateTime.now();
            loading = false;
            message = null;
            _notify();
          }
          message = 'Kết nối camera đã đóng; đang thử lại.';
        case 401:
        case 403:
          message = 'Khóa xem camera bị từ chối.';
          stop();
          onUnauthorized?.call();
        case 503:
          message = 'Backend chưa có khung hình camera. Đang chờ…';
        default:
          message = 'Không tải được ảnh (HTTP ${response.statusCode}).';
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
      if (!abort.isCompleted) abort.complete();
      if (identical(_abort, abort)) _abort = null;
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

// Read each JPEG as soon as its declared payload arrives. Network chunks can
// split either the multipart headers or the JPEG bytes at any position.
Stream<Uint8List> _frames(Stream<List<int>> stream, String boundary) async* {
  const maxHeaderBytes = 4096;
  const maxFrameBytes = 8 * 1024 * 1024;
  final header = <int>[];
  final lengthPattern = RegExp(
    r'^content-length:\s*(\d+)[ \t]*\r?$',
    multiLine: true,
    caseSensitive: false,
  );
  Uint8List? jpeg;
  var written = 0;
  await for (final chunk in stream) {
    var offset = 0;
    while (offset < chunk.length) {
      if (jpeg == null) {
        header.add(chunk[offset++]);
        final size = header.length;
        if (size > maxHeaderBytes) throw const FormatException();
        if (size >= 4 &&
            header[size - 4] == 13 &&
            header[size - 3] == 10 &&
            header[size - 2] == 13 &&
            header[size - 1] == 10) {
          final fields = latin1.decode(header).trimLeft();
          final length = int.tryParse(
            lengthPattern.firstMatch(fields)?.group(1) ?? '',
          );
          if (!fields.startsWith('--$boundary\r\n') ||
              length == null ||
              length < 4 ||
              length > maxFrameBytes) {
            throw const FormatException();
          }
          jpeg = Uint8List(length);
          written = 0;
          header.clear();
        }
        continue;
      }
      final count = math.min(jpeg.length - written, chunk.length - offset);
      jpeg.setRange(written, written + count, chunk, offset);
      offset += count;
      written += count;
      if (written == jpeg.length) {
        if (jpeg[0] != 0xff ||
            jpeg[1] != 0xd8 ||
            jpeg[written - 2] != 0xff ||
            jpeg.last != 0xd9) {
          throw const FormatException();
        }
        yield jpeg;
        jpeg = null;
      }
    }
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
