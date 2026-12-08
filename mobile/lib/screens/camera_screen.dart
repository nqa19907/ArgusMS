import 'package:material_ui/material_ui.dart';

import '../app_controller.dart';
import '../widgets/camera_form.dart';
import '../widgets/camera_view.dart';
import '../widgets/monitor_page.dart';

class CameraScreen extends StatefulWidget {
  const CameraScreen({
    super.key,
    required this.controller,
    required this.visible,
  });

  final AppController controller;
  final bool visible;

  @override
  State<CameraScreen> createState() => _CameraScreenState();
}

class _CameraScreenState extends State<CameraScreen> {
  bool _showPreview = true;
  Orientation _previewOrientation = Orientation.landscape;

  @override
  Widget build(BuildContext context) {
    final app = widget.controller;
    final session = app.pairing;
    final status = app.status;
    final cameraState = status?.cameraState;
    final canPreview =
        !app.isDemo &&
        app.backendOnline &&
        !app.cameraBusy &&
        !app.cameraPending &&
        (cameraState == 'CONNECTED' || cameraState == 'RECONNECTING');
    final connectionStatus = !app.isDemo && !app.backendOnline
        ? app.statusCheckFailed
              ? 'Chưa kết nối được với hệ thống'
              : 'Đang kết nối với hệ thống…'
        : cameraStatusLabel(cameraState);

    return MonitorPage(
      children: [
        MonitorSection(
          icon: Icons.videocam_outlined,
          title: 'Hình camera',
          children: [
            Text(connectionStatus),
            if (app.isDemo)
              const Padding(
                padding: EdgeInsets.only(top: 8),
                child: Text('Chế độ mẫu không có hình camera.'),
              )
            else if (session != null && canPreview) ...[
              SwitchListTile(
                contentPadding: EdgeInsets.zero,
                title: const Text('Mở khung xem'),
                value: _showPreview,
                onChanged: (value) => setState(() => _showPreview = value),
              ),
              if (_showPreview)
                SegmentedButton<Orientation>(
                  segments: const [
                    ButtonSegment(
                      value: Orientation.landscape,
                      label: Text('Ngang'),
                    ),
                    ButtonSegment(
                      value: Orientation.portrait,
                      label: Text('Dọc'),
                    ),
                  ],
                  selected: {_previewOrientation},
                  onSelectionChanged: (selection) =>
                      setState(() => _previewOrientation = selection.single),
                ),
            ],
          ],
        ),
        if (session != null && canPreview && _showPreview)
          Center(
            key: const ValueKey('camera-preview'),
            child: ConstrainedBox(
              constraints: BoxConstraints(
                maxWidth: _previewOrientation == Orientation.portrait
                    ? 216
                    : double.infinity,
              ),
              child: CameraView(
                key: ValueKey(
                  'camera-${app.cameraRevision}-${session.deviceId}',
                ),
                session: session,
                orientation: _previewOrientation,
                active: widget.visible && app.foreground,
                backendFrameAgeMs: status?.lastFrameAgeMs,
                statusReceivedAt: app.statusReceivedAt,
                onUnauthorized: app.previewUnauthorized,
              ),
            ),
          ),
        MonitorSection(
          key: const ValueKey('camera-configuration'),
          icon: Icons.tune,
          title: 'Cấu hình camera',
          children: [
            CameraForm(
              busy: app.cameraBusy,
              onSubmit: (url, label) async {
                await app.configureCamera(url, label);
                return app.cameraError == null;
              },
            ),
            if (app.cameraError case final String message)
              Padding(
                padding: const EdgeInsets.only(top: 8),
                child: Text(
                  message,
                  style: TextStyle(color: Theme.of(context).colorScheme.error),
                ),
              ),
            if (app.cameraNotice case final String message)
              Padding(
                padding: const EdgeInsets.only(top: 8),
                child: Text(message),
              ),
          ],
        ),
      ],
    );
  }
}
