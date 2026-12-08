import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/app_controller.dart';
import 'package:mobile/fixtures.dart';
import 'package:mobile/models.dart';
import 'package:mobile/screens/camera_screen.dart';
import 'package:mobile/services/camera_preview.dart';
import 'package:mobile/widgets/camera_view.dart';

import 'support/fakes.dart';

class PreviewSpy extends CameraPreview {
  int starts = 0;
  int stops = 0;
  bool disposed = false;
  @override
  void start(PairingSession session) {
    starts++;
    active = true;
  }

  @override
  void stop() {
    stops++;
    active = false;
  }

  @override
  void dispose() {
    disposed = true;
    super.dispose();
  }
}

void main() {
  testWidgets(
    'viewer stops when hidden/background and disposes when leaving page',
    (tester) async {
      await tester.binding.setSurfaceSize(const Size(360, 800));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final session = PairingSession(
        server: Uri.parse('http://localhost:8000'),
        deviceId: 'dev-test',
        deviceSecret: 'fixture',
        installationId: 'installation-demo',
      );
      final preview = PreviewSpy();
      Widget view(
        bool active, {
        Orientation orientation = Orientation.landscape,
      }) => MaterialApp(
        home: Scaffold(
          body: CameraView(
            session: session,
            active: active,
            orientation: orientation,
            onUnauthorized: () {},
            previewFactory: () => preview,
          ),
        ),
      );
      await tester.pumpWidget(view(true));
      expect(preview.starts, 1);
      await tester.pumpWidget(view(true, orientation: Orientation.portrait));
      expect(preview.starts, 1);
      expect(preview.stops, 0);
      await tester.pumpWidget(view(true));
      expect(preview.starts, 1);
      expect(preview.stops, 0);
      await tester.pumpWidget(view(false));
      expect(preview.stops, 1);
      await tester.pumpWidget(view(true));
      expect(preview.starts, 2);
      await tester.pumpWidget(const SizedBox.shrink());
      expect(preview.disposed, true);
    },
  );

  testWidgets('camera preview uses the page width and switches aspect ratios', (
    tester,
  ) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(360, 800);
    addTearDown(tester.view.resetDevicePixelRatio);
    addTearDown(tester.view.resetPhysicalSize);
    final app =
        AppController(
            store: MemoryStore(),
            ws: FakeWs(),
            notifications: FakeNotifications(),
          )
          ..pairing = savedSession
          ..backendOnline = true
          ..status = SystemStatus.fromJson(statusFixture(camera: 'CONNECTED'));
    addTearDown(app.dispose);
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(body: CameraScreen(controller: app, visible: false)),
      ),
    );
    final preview = find.byType(CameraView);
    final frame = find.descendant(
      of: preview,
      matching: find.byType(AspectRatio),
    );

    expect(tester.getSize(frame), const Size(328, 184.5));
    final initialState = tester.state(preview);
    await tester.tap(find.text('Dọc'));
    await tester.pumpAndSettle();
    expect(tester.getSize(frame).width, 216);
    expect(tester.getSize(frame).aspectRatio, closeTo(9 / 16, 0.001));
    expect(tester.state(preview), same(initialState));

    final toggle = find.byType(SwitchListTile);
    await tester.tap(toggle);
    await tester.pumpAndSettle();
    expect(preview, findsNothing);
    expect(find.text('Dọc'), findsNothing);
    await tester.tap(toggle);
    await tester.pumpAndSettle();
    expect(tester.getSize(frame).aspectRatio, closeTo(9 / 16, 0.001));
    await tester.scrollUntilVisible(
      find.text('Cấu hình camera'),
      150,
      scrollable: find.byType(Scrollable).first,
    );
    await tester.ensureVisible(find.text('Ngang'));
    await tester.tap(find.text('Ngang'));
    await tester.pumpAndSettle();
    expect(tester.getSize(frame), const Size(328, 184.5));
    app.backendOnline = false;
    app.statusCheckFailed = true;
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(body: CameraScreen(controller: app, visible: false)),
      ),
    );
    expect(preview, findsNothing);
    await tester.ensureVisible(find.text('Cấu hình camera'));
    expect(find.text('Cấu hình camera').hitTestable(), findsOneWidget);
  });
}
