import 'dart:async';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:mobile/models.dart';
import 'package:mobile/services/camera_preview.dart';

final session = PairingSession(
  server: Uri.parse('http://localhost:8000'),
  deviceId: 'dev-test',
  deviceSecret: 'fixture-secret',
  installationId: 'installation-demo',
);
final jpeg = Uint8List.fromList([0xff, 0xd8, 1, 2, 0xff, 0xd9]);
Future<void> flush() async {
  for (var i = 0; i < 8; i++) {
    await Future<void>.delayed(Duration.zero);
  }
}

void main() {
  test('fresh preview does not age a healthy source merely because status polls every 5 seconds', () {
    final now = DateTime.utc(2026, 11, 13, 0, 0, 10);
    expect(
      previewIsStale(
        now: now,
        receivedAt: now.subtract(const Duration(seconds: 1)),
        backendFrameAgeMs: 100,
        statusReceivedAt: now.subtract(const Duration(seconds: 4)),
      ),
      false,
    );
    expect(
      previewIsStale(
        now: now,
        receivedAt: now,
        backendFrameAgeMs: 4000,
        statusReceivedAt: now,
      ),
      true,
    );
    expect(
      previewIsStale(
        now: now,
        receivedAt: now.subtract(const Duration(seconds: 4)),
      ),
      true,
    );
  });

  test(
    'snapshot uses Bearer; identical start does not open duplicate requests',
    () async {
      var calls = 0;
      final preview = CameraPreview(
        interval: const Duration(milliseconds: 20),
        clientFactory: () => MockClient((request) async {
          calls++;
          expect(request.url.path, '/api/v1/preview.jpg');
          expect(request.headers['Authorization'], 'Bearer fixture-secret');
          return http.Response.bytes(
            jpeg,
            200,
            headers: {'content-type': 'image/jpeg'},
          );
        }),
      );
      preview.start(session);
      preview.start(session);
      await flush();
      expect(calls, 1);
      expect(preview.frame, jpeg);
      preview.stop();
      await Future<void>.delayed(const Duration(milliseconds: 60));
      expect(calls, 1);
      expect(preview.active, false);
      preview.dispose();
    },
  );
  test(
    'late frame after stop is ignored; stop never sends backend camera/stop',
    () async {
      final response = Completer<http.Response>();
      var calls = 0;
      final preview = CameraPreview(
        clientFactory: () => MockClient((request) {
          calls++;
          expect(request.method, 'GET');
          expect(request.url.path, '/api/v1/preview.jpg');
          return response.future;
        }),
      );
      preview.start(session);
      preview.stop();
      response.complete(
        http.Response.bytes(jpeg, 200, headers: {'content-type': 'image/jpeg'}),
      );
      await flush();
      expect(preview.frame, isNull);
      expect(calls, 1);
      preview.dispose();
    },
  );
  test(
    '503 means waiting; 401 stops viewer and invalidates credentials once',
    () async {
      final waiting = CameraPreview(
        clientFactory: () => MockClient((_) async => http.Response('', 503)),
      );
      waiting.start(session);
      await flush();
      expect(waiting.message, contains('chưa có'));
      waiting.dispose();
      var invalidations = 0;
      final denied = CameraPreview(
        onUnauthorized: () => invalidations++,
        clientFactory: () => MockClient((_) async => http.Response('', 401)),
      );
      denied.start(session);
      await flush();
      expect(invalidations, 1);
      expect(denied.active, false);
      expect(denied.frame, isNull);
      denied.dispose();
    },
  );
  test('bad content is rejected without exposing any URL/secret', () async {
    final preview = CameraPreview(
      clientFactory: () =>
          MockClient((_) async => http.Response('not jpeg', 200)),
    );
    preview.start(session);
    await flush();
    expect(preview.message, 'Backend trả ảnh không hợp lệ.');
    expect(preview.frame, isNull);
    preview.dispose();
  });
}
