import 'package:material_ui/material_ui.dart';

import '../app_controller.dart';
import '../widgets/monitor_page.dart';

class OverviewScreen extends StatelessWidget {
  const OverviewScreen({
    super.key,
    required this.controller,
    required this.openCamera,
    required this.openHistory,
    required this.openSettings,
  });

  final AppController controller;
  final VoidCallback openCamera;
  final VoidCallback openHistory;
  final VoidCallback openSettings;

  @override
  Widget build(BuildContext context) {
    final app = controller;
    final status = app.status;
    final statusCurrent = app.isDemo || app.backendOnline;
    final connectionFailed = !statusCurrent && app.statusCheckFailed;
    final simulated =
        app.isDemo ||
        (status != null &&
            (status.aiMode == 'mock' || status.modelId.startsWith('mock')));
    final latest = app.alerts.entries.firstOrNull?.event;
    final colors = Theme.of(context).colorScheme;
    return MonitorPage(
      children: [
        Container(
          padding: const EdgeInsets.all(20),
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(24),
            gradient: LinearGradient(
              colors: [colors.primaryContainer, colors.tertiaryContainer],
            ),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Icon(
                app.isDemo
                    ? Icons.science_outlined
                    : connectionFailed
                    ? Icons.wifi_off
                    : Icons.health_and_safety_outlined,
                size: 30,
                color: colors.onPrimaryContainer,
              ),
              const SizedBox(height: 12),
              Text(
                app.isDemo
                    ? 'DỮ LIỆU MẪU'
                    : app.backendOnline
                    ? 'Đã kết nối'
                    : connectionFailed
                    ? 'Chưa kết nối được'
                    : 'Đang kết nối…',
                style: Theme.of(context).textTheme.headlineSmall?.copyWith(
                  color: colors.onPrimaryContainer,
                  fontWeight: FontWeight.w700,
                ),
              ),
              if (simulated || connectionFailed) ...[
                const SizedBox(height: 6),
                Text(
                  simulated
                      ? 'Nhận diện đang dùng dữ liệu mô phỏng.'
                      : 'Kiểm tra kết nối mạng. Ứng dụng sẽ tự thử lại.',
                  style: TextStyle(color: colors.onPrimaryContainer),
                ),
              ],
            ],
          ),
        ),
        if (app.error != null)
          _notice(context, 'Có thao tác chưa hoàn tất. Vui lòng thử lại.'),
        if (app.alertStorageError != null)
          _notice(context, app.alertStorageError!),
        MonitorSection(
          icon: Icons.monitor_heart_outlined,
          title: 'Hệ thống giám sát',
          children: [
            _link(
              icon: Icons.videocam_outlined,
              title: 'Xem camera',
              subtitle: statusCurrent
                  ? cameraStatusLabel(status?.cameraState)
                  : 'Chưa có trạng thái hiện tại',
              onTap: openCamera,
            ),
            const Divider(height: 1),
            ListTile(
              contentPadding: EdgeInsets.zero,
              leading: const Icon(Icons.visibility_outlined),
              title: const Text('Nhận diện ngã'),
              subtitle: Text(
                !statusCurrent
                    ? 'Chưa có trạng thái hiện tại'
                    : status?.cameraState == 'CONNECTED' &&
                          status?.aiState == 'ERROR'
                    ? 'Camera có hình nhưng nhận diện không hoạt động.'
                    : recognitionStatusLabel(status?.aiState),
              ),
            ),
            if (!app.isDemo) ...[
              const Divider(height: 1),
              _link(
                icon: Icons.notifications_active_outlined,
                title: 'Thông báo trên điện thoại',
                subtitle: app.pushSynced ? 'Sẵn sàng' : 'Xem thiết lập',
                onTap: openSettings,
              ),
            ],
          ],
        ),
        MonitorSection(
          icon: Icons.history,
          title: 'Cảnh báo gần nhất',
          children: [
            if (latest == null)
              const Text('Chưa có cảnh báo.')
            else
              _link(
                icon: Icons.warning_amber_rounded,
                title: latest.isTest ? 'Thông báo thử' : 'Sự kiện nghi ngã',
                subtitle: monitorDateTime(context, latest.confirmedAt),
                onTap: () => app.openAlert(latest.eventId),
              ),
            Align(
              alignment: Alignment.centerLeft,
              child: TextButton(
                onPressed: openHistory,
                child: const Text('Xem lịch sử cảnh báo'),
              ),
            ),
          ],
        ),
      ],
    );
  }

  Widget _link({
    required IconData icon,
    required String title,
    required String subtitle,
    required VoidCallback onTap,
  }) => ListTile(
    contentPadding: EdgeInsets.zero,
    leading: Icon(icon),
    title: Text(title),
    subtitle: Text(subtitle),
    trailing: const Icon(Icons.chevron_right),
    onTap: onTap,
  );

  Widget _notice(BuildContext context, String message) => Text(
    message,
    style: TextStyle(color: Theme.of(context).colorScheme.error),
  );
}
