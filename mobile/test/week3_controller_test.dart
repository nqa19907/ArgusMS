import 'dart:async';
import 'dart:convert';

import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:mobile/app_controller.dart';
import 'package:mobile/fixtures.dart';
import 'package:mobile/models.dart';
import 'package:mobile/services/alert_coordinator.dart';
import 'package:mobile/services/api_client.dart';
import 'package:mobile/services/notification_service.dart';

import 'support/fakes.dart';

http.Response _json(JsonMap body, [int code = 200]) => http.Response(
  jsonEncode(body),
  code,
  headers: {'content-type': 'application/json; charset=utf-8'},
);

http.Response _history(int cursor, List<JsonMap> events) =>
    _json({'schema_version': 1, 'next_cursor': cursor, 'events': events});

void main() {
  test(
    'deleting history persists across restart without deleting backend events',
    () async {
      final store = MemoryStore();
      final raw = {...eventFixture(), 'cursor': 1};
      AppController makeApp(FakeWs ws) => AppController(
        store: store,
        ws: ws,
        notifications: FakeNotifications(),
        alerts: AlertCoordinator(),
        api: ApiClient(
          client: MockClient((request) async {
            expect(request.method, isNot('DELETE'));
            if (request.url.path == '/api/v1/events') {
              final after = int.parse(request.url.queryParameters['after']!);
              return _history(1, after == 0 ? [raw] : []);
            }
            return _json(statusFixture());
          }),
        ),
      );
      final first = makeApp(FakeWs());
      await first.initialize();
      await flush();
      first.deleteEvent(raw['event_id'] as String);
      await flush();
      expect(first.alerts.entries, isEmpty);
      expect((store.alertState!['entries'] as List).single['hidden'], true);
      first.dispose();
      await flush();

      final ws = FakeWs();
      final second = makeApp(ws);
      await second.initialize();
      await flush();
      ws.input.add(raw);
      await flush();
      expect(second.alerts.entries, isEmpty);
      expect(second.showAlert, false);
      ws.input.add({...raw, 'event_id': 'evt-new'});
      await flush();
      expect(second.alerts.entries.single.event.eventId, 'evt-new');
      second.closeAlert();
      second.clearEventHistory();
      await flush();
      expect(second.alerts.entries, isEmpty);
      expect(
        (store.alertState!['entries'] as List).every(
          (entry) => entry['hidden'] == true,
        ),
        true,
      );
      second.dispose();
      await flush();
    },
  );

  test(
    'notification tap looks up the named event with Bearer and stays quiet',
    () async {
      final alarm = FakeAlarm();
      final ws = FakeWs();
      final push = FakeNotifications();
      final target = {...eventFixture(), 'event_id': 'evt-tapped', 'cursor': 1};
      final later = {...eventFixture(), 'event_id': 'evt-later', 'cursor': 2};
      var available = false;
      var lookups = 0;
      final app = AppController(
        store: MemoryStore(),
        ws: ws,
        notifications: push,
        alerts: AlertCoordinator(alarm: alarm),
        api: ApiClient(
          client: MockClient((request) async {
            if (request.url.path != '/api/v1/events') {
              return _json(statusFixture());
            }
            if (!available) return _history(0, []);
            lookups++;
            expect(
              request.headers['authorization'],
              'Bearer ${savedSession.deviceSecret}',
            );
            return _history(2, [target, later]);
          }),
        ),
      );
      await app.initialize();
      await flush();
      ws.input.add(eventFixture());
      await flush();
      expect(alarm.played, hasLength(1));
      app.setForeground(false);
      expect(alarm.stops, 1);
      available = true;
      final data = {
        'schema_version': '1',
        'type': 'fall.confirmed',
        'installation_id': savedSession.installationId,
        'event_id': 'evt-tapped',
      };
      push.input.add(
        PushMessage(
          RemoteMessage(
            data: {...data, 'installation_id': 'wrong-installation'},
          ),
          opened: true,
        ),
      );
      await flush();
      expect(lookups, 0);
      push.input.add(PushMessage(RemoteMessage(data: data), opened: true));
      await flush();
      expect(lookups, 1);
      expect(app.showAlert, true);
      expect(app.lastEvent?.eventId, target['event_id']);
      expect(app.openedPushCount, 1);
      expect(alarm.played, hasLength(1));
      app.dispose();
      await flush();
    },
  );

  test(
    'restart restores history, cursor and mute; unpair clears the cache',
    () async {
      final store = MemoryStore();
      final raw = {...eventFixture(), 'cursor': 1};
      final cursors = <int>[];
      AppController makeApp(FakeWs ws) => AppController(
        store: store,
        ws: ws,
        notifications: FakeNotifications(),
        alerts: AlertCoordinator(),
        api: ApiClient(
          client: MockClient((request) async {
            if (request.method == 'DELETE') return http.Response('', 204);
            if (request.url.path != '/api/v1/events') {
              return _json(statusFixture());
            }
            final after = int.parse(request.url.queryParameters['after']!);
            cursors.add(after);
            return _history(1, after == 0 ? [raw] : []);
          }),
        ),
      );
      final first = makeApp(FakeWs());
      await first.initialize();
      await flush();
      first.setSoundEnabled(false);
      await flush();
      first.dispose();
      await flush();
      final ws = FakeWs();
      final second = makeApp(ws);
      await second.initialize();
      await flush();
      expect(cursors, [0, 1]);
      expect(second.soundEnabled, false);
      expect(second.alerts.entries.single.event.eventId, raw['event_id']);
      ws.input.add(raw);
      await flush();
      expect(second.showAlert, false);
      expect(second.alerts.entries, hasLength(1));
      await second.unpair();
      expect(store.alertState, isNull);
      expect(store.value, isNull);
      expect(second.alerts.entries, isEmpty);
      second.dispose();
      await flush();
    },
  );

  test(
    'failed sound update stays pending and latest token uses stored mute',
    () async {
      final store = MemoryStore();
      final push = FakeNotifications()
        ..allowed = true
        ..endpoint = 'original-token';
      final updates = <JsonMap>[];
      final offlineUpdate = Completer<http.Response>();
      final accepted = {
        'schema_version': 1,
        'device_id': savedSession.deviceId,
        'push_registered': true,
      };
      final app = AppController(
        store: store,
        ws: FakeWs(),
        notifications: push,
        api: ApiClient(
          client: MockClient((request) async {
            if (request.url.path == '/api/v1/events') return _history(0, []);
            if (request.method != 'PUT') return _json(statusFixture());
            updates.add(jsonObject(jsonDecode(request.body)));
            if (updates.length == 2) return offlineUpdate.future;
            return _json({
              ...accepted,
              'sound_enabled': updates.last['sound_enabled'],
            });
          }),
        ),
      );
      await app.initialize();
      await flush();
      expect(app.pushSynced, true);
      app.setSoundEnabled(false);
      await flush();
      expect(app.soundEnabled, false);
      expect(app.pushSynced, false);
      expect(store.alertState?['sound_enabled'], false);
      offlineUpdate.complete(_json({}, 503));
      await flush();
      expect(app.pushSynced, false);
      expect(app.pushError, contains('503'));
      push.refreshToken('refreshed-token');
      await flush();
      expect(app.pushSynced, true);
      expect(updates.map((request) => request['sound_enabled']), [
        true,
        false,
        false,
      ]);
      expect(updates.last['push_value'], 'refreshed-token');
      app.dispose();
      await flush();
    },
  );
}
