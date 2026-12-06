import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/app_controller.dart';
import 'package:mobile/main.dart';
import 'package:mobile/models.dart';
import 'package:mobile/fixtures.dart';
import 'package:mobile/services/alert_coordinator.dart';
import 'package:mobile/widgets/camera_form.dart';

import 'support/fakes.dart';

void main() {
  testWidgets(
    'tabs isolate device details and preserve camera and alert navigation',
    (tester) async {
      tester.view.devicePixelRatio = 1;
      tester.view.physicalSize = const Size(390, 844);
      addTearDown(tester.view.resetDevicePixelRatio);
      addTearDown(tester.view.resetPhysicalSize);
      final alerts = AlertCoordinator()..reset(savedSession.installationId);
      final app =
          AppController(
              store: MemoryStore(),
              ws: FakeWs(),
              notifications: FakeNotifications(),
              alerts: alerts,
            )
            ..loading = false
            ..pairing = savedSession;
      addTearDown(app.dispose);
      await tester.pumpWidget(ArgusApp(controller: app, initialize: false));

      Future<void> openTab(String tab) async {
        await tester.tap(find.byKey(ValueKey('tab-$tab')));
        await tester.pumpAndSettle();
      }

      expect(find.byType(CameraForm), findsNothing);
      expect(find.text(savedSession.deviceId), findsNothing);
      await openTab('camera');
      final address = find
          .descendant(
            of: find.byType(CameraForm),
            matching: find.byType(EditableText),
          )
          .last;
      await tester.ensureVisible(address);
      await tester.enterText(address, 'rtsp://camera.invalid/live');
      await openTab('settings');
      expect(find.text(savedSession.deviceId), findsOneWidget);
      expect(find.text(savedSession.installationId), findsOneWidget);
      expect(find.text(savedSession.server.toString()), findsOneWidget);
      expect(find.text(savedSession.deviceSecret), findsNothing);

      await openTab('camera');
      expect(
        tester.widget<EditableText>(address).controller.text,
        'rtsp://camera.invalid/live',
      );
      final event = FallEvent.fromJson(eventFixture());
      alerts.handleEvent(event, 'fixture', foreground: false, replay: true);
      await openTab('history');
      expect(find.text('Sự kiện gần đây'), findsOneWidget);
      await tester.tap(find.text('Thông báo thử'));
      await tester.pumpAndSettle();
      expect(find.text('THÔNG BÁO THỬ'), findsOneWidget);
      await tester.tap(find.byTooltip('Quay lại'));
      await tester.pumpAndSettle();
      expect(find.text('Sự kiện gần đây'), findsOneWidget);
      expect(find.byType(CameraForm), findsNothing);

      await tester.tap(find.byTooltip('Xóa sự kiện'));
      await tester.pumpAndSettle();
      expect(find.text('Chưa có cảnh báo.'), findsOneWidget);
    },
  );

  testWidgets('offline demo is labeled and camera/AI states stay separate', (
    tester,
  ) async {
    final controller = AppController(alerts: AlertCoordinator())
      ..loading = false;
    await tester.pumpWidget(
      ArgusApp(controller: controller, initialize: false),
    );
    expect(find.text('Ghép thiết bị'), findsOneWidget);
    await tester.scrollUntilVisible(
      find.text('Xem demo dữ liệu mẫu'),
      200,
      scrollable: find.byType(Scrollable).first,
    );
    await tester.tap(find.text('Xem demo dữ liệu mẫu'));
    await tester.pumpAndSettle();
    expect(find.textContaining('DỮ LIỆU MẪU'), findsOneWidget);
    controller.cycleDemo();
    await tester.pump();
    await tester.scrollUntilVisible(
      find.text('Camera có hình nhưng nhận diện không hoạt động.'),
      200,
      scrollable: find.byType(Scrollable).first,
    );
    expect(
      find.text('Camera có hình nhưng nhận diện không hoạt động.'),
      findsOneWidget,
    );
    controller.demoEvent();
    await tester.pump();
    await tester.scrollUntilVisible(
      find.text('THÔNG BÁO THỬ'),
      200,
      scrollable: find.byType(Scrollable).first,
    );
    expect(find.text('THÔNG BÁO THỬ'), findsOneWidget);
    await tester.pumpWidget(const SizedBox.shrink());
    controller.dispose();
    await tester.pump();
  });
}
