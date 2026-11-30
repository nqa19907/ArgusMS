import 'dart:async';
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:mobile/app_controller.dart';
import 'package:mobile/fixtures.dart';
import 'package:mobile/services/api_client.dart';

import 'support/fakes.dart';

void main() {
  test('202 waits for NEW status; a status request before PUT cannot confirm new camera', () async {
    final oldStatus = Completer<http.Response>();
    var gets = 0;
    var camera = 'CONNECTING';
    final app = AppController(
      store: MemoryStore(),
      ws: FakeWs(),
      notifications: FakeNotifications(),
      api: ApiClient(
        client: MockClient((request) async {
          if (request.url.path == '/api/v1/events') {
            return http.Response(
              '{"schema_version":1,"events":[],"next_cursor":0}',
              200,
              headers: {'content-type': 'application/json; charset=utf-8'},
            );
          }
          if (request.method == 'PUT') {
            return http.Response(
              '{"schema_version":1,"state":"CONNECTING","request_id":"req-1"}',
              202,
            );
          }
          gets++;
          if (gets == 1) return oldStatus.future;
          return http.Response(jsonEncode(statusFixture(camera: camera)), 200);
        }),
      ),
    );
    await app.initialize();
    await flush();
    await app.configureCamera('rtsp://camera:554/live', 'Lab');
    expect(app.cameraPending, true);
    expect(app.status, isNull);
    oldStatus.complete(
      http.Response(jsonEncode(statusFixture(camera: 'CONNECTED')), 200),
    );
    await flush();
    expect(app.status?.cameraState, 'CONNECTING');
    expect(app.cameraPending, true);
    camera = 'CONNECTED';
    await app.refresh();
    expect(app.cameraPending, false);
    expect(app.status?.cameraState, 'CONNECTED');
    app.dispose();
    await flush();
  });
  test('candidate cannot create confirmed alert; history sync does not open a popup', () async {
    final ws = FakeWs();
    final raw = eventFixture();
    final app = AppController(
      store: MemoryStore(),
      ws: ws,
      notifications: FakeNotifications(),
      api: ApiClient(
        client: MockClient(
          (request) async => http.Response(
            jsonEncode(
              request.url.path == '/api/v1/events'
                  ? {
                      'schema_version': 1,
                      'events': [
                        {...raw, 'cursor': 1},
                      ],
                      'next_cursor': 1,
                    }
                  : statusFixture(),
            ),
            200,
            headers: {'content-type': 'application/json; charset=utf-8'},
          ),
        ),
      ),
    );
    await app.initialize();
    await flush();
    expect(app.alerts.entries.length, 1);
    expect(app.showAlert, false);
    ws.input.add({
      ...raw,
      'type': 'fall.candidate',
      'event_id': 'evt-not-confirmed',
    });
    await flush();
    expect(app.alerts.entries.length, 1);
    expect(app.showAlert, false);
    app.openAlert(raw['event_id'] as String);
    expect(app.showAlert, true);
    app.dispose();
    await flush();
  });
}
