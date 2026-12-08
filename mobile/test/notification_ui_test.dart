import 'dart:async';
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mobile/app_controller.dart';
import 'package:mobile/main.dart';
import 'package:mobile/models.dart';
import 'package:mobile/services/alert_coordinator.dart';
import 'package:mobile/services/api_client.dart';

import 'support/fakes.dart';

class _NotificationsWithSettings extends FakeNotifications {
  int settingsAttempts = 0;
  bool settingsUnavailable = false;

  @override
  Future<void> openSettings() async {
    settingsAttempts++;
    if (settingsUnavailable) throw StateError('settings unavailable');
  }
}

http.Response _accepted({bool soundEnabled = true}) => http.Response(
  jsonEncode({
    'schema_version': 1,
    'device_id': savedSession.deviceId,
    'push_registered': true,
    'sound_enabled': soundEnabled,
  }),
  200,
  headers: {'content-type': 'application/json'},
);

Future<void> _show(
  WidgetTester tester,
  AppController app,
  Finder target,
) async {
  await tester.pumpWidget(ArgusApp(controller: app, initialize: false));
  await tester.tap(find.byKey(const ValueKey('tab-settings')));
  await tester.pumpAndSettle();
  await tester.tap(find.widgetWithText(ListTile, 'Thông báo'));
  await tester.pumpAndSettle();
  await tester.ensureVisible(target);
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('disabled permission points to Android notification settings', (
    tester,
  ) async {
    final notifications = _NotificationsWithSettings()..ready = true;
    final app =
        AppController(
            store: MemoryStore(),
            ws: FakeWs(),
            notifications: notifications,
            alerts: AlertCoordinator(),
            api: ApiClient(
              client: MockClient((_) async {
                fail('Opening notification settings must not call the API.');
              }),
            ),
          )
          ..loading = false
          ..pairing = savedSession;
    addTearDown(app.dispose);

    final settings = find.text('Mở cài đặt thông báo Android');
    await _show(tester, app, settings);
    expect(find.textContaining('Bật quyền thông báo'), findsOneWidget);
    expect(find.text('Thử lại'), findsNothing);
    expect(find.text('Thông báo đã sẵn sàng.'), findsNothing);

    await tester.tap(settings);
    await tester.pumpAndSettle();
    expect(notifications.settingsAttempts, 1);
    notifications.settingsUnavailable = true;
    await tester.tap(settings);
    await tester.pumpAndSettle();
    expect(notifications.settingsAttempts, 2);
    expect(find.textContaining('bật thông báo cho ArgusMS'), findsOneWidget);
  });

  testWidgets(
    'retry recovers setup and the sound switch syncs the preference',
    (tester) async {
      final pendingRetry = Completer<http.Response>();
      final updates = <JsonMap>[];
      final app =
          AppController(
              store: MemoryStore(),
              ws: FakeWs(),
              notifications: FakeNotifications()
                ..ready = true
                ..allowed = true
                ..endpoint = 'fixture-token',
              alerts: AlertCoordinator(),
              api: ApiClient(
                client: MockClient((request) async {
                  expect(request.method, 'PUT');
                  updates.add(jsonObject(jsonDecode(request.body)));
                  return switch (updates.length) {
                    1 => http.Response('{}', 503),
                    2 => await pendingRetry.future,
                    _ => _accepted(
                      soundEnabled: updates.last['sound_enabled'] as bool,
                    ),
                  };
                }),
              ),
            )
            ..loading = false
            ..pairing = savedSession;
      addTearDown(app.dispose);

      await app.registerPush(prompt: false);
      final retry = find.text('Thử lại');
      await _show(tester, app, retry);
      expect(find.textContaining('Chưa thiết lập xong'), findsOneWidget);
      expect(find.textContaining('503'), findsNothing);
      expect(find.textContaining('FCM'), findsNothing);
      expect(find.text('Yêu cầu backend gửi thử'), findsNothing);

      await tester.tap(retry);
      await tester.pump();
      expect(updates, hasLength(2));
      expect(find.text('Đang thiết lập thông báo…'), findsOneWidget);
      expect(retry, findsNothing);
      pendingRetry.complete(_accepted());
      await tester.pumpAndSettle();
      expect(find.text('Thông báo đã sẵn sàng.'), findsOneWidget);

      final sound = find.widgetWithText(SwitchListTile, 'Âm thanh cảnh báo');
      await tester.ensureVisible(sound);
      await tester.tap(sound);
      await tester.pumpAndSettle();
      expect(tester.widget<SwitchListTile>(sound).value, false);
      expect(updates.map((body) => body['sound_enabled']), [true, true, false]);
      expect(find.text('Thông báo đã sẵn sàng.'), findsOneWidget);
    },
  );
}
