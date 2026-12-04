import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:mobile/config.dart';
import 'package:mobile/fixtures.dart';
import 'package:mobile/models.dart';
import 'package:mobile/services/api_client.dart';

final session = PairingSession(
  server: Uri.parse('http://localhost:8000'),
  deviceId: 'dev-test',
  deviceSecret: 'fixture-secret',
  installationId: 'installation-demo',
);
void main() {
  test('validate RTSP without including private URL in errors', () {
    expect(
      validateRtspUrl('rtsp://user:pass@camera:554/live'),
      'rtsp://user:pass@camera:554/live',
    );
    for (final url in [
      'https://camera/live',
      'rtsp://',
      'rtsp://user:secret@camera/a b',
    ]) {
      try {
        validateRtspUrl(url);
        fail('should reject');
      } on FormatException catch (e) {
        expect(e.message.contains('secret'), false);
      }
    }
  });
  test('PUT camera expects 202 CONNECTING, not immediate CONNECTED', () async {
    final api = ApiClient(
      client: MockClient((request) async {
        expect(request.method, 'PUT');
        expect(request.url.path, '/api/v1/camera');
        expect(jsonDecode(request.body), {
          'rtsp_url': 'rtsp://camera:554/live',
          'label': 'Phòng khách',
        });
        expect(request.headers['Authorization'], 'Bearer fixture-secret');
        return http.Response(
          '{"schema_version":1,"state":"CONNECTING","request_id":"req-fixture"}',
          202,
        );
      }),
    );
    expect(
      (await api.configureCamera(
        session,
        'rtsp://camera:554/live',
        'Phòng khách',
      )).requestId,
      'req-fixture',
    );
    api.close();
  });
  test('event list cursor is numeric and ack targets exact event', () async {
    final event = eventFixture();
    final api = ApiClient(
      client: MockClient((request) async {
        if (request.method == 'GET') {
          expect(request.url.queryParameters['after'], '12');
          return http.Response(
            jsonEncode({
              'schema_version': 1,
              'events': [
                {...event, 'cursor': 13},
              ],
              'next_cursor': 13,
            }),
            200,
            headers: {'content-type': 'application/json; charset=utf-8'},
          );
        }
        expect(request.url.path, '/api/v1/events/${event['event_id']}/ack');
        return http.Response(
          jsonEncode({
            'schema_version': 1,
            'event_id': event['event_id'],
            'ack_at': '2026-12-03T00:00:01Z',
          }),
          200,
          headers: {'content-type': 'application/json; charset=utf-8'},
        );
      }),
    );
    final page = await api.listEvents(session, after: 12);
    expect(page.nextCursor, 13);
    await api.acknowledge(session, page.events.single.eventId);
    api.close();
  });
  test('ack rejects an invalid acknowledgment timestamp', () async {
    final api = ApiClient(
      client: MockClient(
        (_) async => http.Response(
          jsonEncode({
            'schema_version': 1,
            'event_id': 'evt-1',
            'ack_at': 'not-a-timestamp',
          }),
          200,
        ),
      ),
    );
    addTearDown(api.close);
    await expectLater(api.acknowledge(session, 'evt-1'), throwsFormatException);
  });
  test('optional event fields may be absent/null; wrong types/timezone/schema rejected', () {
    final raw = eventFixture();
    expect(
      FallEvent.fromJson({...raw, 'reasons': null, 'score': null}).reasons,
      isEmpty,
    );
    expect(
      () => FallEvent.fromJson({
        ...raw,
        'reasons': ['ok', 4],
      }),
      throwsFormatException,
    );
    expect(
      () => FallEvent.fromJson({...raw, 'confirmed_at': '2026-11-13T01:00:00'}),
      throwsFormatException,
    );
    expect(
      () => FallEvent.fromJson({...raw, 'schema_version': 1.0}),
      throwsFormatException,
    );
  });
}
