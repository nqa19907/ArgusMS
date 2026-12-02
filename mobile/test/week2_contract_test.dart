import 'dart:async';
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:mobile/config.dart';
import 'package:mobile/services/api_client.dart';
import 'package:mobile/services/camera_preview.dart';

const enabled = bool.fromEnvironment('ARGUS_CONTRACT_TEST');
void main() {
  test('real SV2 routes: configure 202 → JPEG Bearer → events cursor → ack; closing viewer never stops camera', () async {
    final raw = await http.get(
      Uri.parse('http://127.0.0.1:18761/__test__/pair-link'),
    );
    final link = PairingLink.parse(
      (jsonDecode(raw.body) as Map)['link'] as String,
    );
    final api = ApiClient();
    final session = await api.pair(link);
    final received = Completer<void>();
    final preview = CameraPreview(interval: const Duration(milliseconds: 30));
    preview.addListener(() {
      if (preview.frame != null && !received.isCompleted) received.complete();
    });
    try {
      final accepted = await api.configureCamera(
        session,
        'rtsp://camera.invalid:554/demo',
        'Contract test',
      );
      expect(accepted.requestId, startsWith('req-'));
      await Future<void>.delayed(const Duration(milliseconds: 200));
      expect((await api.getStatus(session)).cameraState, 'CONNECTED');
      final noAuth = await http.get(
        session.server.resolve('/api/v1/preview.jpg'),
      );
      expect(noAuth.statusCode, 401);
      preview.start(session);
      await received.future.timeout(const Duration(seconds: 5));
      expect(preview.frame!.length, greaterThan(100));
      preview.stop();
      final state = await http.get(session.server.resolve('/__test__/state'));
      expect((jsonDecode(state.body) as Map)['stop_calls'], 0);
      final eventId = await api.sendTest(session);
      final page = await api.listEvents(session);
      expect(page.events.any((event) => event.eventId == eventId), true);
      await api.acknowledge(session, eventId);
      await api.acknowledge(session, eventId); // Backend ack is idempotent.
      final after = await api.listEvents(session);
      expect(
        after.events.firstWhere((event) => event.eventId == eventId).ackAt,
        isNotNull,
      );
      await api.revoke(session);
      final denied = await http.get(
        session.server.resolve('/api/v1/preview.jpg'),
        headers: {'Authorization': 'Bearer ${session.deviceSecret}'},
      );
      expect(denied.statusCode, 401);
    } finally {
      preview.dispose();
      api.close();
    }
  }, skip: !enabled);
}
