import 'dart:convert';

import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:mobile/app_controller.dart';
import 'package:mobile/fixtures.dart';
import 'package:mobile/services/alert_coordinator.dart';
import 'package:mobile/services/api_client.dart';
import 'package:mobile/services/notification_service.dart';

import 'support/fakes.dart';

void main() {
  test(
    'pause/resume does not create duplicate sockets and restores status',
    () async {
      final ws = FakeWs();
      final store = MemoryStore();
      final controller = AppController(
        ws: ws,
        store: store,
        notifications: FakeNotifications(),
        api: ApiClient(
          client: MockClient(
            (request) async => http.Response(
              jsonEncode(
                request.url.path == '/api/v1/events'
                    ? {'schema_version': 1, 'events': [], 'next_cursor': 0}
                    : statusFixture(),
              ),
              200,
            ),
          ),
        ),
      );
      await controller.initialize();
      await flush();
      expect(controller.backendOnline, true);
      expect(ws.connections, 1);
      controller.setForeground(false);
      controller.setForeground(false);
      expect(ws.stops, 1);
      controller.setForeground(true);
      controller.setForeground(true);
      await flush();
      expect(ws.connections, 2);
      controller.dispose();
      await flush();
    },
  );
  test(
    'revoked key clears secure pairing and stops realtime connection',
    () async {
      final ws = FakeWs();
      final store = MemoryStore();
      final controller = AppController(
        ws: ws,
        store: store,
        notifications: FakeNotifications(),
        api: ApiClient(
          client: MockClient((_) async => http.Response('{}', 401)),
        ),
      );
      await controller.initialize();
      await flush();
      expect(controller.pairing, isNull);
      expect(store.value, isNull);
      expect(controller.error, contains('thu hồi'));
      expect(ws.stops, greaterThan(0));
      controller.dispose();
      await flush();
    },
  );
  test(
    'same WS/FCM event is deduplicated; wrong installation is ignored',
    () async {
      final ws = FakeWs();
      final push = FakeNotifications();
      final controller = AppController(
        ws: ws,
        alerts: AlertCoordinator(),
        store: MemoryStore(),
        notifications: push,
        api: ApiClient(
          client: MockClient(
            (request) async => http.Response(
              jsonEncode(
                request.url.path == '/api/v1/events'
                    ? {'schema_version': 1, 'events': [], 'next_cursor': 0}
                    : statusFixture(),
              ),
              200,
            ),
          ),
        ),
      );
      await controller.initialize();
      await flush();
      final event = eventFixture();
      ws.input.add(event);
      await flush();
      expect(controller.eventSource, 'WebSocket');
      push.input.add(
        PushMessage(
          RemoteMessage(
            data: {...event, 'schema_version': '1', 'is_test': 'true'},
          ),
        ),
      );
      await flush();
      expect(controller.eventSource, 'WebSocket');
      ws.input.add({
        ...event,
        'event_id': 'another-event',
        'installation_id': 'wrong-backend',
      });
      await flush();
      expect(controller.lastEvent?.eventId, event['event_id']);
      controller.dispose();
      await flush();
    },
  );
}
