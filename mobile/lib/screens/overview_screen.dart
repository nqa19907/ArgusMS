import 'package:material_ui/material_ui.dart';

import '../app_controller.dart';
import '../widgets/alert_status.dart';
import '../widgets/monitor_page.dart';

class OverviewScreen extends StatelessWidget {
  const OverviewScreen({
    super.key,
    required this.controller,
    required this.openCamera,
    required this.openHistory,
    required this.openNotifications,
  });

  final AppController controller;
  final VoidCallback openCamera;
  final VoidCallback openHistory;
  final VoidCallback openNotifications;

  @override
  Widget build(BuildContext context) {
    final app = controller;
    final status = app.isDemo || app.backendOnline ? app.status : null;
    final cameraState = status?.cameraState;
    final cameraChanging = app.cameraBusy || app.cameraPending;
    final cameraReady = cameraState == 'CONNECTED' && !cameraChanging;
    final cameraMessage = cameraChanging
        ? 'Đang áp dụng cấu hình camera'
        : status == null
        ? 'Chưa có trạng thái hiện tại'
        : cameraStatusLabel(cameraState);
    final aiState = status?.aiState;
    final simulated =
        status?.aiMode == 'mock' ||
        (status?.modelId.startsWith('mock') ?? false);
    final aiMessage = status == null
        ? 'Chưa có trạng thái hiện tại'
        : cameraReady && aiState == 'ERROR'
        ? 'Camera có hình nhưng nhận diện không hoạt động.'
        : !cameraReady
        ? 'Đang chờ hình camera'
        : simulated
        ? 'Đang dùng dữ liệu mô phỏng'
        : recognitionStatusLabel(aiState);
    final notificationsNeedServer = status?.notificationsConfigured == false;
    final notificationsReady =
        app.notifications.ready &&
        !app.registeringPush &&
        app.pushSynced &&
        !notificationsNeedServer;
    final VoidCallback retryConnection = app.refresh;
    final notificationMessage = switch (app) {
      _ when app.isDemo => 'Chỉ hiển thị cảnh báo mẫu',
      _ when app.registeringPush => 'Đang thiết lập thông báo…',
      _ when !app.notifications.ready => 'Thông báo chưa khả dụng',
      _ when !app.notifications.allowed => 'Cần bật quyền thông báo Android',
      _ when notificationsNeedServer => 'Máy chủ chưa bật gửi thông báo',
      _ when !app.pushSynced => 'Chưa thiết lập xong thông báo',
      _ when status == null => 'Đã đăng ký · chưa kiểm tra được máy chủ',
      _ => 'Đã thiết lập',
    };
    final (
      headline,
      guidance,
      icon,
      attention,
      actionLabel,
      action,
    ) = switch (app) {
      _ when app.isDemo => (
        'DỮ LIỆU MẪU',
        'Nhận diện đang dùng dữ liệu mô phỏng.',
        Icons.science_outlined,
        false,
        null,
        null,
      ),
      _ when !app.backendOnline && app.statusCheckFailed => (
        'Không kết nối được hệ thống',
        'Kiểm tra kết nối mạng để cập nhật trạng thái.',
        Icons.wifi_off,
        true,
        'Thử kết nối lại',
        retryConnection,
      ),
      _ when status == null => (
        'Đang kiểm tra hệ thống…',
        null,
        Icons.sync,
        false,
        null,
        null,
      ),
      _ when !cameraReady => (
        cameraState == 'ERROR' && !cameraChanging
            ? 'Camera mất kết nối'
            : cameraMessage,
        cameraState == 'STOPPED' && !cameraChanging
            ? 'Nhập địa chỉ camera do người quản lý hệ thống cung cấp.'
            : 'Nhận diện cần hình ảnh từ camera.',
        Icons.videocam_off_outlined,
        cameraState == 'ERROR' && !cameraChanging,
        cameraState == 'STOPPED' && !cameraChanging
            ? 'Mở cấu hình camera'
            : 'Xem camera',
        openCamera,
      ),
      _ when aiState == 'ERROR' || aiState == 'DEGRADED' => (
        recognitionStatusLabel(aiState),
        'Camera vẫn có hình.',
        Icons.warning_amber_rounded,
        true,
        null,
        null,
      ),
      _ when simulated => (
        'Đang chạy nhận diện mô phỏng',
        null,
        Icons.science_outlined,
        false,
        null,
        null,
      ),
      _ when aiState != 'READY' => (
        'Đang khởi động nhận diện…',
        null,
        Icons.sync,
        false,
        null,
        null,
      ),
      _ when !notificationsReady => (
        'Giám sát đang chạy',
        notificationMessage,
        Icons.notifications_active_outlined,
        true,
        'Xem cài đặt thông báo',
        openNotifications,
      ),
      _ => (
        'Giám sát đang chạy',
        null,
        Icons.health_and_safety_outlined,
        false,
        null,
        null,
      ),
    };
    final latestEntry = app.alerts.entries.firstOrNull;
    final latest = latestEntry?.event;
    final colors = Theme.of(context).colorScheme;
    final bannerInk = attention
        ? colors.onErrorContainer
        : colors.onPrimaryContainer;
    return MonitorPage(
      children: [
        Container(
          padding: const EdgeInsets.all(20),
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(16),
            color: attention ? colors.errorContainer : colors.primaryContainer,
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Icon(
                icon,
                size: 30,
                color: attention ? colors.error : colors.primary,
              ),
              const SizedBox(height: 12),
              Text(
                headline,
                style: Theme.of(context).textTheme.headlineSmall
                    ?.copyWith(color: bannerInk, fontWeight: FontWeight.w700),
              ),
              if (guidance != null) ...[
                const SizedBox(height: 6),
                Text(guidance, style: TextStyle(color: bannerInk)),
              ],
              if (actionLabel != null && action != null) ...[
                const SizedBox(height: 10),
                OutlinedButton(onPressed: action, child: Text(actionLabel)),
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
              title: 'Camera',
              subtitle: cameraMessage,
              onTap: openCamera,
            ),
            const Divider(height: 1),
            ListTile(
              contentPadding: EdgeInsets.zero,
              leading: const Icon(Icons.visibility_outlined),
              title: const Text('Nhận diện ngã'),
              subtitle: Text(aiMessage),
            ),
            const Divider(height: 1),
            _link(
              icon: Icons.notifications_active_outlined,
              title: 'Thông báo trên điện thoại',
              subtitle: notificationMessage,
              onTap: openNotifications,
            ),
          ],
        ),
        MonitorSection(
          icon: Icons.history,
          title: 'Cảnh báo gần nhất',
          children: [
            if (latest == null || latestEntry == null)
              const Text('Chưa có cảnh báo.')
            else
              _link(
                icon: latest.isTest || latest.isMock
                    ? Icons.science_outlined
                    : Icons.warning_amber_rounded,
                title: AlertKind.of(latest).label,
                subtitle:
                    '${monitorDateTime(context, latest.confirmedAt)}\n'
                    '${alertStatusLabel(latestEntry.ackState)}',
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
