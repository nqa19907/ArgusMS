import 'dart:convert';

import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/app_controller.dart';
import 'package:mobile/main.dart';
import 'package:mobile/models.dart';
import 'package:mobile/fixtures.dart';
import 'package:mobile/services/alert_coordinator.dart';
import 'package:mobile/services/api_client.dart';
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
      final event = FallEvent.fromJson(eventFixture());
      var ackCalls = 0;
      final app =
          AppController(
              store: MemoryStore(),
              ws: FakeWs(),
              notifications: FakeNotifications(),
              alerts: alerts,
              api: ApiClient(
                client: MockClient((request) async {
                  expect(
                    request.url.path,
                    '/api/v1/events/${event.eventId}/ack',
                  );
                  if (++ackCalls == 1) return http.Response('{}', 503);
                  return http.Response(
                    jsonEncode({
                      'schema_version': 1,
                      'event_id': event.eventId,
                      'ack_at': '2026-12-07T12:00:00Z',
                    }),
                    200,
                  );
                }),
              ),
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
      alerts.handleEvent(event, 'fixture', foreground: false, replay: true);
      await openTab('history');
      expect(find.text('Sự kiện gần đây'), findsOneWidget);
      expect(find.textContaining('Chưa xem'), findsOneWidget);
      await tester.tap(find.text('Thông báo thử'));
      await tester.pumpAndSettle();
      expect(find.text('THÔNG BÁO THỬ'), findsOneWidget);
      expect(find.text('Chưa xem'), findsOneWidget);
      expect(find.text('Tắt âm thanh').hitTestable(), findsOneWidget);
      expect(find.text('Đã xem').hitTestable(), findsOneWidget);
      await tester.tap(find.text('Đã xem'));
      await tester.pumpAndSettle();
      expect(find.text('Đã xem · Chờ đồng bộ'), findsOneWidget);
      expect(find.text('Gửi lại xác nhận'), findsOneWidget);
      await tester.tap(find.byTooltip('Quay lại'));
      await tester.pumpAndSettle();
      expect(find.textContaining('Đã xem · Chờ đồng bộ'), findsOneWidget);
      await tester.tap(find.text('Thông báo thử'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Gửi lại xác nhận'));
      await tester.pumpAndSettle();
      expect(find.text('Đã xác nhận'), findsOneWidget);
      expect(ackCalls, 2);
      await tester.tap(find.byTooltip('Quay lại'));
      await tester.pumpAndSettle();
      expect(find.text('Sự kiện gần đây'), findsOneWidget);
      expect(find.textContaining('Đã xác nhận'), findsOneWidget);
      expect(find.byType(CameraForm), findsNothing);

      final clearHistory = find.text('Xóa tất cả sự kiện');
      await tester.tap(clearHistory);
      await tester.pumpAndSettle();
      await tester.tap(find.text('Hủy'));
      await tester.pumpAndSettle();
      expect(find.text('Thông báo thử'), findsOneWidget);
      await tester.tap(clearHistory);
      await tester.pumpAndSettle();
      await tester.tap(find.text('Xóa tất cả'));
      await tester.pumpAndSettle();
      expect(find.text('Chưa có cảnh báo.'), findsOneWidget);
    },
  );

  testWidgets('overview puts a disconnected camera first and links to setup', (
    tester,
  ) async {
    final app =
        AppController(
            store: MemoryStore(),
            ws: FakeWs(),
            notifications: FakeNotifications()..ready = true,
            alerts: AlertCoordinator(),
          )
          ..loading = false
          ..pairing = savedSession
          ..backendOnline = true
          ..status = SystemStatus.fromJson(
            statusFixture(camera: 'ERROR', ai: 'READY'),
          );
    addTearDown(app.dispose);
    await tester.pumpWidget(ArgusApp(controller: app, initialize: false));
    expect(find.text('Camera mất kết nối'), findsOneWidget);
    expect(find.text('Giám sát đang chạy'), findsNothing);
    expect(find.text('Đang chờ hình camera'), findsOneWidget);
    expect(find.text('Cần bật quyền thông báo Android'), findsOneWidget);
    await tester.tap(find.text('Xem camera'));
    await tester.pumpAndSettle();
    expect(find.text('Cấu hình camera').hitTestable(), findsOneWidget);
  });

  testWidgets('overview opens camera and notifications as separate pages', (
    tester,
  ) async {
    JsonMap setupStatus(String camera) =>
        statusFixture(camera: camera)
          ..['notifications'] = {'configured': true, 'last_send_state': 'idle'};

    final app =
        AppController(
            store: MemoryStore(),
            ws: FakeWs(),
            notifications: FakeNotifications()..ready = true,
            alerts: AlertCoordinator()..reset(savedSession.installationId),
            api: ApiClient(
              client: MockClient(
                (_) async =>
                    http.Response(jsonEncode(setupStatus('CONNECTED')), 200),
              ),
            ),
          )
          ..loading = false
          ..pairing = savedSession
          ..backendOnline = true
          ..status = SystemStatus.fromJson(setupStatus('STOPPED'));
    addTearDown(app.dispose);
    await tester.pumpWidget(ArgusApp(controller: app, initialize: false));

    expect(find.textContaining('Bước '), findsNothing);
    await tester.tap(find.text('Mở cấu hình camera'));
    await tester.pumpAndSettle();
    expect(find.text('Cấu hình camera').hitTestable(), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('tab-overview')));
    await tester.pumpAndSettle();

    await app.refresh();
    await tester.pumpAndSettle();
    final notificationSettings = find.text('Thông báo trên điện thoại');
    await tester.ensureVisible(notificationSettings);
    await tester.pumpAndSettle();
    await tester.tap(notificationSettings);
    await tester.pumpAndSettle();
    expect(find.text('Mở cài đặt thông báo Android'), findsOneWidget);
    expect(find.byType(NavigationBar), findsNothing);
    expect(find.text('Thông tin thiết bị'), findsNothing);

    app.alerts.handleEvent(
      FallEvent.fromJson(eventFixture()),
      'fixture',
      foreground: true,
    );
    await tester.pumpAndSettle();
    expect(find.text('THÔNG BÁO THỬ'), findsOneWidget);
    await tester.tap(find.byTooltip('Quay lại'));
    await tester.pumpAndSettle();
    expect(find.text('Mở cài đặt thông báo Android'), findsOneWidget);

    await tester.binding.handlePopRoute();
    await tester.pumpAndSettle();
    expect(find.text('Hệ thống giám sát'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('tab-settings')));
    await tester.pumpAndSettle();
    expect(find.text('Thông tin thiết bị'), findsOneWidget);
    await tester.tap(find.widgetWithText(ListTile, 'Thông báo'));
    await tester.pumpAndSettle();
    expect(find.text('Mở cài đặt thông báo Android'), findsOneWidget);
    await tester.tap(find.byTooltip('Quay lại'));
    await tester.pumpAndSettle();
    expect(find.text('Thông tin thiết bị'), findsOneWidget);
  });

  testWidgets(
    'history pages local alerts and combines type and status filters',
    (tester) async {
      final alerts = AlertCoordinator()..reset(savedSession.installationId);
      for (var index = 0; index < 12; index++) {
        final time = DateTime.utc(2026, 12, 7, 12, index).toIso8601String();
        alerts.handleEvent(
          FallEvent.fromJson({
            ...eventFixture(),
            'event_id': 'history-$index',
            'confirmed_at': time,
            'is_test': index.isEven,
            if (index.isEven) 'ack_at': time,
          }),
          'fixture',
          foreground: false,
          replay: true,
        );
      }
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
      await tester.tap(find.byKey(const ValueKey('tab-history')));
      await tester.pumpAndSettle();

      Future<void> tapVisible(Finder target) async {
        await tester.ensureVisible(target);
        await tester.pumpAndSettle();
        final visibleTarget = target.hitTestable();
        expect(visibleTarget, findsOneWidget);
        await tester.tap(visibleTarget);
        await tester.pumpAndSettle();
      }

      final oldest = find.byKey(const ValueKey('history-0'));
      expect(find.text('Đang hiển thị 10/12 sự kiện'), findsOneWidget);
      expect(oldest, findsNothing);
      final more = find.text('Xem thêm sự kiện');
      await tapVisible(more);
      expect(find.text('Đang hiển thị 12/12 sự kiện'), findsOneWidget);
      expect(oldest, findsOneWidget);
      expect(more, findsNothing);

      await tapVisible(find.text('Bộ lọc'));
      Future<void> choose(String label) =>
          tapVisible(find.widgetWithText(ChoiceChip, label));

      await choose('Thông báo thử');
      expect(find.text('Đang hiển thị 6/6 sự kiện'), findsOneWidget);
      expect(find.byKey(const ValueKey('history-11')), findsNothing);
      await choose('Chưa xem');
      expect(find.text('Không có cảnh báo phù hợp.'), findsOneWidget);
      await choose('Đã xác nhận');
      expect(find.text('Đang hiển thị 6/6 sự kiện'), findsOneWidget);
      expect(find.text('Xóa tất cả sự kiện'), findsNothing);

      await tapVisible(find.text('Bỏ bộ lọc'));
      expect(find.text('Đang hiển thị 10/12 sự kiện'), findsOneWidget);
      expect(oldest, findsNothing);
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
    expect(find.textContaining('Bước '), findsNothing);
    expect(find.text('Kiểm tra kết nối máy chủ'), findsNothing);
    await tester.ensureVisible(find.text('Trợ giúp kết nối'));
    await tester.tap(find.text('Trợ giúp kết nối'));
    await tester.pumpAndSettle();
    expect(find.text('Kiểm tra kết nối máy chủ'), findsOneWidget);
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
