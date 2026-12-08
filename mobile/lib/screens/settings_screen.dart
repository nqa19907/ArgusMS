import 'package:material_ui/material_ui.dart';

import '../app_controller.dart';
import '../widgets/monitor_page.dart';

class SettingsScreen extends StatelessWidget {
  const SettingsScreen({
    super.key,
    required this.controller,
    required this.openNotifications,
  });
  final AppController controller;
  final VoidCallback openNotifications;

  @override
  Widget build(BuildContext context) {
    final app = controller;
    final session = app.pairing;
    return MonitorPage(
      children: [
        Card(
          margin: EdgeInsets.zero,
          child: ListTile(
            leading: const Icon(Icons.notifications_outlined),
            title: const Text('Thông báo'),
            subtitle: const Text('Âm thanh và quyền nhận cảnh báo'),
            trailing: const Icon(Icons.chevron_right),
            onTap: openNotifications,
          ),
        ),
        MonitorSection(
          icon: Icons.devices_outlined,
          title: 'Thông tin thiết bị',
          children: [
            if (session == null)
              const Text('Đang dùng chế độ mẫu.')
            else ...[
              _deviceValue(context, 'Mã thiết bị', session.deviceId),
              _deviceValue(context, 'Mã hệ thống', session.installationId),
              _deviceValue(
                context,
                'Địa chỉ máy chủ',
                session.server.toString(),
              ),
              if (app.statusReceivedAt case final DateTime time)
                _deviceValue(
                  context,
                  'Cập nhật lần cuối',
                  monitorDateTime(context, time),
                ),
            ],
          ],
        ),
        Align(
          alignment: Alignment.centerLeft,
          child: OutlinedButton(
            onPressed: app.busy
                ? null
                : app.isDemo
                ? () => app.unpair(localOnly: true)
                : () => _unpair(context),
            child: Text(app.isDemo ? 'Thoát demo' : 'Hủy ghép thiết bị'),
          ),
        ),
        if (app.busy) const LinearProgressIndicator(),
      ],
    );
  }

  Widget _deviceValue(BuildContext context, String label, String value) =>
      Padding(
        padding: const EdgeInsets.symmetric(vertical: 6),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(label, style: Theme.of(context).textTheme.labelMedium),
            SelectableText(value),
          ],
        ),
      );

  Future<void> _unpair(BuildContext context) async {
    final localOnly = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Hủy ghép thiết bị?'),
        content: const Text(
          'Hủy ghép sẽ ngừng gửi cảnh báo đến điện thoại này. '
          'Nếu đang mất kết nối, bạn có thể chỉ xóa thông tin ghép trên điện thoại.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Giữ lại'),
          ),
          TextButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('Chỉ quên trên điện thoại'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('Hủy ghép'),
          ),
        ],
      ),
    );
    if (localOnly == null || !context.mounted) return;
    await controller.unpair(localOnly: localOnly);
    if (!context.mounted ||
        !controller.hasSession ||
        controller.error == null) {
      return;
    }
    ScaffoldMessenger.of(context).showSnackBar(
      const SnackBar(
        content: Text('Chưa hủy ghép được. Kiểm tra kết nối và thử lại.'),
      ),
    );
  }
}
