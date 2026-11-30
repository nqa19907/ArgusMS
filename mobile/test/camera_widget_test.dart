import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/models.dart';
import 'package:mobile/services/camera_preview.dart';
import 'package:mobile/widgets/camera_view.dart';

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
      final session = PairingSession(
        server: Uri.parse('http://localhost:8000'),
        deviceId: 'dev-test',
        deviceSecret: 'fixture',
        installationId: 'installation-demo',
      );
      final preview = PreviewSpy();
      Widget view(bool active) => MaterialApp(
        home: Scaffold(
          body: CameraView(
            session: session,
            active: active,
            onUnauthorized: () {},
            previewFactory: () => preview,
          ),
        ),
      );
      await tester.pumpWidget(view(true));
      expect(preview.starts, 1);
      await tester.pumpWidget(view(false));
      expect(preview.stops, 1);
      await tester.pumpWidget(view(true));
      expect(preview.starts, 2);
      await tester.pumpWidget(const SizedBox.shrink());
      expect(preview.disposed, true);
    },
  );
}
