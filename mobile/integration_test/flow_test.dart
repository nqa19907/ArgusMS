import 'dart:convert';

import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:integration_test/integration_test.dart';
import 'package:mobile/app_controller.dart';
import 'package:mobile/main.dart';
import 'package:mobile/models.dart';
import 'package:mobile/screens/alert_screen.dart';
import 'package:mobile/screens/home_screen.dart';
import 'package:mobile/screens/pair_screen.dart';
import 'package:mobile/services/alert_coordinator.dart';
import 'package:mobile/services/api_client.dart';
import 'package:mobile/services/notification_service.dart';
import 'package:mobile/widgets/camera_form.dart';

import '../test/support/fakes.dart';

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();

  testWidgets(
    'Android pairs, shows camera status, acknowledges and switches backend',
    (tester) async {
      final store = MemoryStore()..value = null;
      final notifications = FakeNotifications();
      final app = AppController(store: store, notifications: notifications);
      final backend = ApiClient();
      addTearDown(backend.close);
      addTearDown(app.dispose);

      await tester.pumpWidget(ArgusApp(controller: app));
      final first = await _pair(tester, app, 18764);

      await _tap(tester, find.byKey(const ValueKey('tab-camera')));
      final camera = find.byType(CameraForm);
      await _reveal(tester, camera);
      final url = find
          .descendant(of: camera, matching: find.byType(EditableText))
          .last;
      await tester.ensureVisible(url);
      await tester.enterText(url, 'rtsp://camera.invalid:554/week4');
      FocusManager.instance.primaryFocus?.unfocus();
      await tester.pump();
      final previousRevision = app.cameraRevision;
      await _tap(tester, find.text('Kết nối camera'));
      await _until(
        tester,
        () => app.cameraRevision > previousRevision && !app.cameraBusy,
        'camera form submits',
      );
      expect(app.cameraError, isNull);
      await _until(
        tester,
        () => !app.cameraPending && app.status?.cameraState == 'CONNECTED',
        'camera fixture is connected',
      );
      expect(app.status?.aiMode, 'mock');

      final eventId = await backend.sendTest(first);
      await _until(tester, () => app.showAlert, 'alert opens from WebSocket');
      expect(find.byType(AlertScreen), findsOneWidget);
      expect(app.lastEvent?.eventId, eventId);
      expect(app.lastEvent?.isTest, true);

      await _tap(tester, find.text('Tắt âm thanh'));
      expect(app.alerts.selected?.silenced, true);
      await _tap(tester, find.text('Đã xem'));
      await _until(
        tester,
        () => app.alerts.selected?.ackState == AckState.confirmed,
        'acknowledgement is confirmed',
      );
      final saved = (await backend.listEvents(first)).events;
      expect(
        saved.singleWhere((event) => event.eventId == eventId).ackAt,
        isNotNull,
      );

      await tester.tap(find.byTooltip('Quay lại'));
      await tester.pump();
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.paused);
      final String missedId;
      try {
        expect(app.foreground, false);
        missedId = await backend.sendTest(first);
      } finally {
        tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
        tester.binding.handleAppLifecycleStateChanged(
          AppLifecycleState.inactive,
        );
        tester.binding.handleAppLifecycleStateChanged(
          AppLifecycleState.resumed,
        );
      }
      await _until(
        tester,
        () =>
            app.alerts.entries.any((entry) => entry.event.eventId == missedId),
        'history is restored on resume',
      );
      expect(find.byType(HomeScreen), findsOneWidget);

      await app.unpair();
      await _until(
        tester,
        () => find.byType(PairScreen).evaluate().isNotEmpty,
        'revocation returns to pairing screen',
      );
      expect(await store.loadPairing(), isNull);
      await expectLater(
        backend.getStatus(first),
        throwsA(
          isA<ApiException>().having(
            (error) => error.statusCode,
            'HTTP status',
            401,
          ),
        ),
      );

      final second = await _pair(tester, app, 18765);
      expect(second.installationId, isNot(first.installationId));
      notifications.input.add(
        PushMessage(
          RemoteMessage(
            data: {
              'schema_version': '1',
              'type': 'fall.confirmed',
              'event_id': eventId,
              'installation_id': first.installationId,
              'camera_id': 'living_room',
              'confirmed_at': DateTime.now().toUtc().toIso8601String(),
              'is_test': 'true',
            },
          ),
          opened: true,
        ),
      );
      await tester.pump(const Duration(milliseconds: 100));
      expect(find.byType(HomeScreen), findsOneWidget);
      expect(
        app.alerts.entries.map((entry) => entry.event.eventId),
        isNot(contains(eventId)),
      );

      final secondEventId = await backend.sendTest(second);
      await _until(
        tester,
        () => app.showAlert,
        'second backend delivers an alert',
      );
      expect(app.lastEvent?.eventId, secondEventId);
      expect(app.lastEvent?.installationId, second.installationId);
      await tester.tap(find.byTooltip('Quay lại'));
      await tester.pumpAndSettle();
      await tester.pumpWidget(const SizedBox.shrink());
    },
    skip: !const bool.fromEnvironment('ARGUS_ANDROID_FLOW'),
  );
}

Future<PairingSession> _pair(
  WidgetTester tester,
  AppController app,
  int port,
) async {
  await _until(
    tester,
    () => find.byType(PairScreen).evaluate().isNotEmpty,
    'pairing screen is visible',
  );
  final endpoint = Uri.http('127.0.0.1:$port', '/__test__/pair-link');
  final response = await http.get(endpoint).timeout(const Duration(seconds: 5));
  expect(response.statusCode, 200);
  final link = jsonObject(jsonDecode(response.body))['link'] as String;
  await tester.enterText(find.byType(EditableText), link);
  await _tap(tester, find.text('Ghép thiết bị'));
  await _until(
    tester,
    () => app.backendOnline && app.wsState == 'Đã kết nối',
    'status and WebSocket are ready on port $port',
  );
  expect(find.byType(HomeScreen), findsOneWidget);
  return app.pairing!;
}

Future<void> _until(
  WidgetTester tester,
  bool Function() ready,
  String reason,
) async {
  final wait = Stopwatch()..start();
  while (!ready() && wait.elapsed < const Duration(seconds: 15)) {
    await tester.pump(const Duration(milliseconds: 100));
  }
  await tester.pump();
  expect(ready(), true, reason: reason);
}

Future<void> _reveal(WidgetTester tester, Finder target) async {
  if (target.evaluate().isEmpty) {
    await tester.scrollUntilVisible(
      target,
      240,
      scrollable: find.byType(Scrollable).first,
    );
  }
  await tester.ensureVisible(target);
}

Future<void> _tap(WidgetTester tester, Finder target) async {
  await _reveal(tester, target);
  await tester.tap(target);
  await tester.pump();
}
